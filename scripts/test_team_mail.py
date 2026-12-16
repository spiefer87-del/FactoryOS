"""Private copies, downloads, scoped order links and upgrades. No external delivery."""
from io import BytesIO
from pathlib import Path
import runpy
import secrets

from PIL import Image
from reportlab.pdfgen.canvas import Canvas

fixture = runpy.run_path(str(Path(__file__).with_name("test_mailbox.py")))
app, a, b, c, submit, count = [fixture[k] for k in ("app", "a", "b", "c", "submit", "count")]
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.notifications import service
from factoryos.modules.notifications.models import Message, MessageContext, MessageFile
from factoryos.modules.orders.models import Order
from scripts.notification_worker import install

base = "/notifications/"
image = BytesIO()
Image.new("RGB", (4, 4), "blue").save(image, "PNG")
png = image.getvalue()
document = BytesIO()
canvas = Canvas(document)
canvas.drawString(10, 120, "Test")
canvas.save()
pdf = document.getvalue()


def payload(ids, title="Intern", uploads=(), submission=None):
    return dict(submission=submission or secrets.token_hex(16), recipient=ids, subject=title,
                body="Nur für Empfänger", attachments=[(BytesIO(v), k) for k,v in uploads])


with app.app_context():
    assert db.engine.url.database in (None, ":memory:")
    manager, reader, third = [User.query.filter_by(username=name).one()
                              for name in ("test", "qs-privat", "no-access")]
    # Mimic 1.6.1 (Message records with no extra tables or metadata).
    before = Message.query.count()
    with db.engine.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER IF EXISTS internal_mail_order_detach")
        MessageFile.__table__.drop(conn)
        MessageContext.__table__.drop(conn)
    install(True)
    install()
    install()
    assert before == Message.query.count() and "Zeile 2" in b.get(base+"sent?page=2").text
    members = [reader.id, third.id]
    for ids in (members*2, members+[99999], [manager.id], [], [reader.id, "invalid"]):
        submit(a, "new", 400, **payload(ids))
    for uploads in ([("readme.exe",png)], [("bild.png",b"unlesbar")], [("x.pdf",b"%PDF-1.6 invalid")],
                    [("t.png",png)]*4, [("x.png",b"x"*8388609)], [("bad.jpg", png)], [("x.png",b"")]):
        submit(a, "new", 400, **payload(members, uploads=uploads))
    assert before == Message.query.count() and MessageFile.query.count()==0
    start_b, start_c = count(b), count(c)
    token = secrets.token_hex(16)
    attachments = [("../Zeichnung.pdf",pdf),("Prüfung.png",png)]
    for _ in range(2):
        submit(a, "new", **payload(members,"Rundversand",attachments,token))
    submit(a, "new",400,**payload(members,"Rundversand",attachments[1:],token))
    assert Message.query.count()==before+2 and MessageFile.query.count()==2
    assert count(b)==start_b+1 and count(c)==start_c+1
    assert a.get(base+"sent").text.count("Rundversand")==1
    first, second = Message.query.filter_by(subject="Rundversand").order_by(Message.id).all()
    assert third.username not in b.get(base+f"messages/{first.id}").text
    assert reader.username not in c.get(base+f"messages/{second.id}").text
    file = MessageFile.query.filter_by(name="Zeichnung.pdf").one()
    def link(item):
        return base+f"messages/{item.id}/files/{file.id}"
    assert b.get(link(second)).status_code==404
    assert c.get(link(first)).status_code==404
    for client, item in ((a,first),(b,first),(c,second)):
        response = client.get(link(item))
        assert response.status_code==200 and response.data==pdf
        assert response.headers["Content-Disposition"].startswith("attachment")
        assert "no-store" in response.headers["Cache-Control"]
    submit(b, "read",id=first.id,kind="mail",action="open")
    assert count(b)==start_b and count(c)==start_c+1
    submit(c, "new?reply="+str(second.id),400,**payload([manager.id, reader.id]))
    submit(c, "new?reply="+str(second.id),**payload([manager.id],"Privatantwort"))
    assert count(c)==start_c and "Privatantwort" not in b.get(base).text
    assert "Privatantwort" in a.get(base).text
    assert b.get(link(Message.query.filter_by(subject="Privatantwort").one())).status_code==404
    order = Order(order_no="A-TEST-17", status="open", target_qty=20, article="TEST")
    project = Order(order_no="P-TEST", is_project=True)
    db.session.add_all([order,project])
    db.session.commit()
    oid = order.id
    path = base + f"orders/{oid}"
    create = f"new?order={oid}"
    assert b.get(path).status_code==403 and b.get(base+create).status_code==403
    assert a.get(base+f"new?order={project.id}").status_code==404
    assert a.get("/orders/"+str(oid)).status_code==200
    assert path in a.get("/orders/"+str(oid)).text
    submit(a, create,400,**payload(members))
    right=Permission(name="orders.view")
    reader.role.permissions.append(right)
    third.role.permissions.append(right)
    db.session.commit()
    submit(a, create,**payload([reader.id],"BezugTest",[("teil.png",png)]))
    msg=Message.query.filter_by(subject="BezugTest").one()
    file=MessageFile.query.filter_by(name="teil.png").one()
    assert "BezugTest" in b.get(path).text and "BezugTest" in a.get(path).text
    assert "BezugTest" not in c.get(path).text and c.get(link(msg)).status_code==404
    assert b.get(link(msg)).data==png
    assert b.get(base+f"messages/{first.id}/files/{file.id}").status_code==404
    prior=count(b)
    reader.role.permissions.remove(right)
    db.session.commit()
    assert count(b)==prior-1 and b.get(link(msg)).status_code==404 and b.get(path).status_code==403
    assert b.get(base+f"messages/{msg.id}").status_code==404 and "BezugTest" not in b.get(base).text
    submit(b, "read",404,id=msg.id,kind="mail",action="open")
    reader.role.permissions.append(right)
    db.session.commit()
    submit(b, "new?reply="+str(msg.id), **payload([manager.id],"Zurück"))
    assert "Zurück" in a.get(path).text and "Zurück" not in c.get(path).text
    db.session.delete(order)
    db.session.commit()
    db.session.expire_all()
    assert db.session.get(MessageContext,msg.id).order_id is None
    db.session.add(Order(id=oid, order_no="NEU",status="open"))
    db.session.commit()
    assert "BezugTest" not in a.get(path).text
    assert b.get(base+f"new?reply={msg.id}").status_code==404
    assert not MessageFile.query.filter_by(name="x.png").count()
    install()
    assert b.get(link(msg)).data==png
print("PASS: round mail, replay safety, personal read state, private replies, PDF and image files, order scoping, revocation and deleted orders")
