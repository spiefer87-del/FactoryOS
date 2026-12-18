"""Multi-session integration and simultaneous SQLite claims. No production data."""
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
Config.SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(Path(sandbox.name).resolve() / "test.db")
Config.SESSION_COOKIE_SECURE = False
from flask import g
from factoryos import create_app
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.masterdata.articles.models import Article
from factoryos.modules.masterdata.tools.models import Tool
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.notifications import service
from factoryos.modules.notifications.models import Notice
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


import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from factoryos.core.record_locks import Lock, Watch, EDIT, WRITE, PARENTS, OVERVIEWS, overview_url


def extract(response, name):
    assert response.status_code == 200
    return re.search('name="' + name + '" value="([^"]+)"', response.text).group(1)


def command(client, page, op, expected=303):
    return post(client, "/notifications/record-lock", expected, ticket=extract(page, "ticket"), op=op)


with app.app_context():
    assert Path(db.engine.url.database).parent == Path(sandbox.name).resolve()
    db.create_all()
    for model in (Watch, Lock):
        model.__table__.drop(db.engine)
    install(True)
    install()
    install()
    assert not (set(WRITE) | set(PARENTS)) - set(app.view_functions)
    for table, param in EDIT.values():
        assert table in db.metadata.tables or param is None
    role = Role(name="admin", active=True)
    people = [User(username=name, role=role, active=True, password_hash="unused") for name in ("Anna","Ben","Clara")]
    article = Article(article_no="ART-1", article_name="Probe")
    tool = Tool(tool_no="WK-1", name="Werkzeug")
    db.session.add_all([*people, article, tool])
    db.session.commit()
    a, b, c = map(login, people)
    assert set(OVERVIEWS) == set(EDIT)
    with app.test_request_context():
        g._login_user = people[0]
        for editor, target in OVERVIEWS.items():
            dest = overview_url(editor, {"tool_id": 42})
            matched, params = app.url_map.bind("localhost").match(dest, method="GET")
            assert matched == target and matched not in EDIT, (editor, dest)
            assert params == ({"tool_id":42} if editor == "setup_reports.detail" else {})
        reset_login()
    url = f"/masterdata/articles/edit/{article.id}"
    tool_url = f"/masterdata/tools/edit/{tool.id}"
    assert a.get(f"/masterdata/articles/{article.id}").status_code == 200 and not Lock.query.count()
    first = a.get(url)
    token = extract(first, "_lease")
    assert token and "Anna (du)" in first.text
    busy = b.get(url)
    assert "In Bearbeitung durch Anna" in busy.text and "disabled" in busy.text
    assert "Benachrichtigen, wenn frei" in busy.text and Watch.query.count() == 0
    assert "In Bearbeitung durch Anna" in b.get(f"/masterdata/articles/{article.id}").text
    assert b.post(url, data={"_lease":token}).status_code == 409
    post(b, f"/masterdata/articles/delete/{article.id}", 409)
    command(b, first, "end", 403)
    command(a, first, "renew", 204)
    command(b, busy, "watch")
    command(b, busy, "watch")
    assert Watch.query.count() == 1
    command(c, c.get(url), "watch")
    command(c, c.get(url), "cancel")
    assert Watch.query.count() == 1
    data = dict(article_no="ART-1",article_name="Geändert",status="active",_lease=token)
    assert a.post(url, data=data).status_code == 302
    assert article.article_name == "Geändert" and Lock.query.count() == 0
    service.scan()
    assert Watch.query.count() == 0 and Notice.query.count() == 1
    n = Notice.query.one()
    assert n.user_id == people[1].id and n.delivery == "off"
    assert "Artikel wieder verfügbar" in b.get("/notifications/").text
    assert post(b,"/notifications/read", id=n.id, action="open").location == url
    second = b.get(url)
    command(a, first, "renew", 409)
    assert a.post(url, data=data).status_code == 409
    other = a.get(tool_url)
    assert "Anna (du)" in other.text and "Benachrichtigen, wenn frei" in b.get(tool_url).text
    assert b.post(tool_url, data={}).status_code == 409
    # Prevent an indirect change to another editor's tool via an article link.
    assert b.post(url, data=dict(data, _lease=extract(second, "_lease"), tools=str(tool.id))).status_code == 409
    db.session.rollback()
    assert not db.session.get(Article, article.id).tools
    post(b, f"/masterdata/tools/delete/{tool.id}", 409)
    command(b, b.get(tool_url), "watch")
    db.session.get(Lock, ("tools",tool.id)).expires = 1
    db.session.commit()
    service.scan()
    service.scan()
    assert Notice.query.count() == 2 and Watch.query.count() == 0
    assert a.post(tool_url, data=dict(_lease=extract(other, "_lease"))).status_code == 409
    released = command(b, second, "end")
    assert released.location == "/masterdata/articles/list"
    assert b.get(released.location).status_code == 200 and not Lock.query.count()
    assert a.post(url, data=data).status_code == 409
    assert a.post(url, data={}).status_code == 409
    # The same account in another browser must not share the lease.
    other_browser = login(people[0])
    with other_browser.session_transaction() as state:
        state["access_csrf"] = "different-session"
    third = a.get(url)
    assert "Benachrichtigen, wenn frei" in other_browser.get(url).text
    assert other_browser.post(url, data=dict(data,_lease=extract(third, "_lease"))).status_code == 409
    from flask import url_for
    with app.test_request_context():
        logout_url = url_for("auth.logout")
    a.get(logout_url)
    assert not Lock.query.count()
    a = login(people[0])
    from factoryos.models.machine import Machine
    from factoryos.modules.masterdata.customers.models import Customer
    from factoryos.modules.masterdata.materials.models import Material
    from factoryos.modules.quality.gauges.models import Gauge, GaugeGroup
    from factoryos.modules.orders.models import Order
    items = [
        ("machines.edit", "machine_id", Machine(machine_no="M-1", machine_status="aktiv")),
        ("materials.edit", "material_id", Material(material_no="X", name="ABS")),
        ("customers.edit", "customer_id", Customer(customer_no="K1", name="Test", active=True)),
        ("orders.edit", "order_id", Order(order_no="O-1",status="offen",target_qty=12)),
        ("quality_gauges.gauge_edit", "gauge_id", Gauge(gauge_no="G-1",name="Test", status="active")),
        ("quality_gauges.group_form", "group_id", GaugeGroup(group_code="T01", name="Test")),
        ("admin_users.edit_user", "user_id", people[2]),
    ]
    db.session.add_all([row for ep, name, row in items])
    db.session.commit()
    for ep, name, row in items:
        with app.test_request_context():
            path = url_for(ep, **{name:row.id})
        owner_page = a.get(path)
        assert "Anna (du)" in owner_page.text, (ep,owner_page.status_code)
        assert "Benachrichtigen, wenn frei" in b.get(path).text, ep
        values = dict(role_id=role.id, username=row.username, active="1") if ep == "admin_users.edit_user" else {}
        post(b, path, 409, **values)
        done = command(a, owner_page, "end")
        with app.test_request_context():
            assert done.location == url_for(OVERVIEWS[ep]), (ep, done.location)
        assert a.get(done.location).status_code == 200, ep
    assert not Lock.query.count()
    db.session.remove()

gate = Barrier(2)
def race(client):
    gate.wait()
    return client.get(url).text

with ThreadPoolExecutor(max_workers=2) as pool:
    pages = list(pool.map(race, (a, b)))
assert sum(" (du)" in page for page in pages) == 1
assert sum("Benachrichtigen, wenn frei" in page for page in pages) == 1
print("PASS: schema twice, editors, simultaneous claims, save, delete, renewal, timeout, cancellation, private inbox, stale forms")
