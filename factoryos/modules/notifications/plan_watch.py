"""Private, one-shot notifications. Caller owns the transaction."""
import time
from uuid import uuid4

from sqlalchemy.dialects.sqlite import insert

from factoryos.core.auth import has_permission
from factoryos.extensions import db
from factoryos.models.user import User
from .models import Notice, PlanWatch

TOPIC = "plan_available"


def permitted(user):
    return has_permission(user, "quality.view") and has_permission(user, "quality.inspect")


def watching(plan_id, uid):
    return db.session.get(PlanWatch, (plan_id, uid)) is not None


def cancel(plan_id, uid):
    PlanWatch.query.filter_by(plan_id=plan_id, user_id=uid).delete(synchronize_session=False)


def set_watch(plan_id, uid, enable):
    from factoryos.modules.quality.inspection_plan.models import (
        PlanEditLock, QualityInspectionPlanVersion as Version)

    # Serialize registration with release and expiry scans before checking the lease.
    db.session.execute(db.update(PlanEditLock).where(PlanEditLock.plan_id == plan_id)
                       .values(expires=PlanEditLock.expires))
    latest = Version.query.filter_by(plan_id=plan_id).order_by(Version.id.desc()).first_or_404()
    if not enable:
        cancel(plan_id, uid)
    else:
        lock = PlanEditLock.query.filter(PlanEditLock.plan_id == plan_id,
                                         PlanEditLock.expires > int(time.time())).first()
        if lock and lock.user_id != uid:
            db.session.execute(insert(PlanWatch).values(
                plan_id=plan_id, user_id=uid, request_id=uuid4().hex
            ).on_conflict_do_nothing(index_elements=["plan_id", "user_id"]))
        elif not lock:
            notify_available(plan_id)
    return latest.id


def notify_available(plan_id=None):
    """Called under the write lock of the release or periodic scan."""
    from factoryos.modules.quality.inspection_plan.models import (
        PlanEditLock as Lock, QualityInspectionPlan as Plan)

    busy = db.select(Lock.plan_id).where(Lock.expires > int(time.time()))
    pending = PlanWatch.query.filter(~PlanWatch.plan_id.in_(busy))
    if plan_id is not None:
        pending = pending.filter_by(plan_id=plan_id)
    for watch in pending.all():
        plan = db.session.get(Plan, watch.plan_id)
        if plan and permitted(db.session.get(User, watch.user_id)):
            article = plan.article.article_no if plan.article else "–"
            tool = plan.tool.tool_no if plan.tool else "–"
            db.session.add(Notice(
                user_id=watch.user_id, topic=TOPIC, target=plan.id,
                event_key="plan:" + watch.request_id, delivery="off",
                title="Prüfplan wieder verfügbar",
                body=(f"Artikel {article} · Werkzeug {tool} · Die Bearbeitung wurde beendet. "
                      "Beim Öffnen wird die Verfügbarkeit erneut geprüft.")[:400]))
        db.session.delete(watch)


def forget_plan(plan_id):
    # Also handle installations with SQLite foreign key enforcement disabled.
    PlanWatch.query.filter_by(plan_id=plan_id).delete(synchronize_session=False)
    Notice.query.filter_by(topic=TOPIC, target=plan_id).delete(synchronize_session=False)
