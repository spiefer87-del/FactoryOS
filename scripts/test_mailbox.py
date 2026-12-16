"""Private mail, notification routing and incremental 1.6 upgrade. SQLite in memory."""
import re
import runpy
import secrets
from pathlib import Path

fixture = runpy.run_path(str(Path(__file__).with_name("test_notifications.py")))
app = fixture["app"]
a, b, c, submit, count = [fixture[k] for k in ("a", "b", "c", "submit", "count")]
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.notifications import service
from factoryos.modules.notifications.models import Message, Notice, Recipient
from scripts.notification_worker import install

base = "/notifications/"
csrf = {"access_csrf": "test-csrf"}


def send_form(client, uid, **extras):
    page = client.get(base+"new")
    assert page.status_code == 200
    nonce = re.search('name="submission" value="([a-f0-9]{32})"', page.text).group(1)
    return dict(recipient=uid, subject="Prüfung", body="Hallo <script>test</script>\nZeile 2",
                submission=nonce, **extras)


with app.app_context():
    assert db.engine.url.database in (None, ":memory:")
    manager = User.query.filter_by(username="test").one()
    reader = User.query.filter_by(username="qs-privat").one()
    delegate = User.query.filter_by(username="no-access").one()
    # Upgrade existing data twice with a populated 1.6 inbox and rules.
    previous = [(n.id,n.read_at,n.event_key) for n in Notice.query.all()]
    routing = [(r.topic,r.target,r.user_id,r.revision) for r in Recipient.query.all()]
    Message.__table__.drop(db.engine)
    Permission.query.filter_by(name="notifications.manage").delete()
    db.session.commit()
    install(True)
    assert not db.inspect(db.engine).has_table("internal_message")
    install()
    install()
    assert previous and previous == [(n.id,n.read_at,n.event_key) for n in Notice.query.all()]
    assert routing and routing == [(r.topic,r.target,r.user_id,r.revision) for r in Recipient.query.all()]
    right = Permission.query.filter_by(name="notifications.manage").one()
    inspect = Permission(name="quality.inspect")
    reader.role.permissions = [inspect, Permission.query.filter_by(name="quality.view").one()]
    db.session.commit()
    for path in ("/admin/notifications", base+"recipients"):
        assert b.get(path).status_code == 403
        assert b.post(path, data=dict(**csrf,topic="gauges",target=0,revision=1,user_id=reader.id)).status_code==403
        assert a.get(path).status_code == 200
    assert "Zuständigkeiten verwalten" in a.get("/admin/permissions/matrix").text
    assert c.get("/admin/").status_code == 403
    delegate.role.permissions.append(right)
    db.session.commit()
    assert "/admin/notifications" in c.get("/admin/").text
    assert c.get("/admin/permissions/matrix").status_code == 403
    assert c.get("/admin/notifications?topic=faults").status_code == 200
    assert c.post("/admin/notifications",data=dict(**csrf,topic="faults",target=0,revision=0,user_id=manager.id)).status_code==303
    assert db.session.get(Recipient,("faults",0)).user_id == manager.id
    assert c.post("/admin/notifications").status_code==400
    assert "Zuständigkeiten" not in a.get(base).text
    assert "Benachrichtigung einrichten" not in b.get("/quality/gauges/").text
    for client in (a,b,c):
        assert base not in client.get(base).text.split('<aside id="sidebar"')[1].split('</aside>')[0]
    assert app.test_client().get(base+"sent").status_code == 302
    assert b.post(base+"new").status_code == 400
    before = count(c)
    form = send_form(b,delegate.id)
    for k,v in (("subject","  "),("subject","x"*121),("recipient",reader.id),
                ("recipient",999999),("body","   "),("body","x"*5001),("submission","bad")):
        submit(b,"new",400,**{**form,k:v})
    delegate.active=False
    db.session.commit()
    submit(b,"new",400,**form)
    delegate.active=True
    db.session.commit()
    assert Message.query.count()==0
    assert submit(b,"new",**form).location.endswith("/notifications/sent")
    submit(b,"new",**form)
    submit(b,"new",400,**{**form,"body":"anderer Text"})
    msg = Message.query.one()
    path = base+"messages/"+str(msg.id)
    reply = "new?reply="+str(msg.id)
    assert count(c)==before+1
    assert a.get(path).status_code==404 and a.get(base+reply).status_code==404
    assert a.get(base+"sent").text.find("Zeile 2")==-1
    submit(a,"read",404,id=msg.id,kind="mail",action="open")
    submit(b,"read",404,id=msg.id,kind="mail",action="read")
    assert "Zeile 2" in b.get(base+"sent").text and "Zeile 2" not in b.get(base).text
    for mode in ("open","mail","unread","alerts","history"):
        html=c.get(base+"?show="+mode).text
        assert ("Zeile 2" in html)==(mode in ("open","mail","unread"))
    assert "&lt;script&gt;" in c.get(path).text and msg.read_at is None
    assert submit(c,"read",kind="mail",id=msg.id,action="open").location.endswith(path)
    assert count(c)==before and "Antworten" in c.get(path).text
    submit(c,"read",kind="mail",id=msg.id,action="unread")
    assert count(c)==before+1
    assert "AW: Prüfung" in c.get(base+reply).text
    answer = dict(submission=secrets.token_hex(16),recipient=reader.id,subject="AW: Prüfung",body="Alles erledigt.")
    submit(c,reply,400,**{**answer,"recipient":manager.id})
    submit(a,reply,404,**answer)
    submit(c,reply,**answer)
    assert count(c)==before and Message.query.count()==2
    response = Message.query.filter_by(parent_id=msg.id).one()
    assert response.sender_id==delegate.id and response.recipient_id==reader.id
    assert "Zeile 2" in b.get(base+"messages/"+str(response.id)).text
    assert "Alles erledigt." in b.get(base+"?show=unread").text
    assert "Alles erledigt." not in a.get(base).text
    submit(b,"read",id="all",show="alerts")
    assert count(b)==1
    submit(b,"read",id="all",show="mail")
    assert count(b)==0
    delegate.role.permissions.remove(right)
    db.session.commit()
    assert c.get("/admin/notifications").status_code==403
    assert "Alles erledigt." in c.get(base+"sent").text
    for i in range(22):
        db.session.add(Message(sender_id=reader.id,recipient_id=delegate.id,submission=secrets.token_hex(16),
                               subject=f"Folge {i}",body="Intern"))
    db.session.commit()
    service.scan()
    assert count(c)==22 and "Seite 2 von 2" in c.get(base+"?page=2").text
    assert "Seite 2 von 2" in b.get(base+"sent?page=2").text
    assert "Zeile 2" in c.get(base+"?page=2").text
    submit(c,"read",id="all")
    assert count(c)==0 and not Notice.query.filter_by(delivery="pending").count()
    install()
    assert Message.query.count()==24
print("PASS: 1.6 upgrade, admin delegation, recipient privacy, sender privacy, combined inbox, reply, replay, validation, paging")
