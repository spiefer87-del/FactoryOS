"""Existing rules and multi-recipient delivery using an isolated SQLite app."""
import runpy
from datetime import datetime
from pathlib import Path

fixture = runpy.run_path(str(Path(__file__).with_name("test_notifications.py")))
app, a, b, submit, count = [fixture[key] for key in ("app", "a", "b", "submit", "count")]
from factoryos.extensions import db
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.notifications import service, telegram
from factoryos.modules.notifications.models import AdditionalRecipient, Channel, Notice, Recipient
from factoryos.modules.production.models import TimeBooking
from scripts.notification_worker import install


with app.app_context():
    assert db.engine.url.database in (None, ":memory:")
    admin, reader, gauge, machine = [db.session.merge(fixture[key]) for key in ("admin", "reader", "g", "m")]
    base = "/admin/notifications"
    legacy = [(row.topic, row.target, row.user_id, row.revision) for row in Recipient.query.all()]
    old_notices = [(row.id, row.read_at, row.delivery) for row in Notice.query.all()]
    AdditionalRecipient.__table__.drop(db.engine)
    install(True)
    install()
    install()
    assert legacy == [(row.topic, row.target, row.user_id, row.revision) for row in Recipient.query.all()]
    assert old_notices == [(row.id, row.read_at, row.delivery) for row in Notice.query.all()]
    reader.role.permissions = [Permission.query.filter_by(name="quality.view").one(),
                               Permission(name="production.view")]
    db.session.commit()

    def save(topic, target, ids, status=303, revision=None):
        row = db.session.get(Recipient, (topic, target))
        version = revision if revision is not None else row.revision if row else 0
        return submit(a, "recipients", status, topic=topic, target=target,
                      revision=version, user_id=["", *ids])

    def active(topic, target):
        return Notice.query.filter_by(topic=topic, target=target, resolved_at=None).all()

    save("gauges", 0, [admin.id, reader.id])
    assert service.assignments()["gauges", 0] == {admin.id, reader.id}
    assert a.get(base).text.count("checked") >= 2
    assert b.get(base).status_code == 403
    save("gauges", gauge.id, [admin.id, reader.id])
    service.scan()
    expected = {(notice.user_id, notice.event_key) for notice in active("gauges", gauge.id)}
    assert len(expected) == 4  # internal and external for both recipients
    service.scan()
    assert len(active("gauges", gauge.id)) == 4
    first = next(n for n in active("gauges", gauge.id) if n.user_id == reader.id)
    before = count(a)
    submit(b, "read", id=first.id, action="read")
    assert count(a) == before
    # Malformed, stale and disallowed edits leave the full list intact.
    save("gauges", gauge.id, ["bad"], 400)
    save("gauges", gauge.id, [admin.id], revision=1)
    save("gauges", gauge.id, [admin.id, db.session.merge(fixture["other"]).id])
    assert service.assignments()["gauges", gauge.id] == {admin.id, reader.id}

    save("faults", 0, [admin.id, reader.id, reader.id])
    save("faults", machine.id, [])  # clear machine override, fall back to both
    state = service.monitor()
    state.telegram_status = "ready"
    db.session.add_all([
        Channel(user_id=admin.id, chat_id=555001, bot_id=state.bot_id, gauges=False, faults=True),
        Channel(user_id=reader.id, chat_id=555002, bot_id=state.bot_id, gauges=False, faults=False),
    ])
    fault = TimeBooking(user_id=admin.id, machine_id=machine.id, process="STOERUNG",
                        type="START", start_time=datetime.utcnow())
    db.session.add(fault)
    db.session.commit()
    service.scan()
    notices = {row.user_id: row for row in active("faults", machine.id)}
    assert set(notices) == {admin.id, reader.id}
    assert notices[admin.id].delivery == "pending" and notices[reader.id].delivery == "off"
    sent = []
    def mocked_bot(method, **params):
        assert method == "sendMessage"
        sent.append(params["chat_id"])
    telegram.dispatch(mocked_bot)
    service.scan()
    telegram.dispatch(mocked_bot)
    assert sent == [555001]
    save("faults", machine.id, [reader.id])
    assert {row.user_id for row in active("faults", machine.id)} == {reader.id}
    reader.active = False
    db.session.commit()
    service.scan()
    assert {row.user_id for row in active("faults", machine.id)} == {admin.id}
    save("faults", 0, [])
    assert not active("faults", machine.id)
    install()
    assert service.assignments()["gauges", 0] == {admin.id, reader.id}
print("PASS: preserved rules, both topics, per-person read and Telegram, validation, fallback, clearing and idempotent install")
