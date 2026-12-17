"""Short SQLite leases. The existing revision digest still catches stale forms."""
import time
from hashlib import sha256

from flask import abort
from flask_login import current_user
from sqlalchemy import and_, or_
from sqlalchemy.dialects.sqlite import insert

from factoryos.core.access_control import csrf_token
from factoryos.extensions import db
from factoryos.modules.notifications import plan_watch
from ..models import PlanEditLock as Lock, QualityInspectionPlanVersion as Version

TTL = 180


def identity():
    return dict(user_id=current_user.id,
                session_key=sha256(csrf_token().encode()).hexdigest())


def active(plan_id):
    return Lock.query.filter(Lock.plan_id == plan_id, Lock.expires > int(time.time())).populate_existing().first()


def mine(lock):
    return bool(lock and lock.user_id == current_user.id and
                lock.session_key == identity()['session_key'])


def acquire(version):
    now = int(time.time())
    values = dict(**identity(), username=current_user.username, expires=now + TTL)
    statement = insert(Lock).values(plan_id=version.plan_id, **values)
    db.session.execute(statement.on_conflict_do_update(
        index_elements=[Lock.plan_id], set_=values,
        where=or_(Lock.expires <= now,
                  and_(Lock.user_id == values['user_id'], Lock.session_key == values['session_key']))))
    # Recheck after obtaining the SQLite writer lock, in case another request
    # published a new revision between the initial read and the upsert.
    latest = db.session.query(db.func.max(Version.id)).filter(Version.plan_id == version.plan_id).scalar()
    if latest != version.id:
        db.session.rollback()
        abort(409, 'Bitte die aktuelle Revision öffnen.')
    if mine(active(version.plan_id)):
        # No notification needed when the waiting person already got the plan.
        plan_watch.cancel(version.plan_id, current_user.id)
    db.session.commit()
    db.session.expire_all()


def renew(plan_id, release=False):
    now = int(time.time())
    owned = Lock.query.filter_by(plan_id=plan_id, **identity()).filter(Lock.expires > now)
    count = (owned.delete(synchronize_session=False) if release else
             owned.update({Lock.expires: now + TTL}, synchronize_session=False))
    if not count:
        db.session.rollback()
        holder = active(plan_id)
        if holder:
            abort(409, f'Prüfplan in Bearbeitung durch {holder.username}. Bitte neu laden.')
        abort(409, 'Bearbeitung abgelaufen. Bitte den Prüfplan neu öffnen.')
    if release:
        plan_watch.notify_available(plan_id)


def guard_deletion(plan_id):
    # The caller already holds the write lock on the plan's versions.
    holder = active(plan_id)
    if holder and not mine(holder):
        abort(409, f'Prüfplan in Bearbeitung durch {holder.username}.')
    plan_watch.forget_plan(plan_id)
    Lock.query.filter_by(plan_id=plan_id).delete(synchronize_session=False)
