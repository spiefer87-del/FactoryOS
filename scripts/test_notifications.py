"""In-memory integration suite. No network, messaging, live accounts or hardware."""
from datetime import datetime, timedelta
from pathlib import Path
import runpy

fixture = runpy.run_path(str(Path(__file__).with_name("test_sampling_orders.py")))
app = fixture["app"]
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.models.machine import Machine
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.production.models import TimeBooking
from factoryos.modules.quality.gauges.models import Gauge
from factoryos.modules.notifications import service, telegram
from factoryos.modules.notifications.models import Channel, Notice, Pairing, Recipient, TABLES
from scripts.notification_worker import install

base = "/notifications/"
token = "test-csrf"


def login(user):
    c = app.test_client()
    with c.session_transaction() as s:
        s.update(_user_id=str(user.id), _fresh=True, access_csrf=token)
    return c


def submit(c, path, status=303, **values):
    r = c.post(base+path, data={"access_csrf":token, **values})
    assert r.status_code==status,(r.status_code,r.text[:200])
    return r


def count(c):
    return c.get(base+"count").json["count"]


with app.app_context():
    assert db.engine.url.database in (None,":memory:")
    for model in reversed(TABLES):
        model.__table__.drop(db.engine)
    install(True)
    assert not db.inspect(db.engine).has_table("notification")
    install()
    install()
    admin = User.query.filter_by(username="test").one()
    qa = Role(name="QS", active=True,permissions=[Permission(name="quality.view")])
    reader = User(username="qs-privat",active=True,role=qa,password_hash="unused")
    other = User(username="no-access",active=True,role=Role(name="no-access",active=True),password_hash="unused")
    today = service.today()
    prev = today-timedelta(days=1)
    g = Gauge(gauge_no="MM-1234",name="Messschieber",status="active",internal_interval=6,
              external_interval=24, internal_due=prev,external_due=today,next_calibration=prev)
    legacy = Gauge(gauge_no="MM-ALT",name="Lehre",status="active",next_calibration=prev)
    blocked = Gauge(gauge_no="MM-SPERRE",name="Lehre",status="blocked",next_calibration=prev)
    m = Machine(machine_no="ST-16",machine_status="aktiv")
    db.session.add_all([reader,other,g,legacy,blocked,m])
    db.session.commit()
    a,b,c = login(admin),login(reader),login(other)
    assert app.test_client().get(base).status_code==302
    assert b.get(base+"recipients").status_code==403
    assert c.get(base+"recipients?topic=faults").status_code==403
    assert a.get(base+"recipients?topic=faults").status_code==200
    assert a.post(base+"recipients").status_code==400
    assert a.post(base+"read").status_code==400
    assert a.post(base+"telegram").status_code==400
    service.scan()
    assert count(a)==count(b)==0
    assert "Standardempfänger" in a.get("/admin/notifications").text
    submit(a,"recipients",topic="gauges",target=0,revision=0,user_id=other.id)
    assert not Recipient.query.count()
    submit(a,"recipients",topic="gauges",target=0,revision=0,user_id=admin.id)
    assert count(a)==2 and count(b)==0
    submit(a,"recipients",topic="gauges",target=0,revision=0,user_id=reader.id)
    assert count(a)==2
    submit(a,"recipients",topic="gauges",target=g.id,revision=0,user_id=reader.id)
    assert count(a)==count(b)==1 and count(c)==0
    service.scan()
    service.scan()
    assert count(b)==1
    item=Notice.query.filter_by(user_id=reader.id).one()
    assert "Intern" in item.title and "MM-1234" in b.get(base).text
    assert a.get(base+"count").headers["Cache-Control"]=="private, no-store"
    submit(a,"read",404,id=item.id,action="open")
    dest = submit(b,"read",id=item.id,action="open")
    assert dest.location.endswith("/quality/gauges/"+str(g.id)) and count(b)==0
    service.scan()
    assert count(b)==0
    submit(b,"read",id=item.id,action="unread")
    assert count(b)==1
    service.scan(day=today+timedelta(days=1))
    assert count(b)==2
    submit(b,"read",id="all")
    assert count(b)==0 and count(a)==1
    g.internal_due=today+timedelta(days=90)
    db.session.commit()
    service.scan()
    assert "MM-1234" in b.get(base+"?show=history").text
    assert "MM-1234" not in b.get(base).text
    qa.active=False
    db.session.commit()
    assert b.get(base).status_code==403
    g.internal_due=prev
    db.session.commit()
    service.scan()
    assert count(a)==2
    qa.active=True
    db.session.commit()
    service.scan()
    assert count(a)==1 and count(b)==1
    qa.permissions.clear()
    db.session.commit()
    assert count(b)==0 and "MM-1234" not in b.get(base+"?show=history").text
    service.scan()
    assert count(a)==2
    # Telegram pairing and dispatch use a local stub, including failures.
    sent=[]
    updates=[]
    def api(method,**params):
        if method=="getMe":return {"id":555123,"username":"FactoryTestBot"}
        if method=="getUpdates":return list(updates)
        assert method=="sendMessage"
        sent.append(params)
        return True
    def incoming(number,cmd,kind="private"):
        updates[:]=[dict(update_id=number,message=dict(chat=dict(type=kind,id=123456),
                   text=cmd,**{"from":{"id":123456}}))]
        telegram.receive(api)
        updates.clear()
    incoming(1,"/start","group")
    assert not sent and not Pairing.query.count()
    incoming(2,"/start")
    state=service.monitor()
    state.telegram_status="ready"
    db.session.commit()
    code=sent[-1]["text"].splitlines()[-1]
    assert code not in Pairing.query.one().digest and state.cursor==3
    assert "FactoryTestBot" in a.get(base+"telegram").text
    submit(a,"telegram",action="pair",code=code,gauges=1,faults=1)
    assert Channel.query.one().chat_id==123456 and not Pairing.query.count()
    assert not telegram.pair(other.id,code,True,True)
    fault = TimeBooking(user_id=admin.id,machine_id=m.id,process="STOERUNG",type="START",
                        start_time=datetime.utcnow()-timedelta(minutes=1))
    db.session.add(fault)
    db.session.commit()
    service.scan()
    assert not Notice.query.filter_by(topic="faults").count()
    submit(a,"recipients",topic="faults",target=m.id,revision=0,user_id=admin.id)
    assert count(a)==3
    alert=Notice.query.filter_by(topic="faults").one()
    assert alert.delivery=="pending" and "ST-16" in alert.body
    def offline(*args,**kw):
        raise telegram.DeliveryError(429,180)
    try:telegram.dispatch(offline)
    except telegram.DeliveryError:pass
    assert alert.delivery=="retry" and alert.retry_at>datetime.utcnow()+timedelta(seconds=150)
    alert.retry_at=datetime.utcnow()-timedelta(seconds=1)
    db.session.commit()
    telegram.dispatch(api)
    telegram.dispatch(api)
    assert len(sent)==2 and "Maschinenstörung" in sent[-1]["text"] and "ST-16" not in sent[-1]["text"]
    assert submit(a,"read",id=alert.id,action="open").location.endswith(f"/machine/{m.id}/control")
    fault.end_time=datetime.utcnow()
    db.session.commit()
    service.scan()
    assert alert.resolved_at and count(a)==2
    g.external_due=prev
    db.session.commit()
    service.scan()
    assert Notice.query.filter_by(delivery="pending").count()==1
    incoming(3,"/stop")
    assert not Channel.query.count() and not Notice.query.filter_by(delivery="pending").count()
    incoming(4,"/start")
    link=Pairing.query.one()
    link.expires_at=datetime.utcnow()-timedelta(seconds=1)
    db.session.commit()
    assert not telegram.pair(admin.id,sent[-1]["text"].splitlines()[-1],True,True)
    install()
    assert count(a)==3 and service.monitor().last_scan
print("PASS: Migration, Terminwechsel, getrennte Fristen, Berechtigungen, Zuständigkeiten, Störungen, private Postfächer, Telegram-Kopplung, Wiederholung, Trennen")
