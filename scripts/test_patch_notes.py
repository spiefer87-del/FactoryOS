"""Per-user read receipts, manual fallback, old tabs and future releases, isolated SQLite."""
import runpy
from pathlib import Path
from unittest.mock import patch

fixture = runpy.run_path(str(Path(__file__).with_name("test_sampling_orders.py")))
app = fixture["app"]
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.profile import routes
from factoryos.modules.profile.models import UserPreference

URL = "/profile/patch-notes"
DOT = 'class="fos-unread"'
JSON = {"Accept":"application/json"}


def logged_in(uid):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(uid)
        session["_fresh"] = True
    return client


def receipt(uid):
    db.session.expire_all()
    return db.session.get(UserPreference, (uid, "patch_notes"))


with app.app_context():
    alice = User(username="qs-01", active=True, password_hash="unused")
    bob = User(username="zweites-konto", active=True, password_hash="unused")
    db.session.add_all([alice,bob])
    db.session.commit()
    a,b = alice.id,bob.id
    anon = app.test_client()
    assert anon.get(URL).status_code==302 and DOT not in anon.get("/login").text
    first, second = logged_in(a), logged_in(b)
    version = routes.RELEASES[0]["version"]
    assert len({r["version"] for r in routes.RELEASES}) == len(routes.RELEASES)
    assert DOT in first.get("/").text and DOT in second.get("/profile/").text
    fragment = first.get(URL + "?dialog=1")
    assert fragment.status_code == 200 and 'no-store' in fragment.headers["Cache-Control"]
    assert '<header class="navbar"' not in fragment.text
    assert routes.RELEASES[0]["title"] in fragment.text
    assert 'Als gelesen markieren' in first.get(URL).text
    assert receipt(a) is None
    with first.session_transaction() as session:
        data = dict(csrf_token=session["preferences_csrf"],account_id=a,version=version)
    for wrong in (dict(account_id=b), dict(csrf_token="wrong")):
        assert first.post(URL,data=data|wrong,headers=JSON).status_code==403
    assert first.post(URL,data=data|dict(version="invalid"),headers=JSON).status_code==409
    assert receipt(a) is None and receipt(b) is None
    assert first.post(URL,data=data,headers=JSON).json == {"read":version}
    assert receipt(a).values=={"last_read":version}
    saved = receipt(a).version
    assert first.post(URL,data=data).status_code==303 and receipt(a).version==saved
    assert DOT not in logged_in(a).get("/").text and DOT in second.get("/").text
    assert routes.RELEASES[0]["title"] in first.get(URL).text
    assert first.get("/profile/preferences/patch_notes").status_code==404
    future = dict(routes.RELEASES[0], version="99.42", title="Neue Funktionen <Test>")
    with patch.object(routes,"RELEASES",(future,*routes.RELEASES)):
        html = first.get(URL).text
        assert DOT in html and "v99.42" in html and 'Frühere Versionen' in html
        assert routes.RELEASES[0]["title"] not in html and "Neue Funktionen &lt;Test&gt;" in html
        assert routes.RELEASES[1]["title"] in html
        assert first.post(URL,data=data,headers=JSON).status_code==409
        assert receipt(a).values["last_read"]==version
        assert first.post(URL,data=data|dict(version="99.42")).status_code==303
        assert DOT not in logged_in(a).get("/").text and DOT in second.get("/").text
        assert receipt(a).values["last_read"]=="99.42" and receipt(b) is None

print("PASS: release notes, isolation, two devices, future release, stale page, CSRF, history, read-only GET")
