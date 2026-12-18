"""Integration test for the optional, personal inspection-plan reminder."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import secrets
import sys
import tempfile
import types

if not __debug__:
    raise SystemExit("Tests benötigen aktivierte Assertions.")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.modules["cv2"] = types.ModuleType("cv2")
os.environ["FACTORYOS_SECRET_KEY"] = secrets.token_hex(48)
from factoryos.config import Config
sandbox = tempfile.TemporaryDirectory()
Config.FACTORYOS_STORAGE_ROOT = sandbox.name
Config.SQLALCHEMY_DATABASE_URI = "sqlite://"
Config.SESSION_COOKIE_SECURE = False
from flask import g
from factoryos import create_app
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.masterdata.articles.models import Article
from factoryos.modules.masterdata.tools.models import Tool
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.notifications import service
from factoryos.modules.notifications.models import Notice, PlanWatch
from factoryos.modules.quality.inspection_plan.models import (
    QualityInspectionPlan, QualityInspectionPlanVersion, PlanEditLock)
from scripts.notification_worker import install

with redirect_stdout(StringIO()):
    app = create_app()
app.config.update(TESTING=True)


def reset_login():
    g.pop("_login_user", None)


app.before_request_funcs[None].insert(0, reset_login)


def login(person):
    client = app.test_client()
    with client.session_transaction() as state:
        state.update(_user_id=str(person.id), _fresh=True, access_csrf="watch-test")
    return client


def post(client, endpoint, expected=303, **values):
    response = client.post(endpoint, data={"access_csrf": "watch-test", **values})
    assert response.status_code == expected, (endpoint, response.status_code, response.text[:300])
    db.session.rollback()
    return response


with app.app_context():
    assert db.engine.url.database in (None, ":memory:")
    db.create_all()
    PlanWatch.__table__.drop(db.engine)
    install(True)
    install()
    install()
    owner = User(username="qs-owner", active=True, role=Role(name="admin", active=True),
                 password_hash="unused")
    users = [User(username="watch-"+str(i), active=True, role=owner.role,
                  password_hash="unused") for i in range(3)]
    plan = QualityInspectionPlan(article=Article(article_no="ART-1", article_name="Probe"),
                                 tool=Tool(tool_no="WK-1", name="Werkzeug"))
    initial = QualityInspectionPlanVersion(plan=plan, revision="1.0", status="draft")
    db.session.add_all([owner, plan, initial, *users])
    db.session.commit()
    a, b, c, d = [login(person) for person in (owner, *users)]
    root = f"/quality/inspection-plans/{plan.id}"
    url = f"{root}/version/{initial.id}/edit"
    watch = root + "/availability"
    lease = root + "/edit-lock"
    assert "data-qm-lease" in a.get(url).text
    for client in (b, c, d):
        assert "Benachrichtigen, wenn frei" in client.get(url).text
    from factoryos.modules.admin.permissions.models import Permission
    permission = Permission.query.filter_by(name="quality.view").first() or Permission(name="quality.view")
    reader = User(username="qs-reader", password_hash="unused", active=True,
                  role=Role(name="reader",active=True,permissions=[permission]))
    db.session.add(reader)
    db.session.commit()
    view = login(reader)
    assert "Benachrichtigen, wenn frei" not in view.get(url).text
    post(view, watch, 403, watch="on")
    assert PlanWatch.query.count() == 0
    assert b.post(watch, data={"watch":"on"}).status_code == 400
    post(b, watch, 400, watch="invalid")
    for client in (b, b, c, d):
        response = post(client, watch, watch="on", user_id=owner.id)
        assert "Benachrichtigung abbestellen" in client.get(response.location).text
    assert PlanWatch.query.count() == 3
    assert PlanWatch.query.filter_by(user_id=owner.id).count() == 0
    post(d, watch, watch="off")
    post(b, lease, 409, action="release")
    post(a, lease, 204, action="renew")
    service.scan()
    assert not Notice.query.filter_by(topic="plan_available").count()
    from flask import url_for
    released = post(a, lease, action="release")
    with app.test_request_context():
        assert released.location == url_for("inspection.quality_inspection_plan")
    assert Notice.query.filter_by(topic="plan_available").count() == 2
    service.scan()
    service.scan()
    assert PlanWatch.query.count() == 0
    rows = Notice.query.filter_by(topic="plan_available").all()
    assert len(rows) == 2 and {r.user_id for r in rows} == {users[0].id,users[1].id}
    assert all(r.resolved_at is None and r.delivery == "off" for r in rows)
    assert b.get("/notifications/count").json["count"] == 1
    assert "Prüfplan öffnen" in b.get("/notifications/").text
    notice_id = next(r.id for r in rows if r.user_id == users[0].id)
    post(d, "/notifications/read", 404, action="open", id=notice_id)
    response = post(b, "/notifications/read", action="open", id=notice_id)
    assert response.location.endswith(url)
    assert b.get("/notifications/count").json["count"] == 0
    target = post(d, watch, watch="on").location
    assert "inzwischen frei" in d.get(target).text
    assert not PlanEditLock.query.count() and not PlanWatch.query.count()
    assert "data-qm-lease" in a.get(url).text
    post(d, watch, watch="on")
    post(c, watch, watch="on")
    users[1].active = False
    PlanEditLock.query.filter_by(plan_id=plan.id).update({"expires": 0})
    db.session.commit()
    service.scan()
    service.scan()
    assert not PlanWatch.query.count()
    assert Notice.query.filter_by(topic="plan_available").count() == 3
    assert d.get("/notifications/count").json["count"] == 1
    assert "data-qm-lease" in d.get(url).text
    post(b, watch, watch="on")
    PlanEditLock.query.filter_by(plan_id=plan.id).update({"expires": 0})
    db.session.commit()
    assert "data-qm-lease" in b.get(url).text
    assert not PlanWatch.query.count()
    post(b, lease, action="release")
    assert b.get("/notifications/count").json["count"] == 0
print("PASS: optional watch, cancellation, release, expiry, rights, inbox, stale forms, no duplicates")
