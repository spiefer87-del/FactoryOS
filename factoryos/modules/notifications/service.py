"""Reconcile outstanding events with the personal inbox. No external I/O."""
from datetime import datetime, timedelta

from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import selectinload

from factoryos.core.auth import has_permission
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.models.machine import Machine
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.production.models import TimeBooking
from factoryos.modules.quality.gauges.calibration_service import schedule, today
from factoryos.modules.quality.gauges.models import Gauge
from . import plan_watch
from .models import AdditionalRecipient, Channel, Notice, Recipient, Monitor, Message, MessageContext

TOPICS = {"gauges": "Messmittel", "faults": "Maschinenstörungen"}
PERMISSIONS = {"gauges": "quality.view", "faults": "production.view"}


def eligible(user, topic):
    return topic in PERMISSIONS and has_permission(user, PERMISSIONS[topic])


def users():
    return User.query.filter_by(active=True).options(
        selectinload(User.role).selectinload(Role.permissions)).order_by(User.username).all()


def inbox(user):
    topics = [key for key in TOPICS if eligible(user, key)]
    if plan_watch.permitted(user):
        topics.append(plan_watch.TOPIC)
    topics.append("record_available")
    return Notice.query.filter(Notice.user_id == user.id, Notice.topic.in_(topics))


def visible_mail(user):
    query = Message.query
    if not has_permission(user, "orders.view"):
        linked = db.select(MessageContext.message_id).where(MessageContext.order_no.isnot(None))
        query = query.filter(~Message.id.in_(linked))
    return query


def unread(user):
    alerts = inbox(user).filter_by(read_at=None, resolved_at=None).with_entities(db.func.count(Notice.id))
    messages = visible_mail(user).filter_by(recipient_id=user.id, read_at=None).with_entities(db.func.count(Message.id))
    return db.session.query(alerts.scalar_subquery() + messages.scalar_subquery()).scalar()


def monitor():
    return db.session.get(Monitor, 1)


def fresh(state):
    return bool(state and state.last_scan and state.last_scan > datetime.utcnow() - timedelta(minutes=5))


def events(day, now, topics):
    if "gauges" in topics:
        for gauge in Gauge.query.filter_by(status="active"):
            items = schedule(gauge) or [dict(key="legacy", label="Prüfart offen", due=gauge.next_calibration)]
            for item in items:
                due = item["due"]
                if not due or due >= day:
                    continue
                key = f"g:{gauge.id}:{item['key']}:{due.isoformat()}"
                body = f"{gauge.gauge_no} · {gauge.name} · Fällig am {due:%d.%m.%Y}"
                yield "gauges", gauge.id, key, "Prüffrist überschritten · " + item["label"], body
    if "faults" in topics:
        faults = db.session.query(TimeBooking, Machine.machine_no).join(
            Machine, Machine.id == TimeBooking.machine_id).filter(
                TimeBooking.process == "STOERUNG", TimeBooking.end_time.is_(None),
                TimeBooking.start_time <= now)
        for booking, number in faults:
            key = f"m:{booking.machine_id}:{booking.id}:{booking.start_time.isoformat()}"
            yield "faults", booking.machine_id, key, "Maschinenstörung", f"{number} · Offene Störung · Buchung #{booking.id}"


def assignments():
    groups = {(topic, target): {uid} for topic, target, uid in
              db.session.query(Recipient.topic, Recipient.target, Recipient.user_id)
              .filter(Recipient.user_id.isnot(None))}
    for extra in AdditionalRecipient.query:
        key = (extra.topic, extra.target)
        if key in groups:
            groups[key].add(extra.user_id)
    return groups


def scan(day=None, *, heartbeat=True):
    now = datetime.utcnow()
    # Serialize scan, routing changes and pairing on SQLite. Never hold this lock during HTTP.
    db.session.execute(insert(Monitor).values(id=1).on_conflict_do_nothing())
    state = monitor()
    rules = assignments()
    people = {u.id: u for u in users()} if rules else {}
    for (topic, target), members in rules.items():
        rules[topic, target] = {uid for uid in members if eligible(people.get(uid), topic)}
    channels = {c.user_id: c for c in Channel.query.all()}
    active = set()
    for topic, target, key, title, body in events(day or today(), now, {k[0] for k in rules}):
        recipients = rules.get((topic, target)) or rules.get((topic, 0), ())
        for uid in recipients:
            active.add((uid, key))
            channel = channels.get(uid)
            send = (channel and getattr(channel, topic) and channel.bot_id == state.bot_id
                    and state.telegram_status != "off")
            row = dict(user_id=uid, topic=topic, target=target, event_key=key,
                       title=title, body=body, delivery="pending" if send else "off")
            # A reassigned or temporarily paused event returns to the inbox once.
            stmt = insert(Notice).values(**row).on_conflict_do_update(
                index_elements=["user_id","event_key"],
                set_=dict(resolved_at=None, read_at=None, created_at=now, body=body,
                          delivery=row["delivery"], retry_at=None, attempts=0),
                where=Notice.resolved_at.isnot(None))
            db.session.execute(stmt)
    # Only recurring machine and calibration events are auto-resolved.
    for notice in Notice.query.filter(Notice.resolved_at.is_(None), Notice.topic.in_(list(TOPICS))).populate_existing():
        if (notice.user_id, notice.event_key) not in active:
            notice.resolved_at = now
            if notice.delivery in ("pending", "retry", "sending"):
                notice.delivery = "cancelled"
    plan_watch.notify_available()
    from factoryos.core.record_locks import sweep
    sweep()
    if heartbeat:
        state.last_scan = now
    db.session.commit()


def set_recipients(topic, target, members, revision):
    from factoryos.core.services.change_log_service import log_change
    ids = sorted(set(members))
    uid = ids[0] if ids else None
    # Compare-and-swap prevents two open forms from silently replacing each other.
    if revision == 0:
        result = db.session.execute(insert(Recipient).values(
            topic=topic, target=target, user_id=uid).on_conflict_do_nothing())
    else:
        result = db.session.execute(db.update(Recipient).where(
            Recipient.topic==topic, Recipient.target==target, Recipient.revision==revision
        ).values(user_id=uid, revision=revision+1))
    if result.rowcount != 1:
        db.session.rollback()
        return False
    db.session.expire_all()
    people = {u.id: u.username for u in users() if eligible(u, topic)}
    if set(ids) - people.keys():
        db.session.rollback()
        return False
    AdditionalRecipient.query.filter_by(topic=topic, target=target).delete()
    if len(ids) > 1:
        db.session.execute(insert(AdditionalRecipient), [
            dict(topic=topic, target=target, user_id=member) for member in ids[1:]
        ])
    if topic == "gauges" and target:
        gauge = db.session.get(Gauge, target)
        log_change("gauge", target, "update", {"description": "Benachrichtigungen · " +
            (", ".join(people[i] for i in ids) if ids else "Standard verwenden")}, "quality", gauge.gauge_no)
    scan(heartbeat=False)
    return True
