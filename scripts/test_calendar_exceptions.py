"""Calendar edits through the real routes using a temporary SQLite database."""
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
import os
from pathlib import Path
import re
import secrets
import sqlite3
from contextlib import closing
import sys
import tempfile
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules["cv2"] = types.ModuleType("cv2")
os.environ["FACTORYOS_SECRET_KEY"] = secrets.token_hex(48)
from factoryos.config import Config
sandbox = tempfile.TemporaryDirectory()
Config.FACTORYOS_STORAGE_ROOT = sandbox.name
Config.SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(Path(sandbox.name) / "test.db")
Config.SESSION_COOKIE_SECURE = False
from flask import g
from factoryos import create_app
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.admin.permissions.models import Permission
from scripts.upgrade_calendar_permission import upgrade, NAME
from factoryos.modules.production.models import ProductionCalendarException as ExceptionRow
from factoryos.modules.production.services.calendar_service import (
    get_or_create_calendar_settings, get_calendar_exceptions, calculate_production_finish,
    get_non_working_periods,
)
from factoryos.core.models.change_log import ChangeLog
from factoryos.core.record_locks import Lock

with redirect_stdout(StringIO()):
    app = create_app()
app.config.update(TESTING=True)
app.before_request_funcs[None].insert(0, lambda: g.pop("_login_user", None) and None)

URL = "/production/booking/setup"


def client_for(user, csrf):
    client = app.test_client()
    with client.session_transaction() as state:
        state.update(_user_id=str(user.id), _fresh=True, access_csrf=csrf)
    return client


def field(response, name):
    assert response.status_code == 200
    return re.search('name="' + name + '" value="([^"]+)"', response.text).group(1)


with app.app_context():
    assert Path(db.engine.url.database).parent == Path(sandbox.name)
    db.create_all()
    admin = Role(name="admin", active=True)
    other = Role(name="production", active=True)
    a, b, c = [User(username=name, role=role, active=True, password_hash="unused")
               for name, role in (("Anna", admin), ("Ben", admin), ("Chris", other))]
    db.session.add_all([a, b, c])
    db.session.commit()
    owner, peer, unauthorized = client_for(a, "csrf-a"), client_for(b, "csrf-b"), client_for(c, "csrf-c")
    initial = owner.get(URL)
    assert initial.status_code == 200
    nonce = db.session.get(Lock, ("calendar", 1)).nonce
    closure = dict(title="Betriebsruhe", start_date="2026-12-24", end_date="2027-01-03",
                   all_day="yes", note="Weihnachten")
    assert owner.post(URL, data=dict(closure, action="add_exception", _lease=nonce, access_csrf="csrf-a")).status_code == 302
    row = ExceptionRow.query.one()
    rid, creator, created = row.id, row.created_by_id, row.created_at
    assert row.end_at == datetime(2027, 1, 4)
    html = owner.get(URL)
    assert "Bearbeiten" in html.text and 'value="2027-01-03"' in html.text
    assert field(html, "_lease") == nonce
    settings = get_or_create_calendar_settings()
    now = datetime(2026, 12, 23, 23)
    assert calculate_production_finish(now, 7200, settings, get_calendar_exceptions()) == datetime(2027, 1, 4, 5, 30)
    edit = dict(closure, action="update_exception", exception_id=rid, _lease=nonce,
                access_csrf="csrf-a", end_date="2026-12-27", note="Korrigiert")
    assert unauthorized.get(URL).status_code == 403
    assert unauthorized.post(URL, data=edit).status_code == 403
    assert app.test_client().post(URL, data=edit).status_code == 302
    busy = peer.get(URL)
    assert "In Bearbeitung durch Anna" in busy.text and 'disabled' in busy.text
    assert peer.post(URL, data=dict(edit, access_csrf="csrf-b")).status_code == 409
    db.session.rollback()
    assert owner.post(URL, data=dict(edit, access_csrf="bad")).status_code == 400
    db.session.rollback()
    assert owner.post(URL, data=dict(edit, _lease="")).status_code == 409
    db.session.rollback()
    assert row.end_at == datetime(2027, 1, 4)
    assert ChangeLog.query.filter_by(entity_type="calendar", action="update").count() == 0
    for changes in (dict(end_date="2026-12-23"), dict(end_date=""), dict(title=" "),
                    dict(all_day="", end_date=closure["start_date"], start_time="13:00", end_time="12:00"),
                    dict(end_date="9999-12-31")):
        result = owner.post(URL, data=dict(edit, **changes))
        assert result.status_code == 400 and 'calendar-edit-error' in result.text
        assert row.end_at == datetime(2027, 1, 4)
    result = owner.post(URL, data=edit)
    assert result.status_code == 302 and result.location.endswith("#exception-" + str(rid))
    assert ExceptionRow.query.count() == 1
    assert row.end_at == datetime(2026, 12, 28)
    assert (row.id, row.created_by_id, row.created_at) == (rid, creator, created)
    audit = ChangeLog.query.filter_by(entity_type="calendar", action="update").one()
    assert audit.user_id == a.id
    assert audit.changes["end_at_local"] == {"old":"2027-01-04T00:00:00","new":"2026-12-28T00:00:00"}
    assert audit.changes["note"]["new"] == "Korrigiert"
    assert calculate_production_finish(now, 7200, settings, get_calendar_exceptions()) == datetime(2026, 12, 28, 5, 30)
    closures = get_non_working_periods(datetime(2026, 12, 28, 5), datetime(2026, 12, 29), settings, get_calendar_exceptions())
    assert closures == []
    assert owner.post(URL, data=edit).status_code == 302
    assert ChangeLog.query.filter_by(entity_type="calendar", action="update").count() == 1
    timed = dict(edit, title="Versammlung", all_day="", start_date="2026-12-28",
                 end_date="2026-12-29", start_time="13:00", end_time="09:30")
    assert owner.post(URL, data=timed).status_code == 302
    assert not row.all_day and row.end_at == datetime(2026, 12, 29, 9, 30)
    html = owner.get(URL)
    assert 'value="09:30"' in html.text and 'value="13:00"' in html.text
    assert owner.post(URL, data=dict(edit, exception_id=999999)).status_code == 302
    assert ExceptionRow.query.count() == 1
    # Release the existing shared calendar lease and verify an old page cannot save.
    ticket = field(html, "ticket")
    assert owner.post("/notifications/record-lock", data=dict(ticket=ticket, op="end", access_csrf="csrf-a")).status_code == 303
    assert owner.post(URL, data=edit).status_code == 409
    db.session.rollback()
    # Existing add/delete flow remains available to the new owner.
    assert peer.get(URL).status_code == 200
    nonce_b = db.session.get(Lock, ("calendar", 1)).nonce
    assert peer.post(f"{URL}/exceptions/{rid}/delete", data=dict(_lease=nonce_b, access_csrf="csrf-b")).status_code == 302
    assert ExceptionRow.query.count() == 0
    assert ChangeLog.query.filter_by(entity_type="calendar", action="delete").count() == 1

    # Install only the new permission, twice, without granting it to any role.
    view = Permission(name="production.view")
    other.permissions.append(view)
    db.session.commit()
    grants = {r.id: sorted(p.id for p in r.permissions) for r in Role.query.all()}
    with closing(sqlite3.connect(db.engine.url.database)) as con:
        upgrade(con, check_only=True)
        assert not con.execute("SELECT id FROM permissions WHERE name=?", (NAME,)).fetchall()
        upgrade(con)
        upgrade(con)
    db.session.expire_all()
    right = Permission.query.filter_by(name=NAME).one()
    assert {r.id: sorted(p.id for p in r.permissions) for r in Role.query.all()} == grants
    assert unauthorized.get(URL).status_code == 403
    timeline = unauthorized.get("/production/booking")
    assert timeline.status_code == 200 and 'href="/production/booking/setup"' not in timeline.text
    # Retain all explicitly assigned rights while toggling the new one through the real matrix.
    def matrix(grant):
        page = owner.get("/admin/permissions/matrix")
        assert "Produktionskalender bearbeiten" in page.text
        assert "Produktion und Maschinenbuchung" in page.text
        token = field(page, "permissions_revision")
        data = {"access_csrf":"csrf-a", "permissions_revision":token,
                f"role_{other.id}": [str(view.id)] + ([str(right.id)] if grant else [])}
        assert owner.post("/admin/permissions/matrix", data=data).status_code == 302
        db.session.expire_all()
        assert {p.id for p in other.permissions} == ({view.id, right.id} if grant else {view.id})

    # The existing calendar lease remains in force for a role that has just been granted access.
    matrix(True)
    timeline = unauthorized.get("/production/booking")
    assert timeline.status_code == 200 and 'href="/production/booking/setup"' in timeline.text
    occupied = unauthorized.get(URL)
    assert "In Bearbeitung durch Ben" in occupied.text
    assert unauthorized.post(URL, data=dict(closure, action="add_exception", access_csrf="csrf-c")).status_code == 409
    db.session.rollback()
    ticket_b = field(peer.get(URL), "ticket")
    assert peer.post("/notifications/record-lock", data=dict(ticket=ticket_b, op="end", access_csrf="csrf-b")).status_code == 303
    page = unauthorized.get(URL)
    assert "Chris (du)" in page.text
    nonce_c = field(page, "_lease")
    credentials = dict(_lease=nonce_c, access_csrf="csrf-c")
    weekly = dict(action="save_weekly_schedule", week_start_day="0",
                  week_start_time="05:00", week_end_day="5", week_end_time="06:00")
    assert unauthorized.post(URL, data=dict(weekly, **credentials)).status_code == 302
    assert get_or_create_calendar_settings().week_start_time == "05:00"
    assert unauthorized.post(URL, data=dict(closure, action="add_exception", **credentials)).status_code == 302
    new_row = ExceptionRow.query.one()
    update = dict(edit, exception_id=new_row.id) | credentials
    assert unauthorized.post(URL, data=update).status_code == 302
    assert new_row.end_at == datetime(2026, 12, 28)
    assert ChangeLog.query.filter_by(entity_type="calendar", action="update", user_id=c.id).count() == 2
    for target, payload in ((URL, weekly), (URL, dict(closure, action="add_exception")),
                            (URL, update), (f"{URL}/exceptions/{new_row.id}/delete", {})):
        assert unauthorized.post(target, data=payload | credentials | {"access_csrf": "wrong"}).status_code == 400
        db.session.rollback()
        assert unauthorized.post(target, data=payload | credentials | {"_lease": ""}).status_code == 409
        db.session.rollback()
    assert unauthorized.post(f"{URL}/exceptions/{new_row.id}/delete", data=credentials).status_code == 302
    assert ExceptionRow.query.count() == 0
    assert unauthorized.get("/admin/permissions/matrix").status_code == 403
    # Revocation must apply immediately, including to a tab that still has the lease.
    matrix(False)
    assert unauthorized.get(URL).status_code == 403
    assert unauthorized.post(URL, data=weekly | credentials).status_code == 403
    assert unauthorized.post(f"{URL}/exceptions/{rid}/delete", data=credentials).status_code == 403
    assert 'href="/production/booking/setup"' not in unauthorized.get("/production/booking").text
    assert unauthorized.post("/notifications/record-lock", data=dict(ticket=field(page,"ticket"),op="renew",access_csrf="csrf-c")).status_code == 403
    assert owner.get(URL).status_code == 200
    assert "Anna (du)" in owner.get(URL).text
    assert get_or_create_calendar_settings().week_start_time == "05:00"

print("PASS: migration twice, matrix grant/revoke, menu visibility, delegated weekly/add/edit/delete, audit actor, all writes require CSRF and lease, admin retained")
print("PASS: prefilling, same row/creator, inclusive dates, changed forecasts, timed periods, invalid input, unchanged audit, admin/CSRF/lease, deletion")
