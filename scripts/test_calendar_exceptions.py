"""Calendar edits through the real routes using a temporary SQLite database."""
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
import os
from pathlib import Path
import re
import secrets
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
    assert owner.post(URL, data=dict(closure, action="add_exception", _lease=nonce)).status_code == 302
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
    assert peer.post(f"{URL}/exceptions/{rid}/delete", data=dict(_lease=nonce_b)).status_code == 302
    assert ExceptionRow.query.count() == 0
    assert ChangeLog.query.filter_by(entity_type="calendar", action="delete").count() == 1

print("PASS: prefilling, same row/creator, inclusive dates, changed forecasts, timed periods, invalid input, unchanged audit, admin/CSRF/lease, deletion")
