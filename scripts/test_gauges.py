"""Integration tests with the existing isolated SQLite fixture."""
import runpy
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas

fixture = runpy.run_path(str(Path(__file__).with_name("test_sampling_orders.py")))
app = fixture["app"]
from factoryos.extensions import db
from factoryos.core.models.change_log import ChangeLog
from factoryos.modules.quality.gauges.models import Gauge, GaugeCalibration
from factoryos.modules.quality.gauges import calibration_service as svc
from factoryos.modules.quality.inspection_plan.models import (
    QualityInspectionPlan, QualityInspectionPlanVersion, QualityInspectionSection)
from factoryos.modules.quality.inspection_plan.services.builder_service import readiness_errors, revision_token
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.admin.permissions.models import Permission
from factoryos.models.user import User
from scripts.upgrade_gauges import run_upgrade, COLUMNS

BASE = "/quality/gauges/"
CSRF = "gauge-test"
day = svc.today()


def login(user):
    c = app.test_client()
    with c.session_transaction() as s:
        s.update(_user_id=str(user.id), _fresh=True, access_csrf=CSRF)
    return c


with app.app_context():
    # Simulate the original tables, including a stored instrument and historical entry.
    legacy = Gauge(gauge_no="ALT-1", name="Lehre", next_calibration=day - timedelta(days=1))
    db.session.add(legacy)
    db.session.flush()
    db.session.add(GaugeCalibration(gauge_id=legacy.id, result="ok", certificate_no="Altbestand"))
    db.session.commit()
    db.session.remove()
    with db.engine.begin() as conn:
        for table, columns in COLUMNS.items():
            for column in columns:
                conn.exec_driver_sql(f'ALTER TABLE "{table}" DROP COLUMN "{column}"')
    run_upgrade(True)
    run_upgrade()
    run_upgrade()
    assert Gauge.query.one().revision == 1 and GaugeCalibration.query.one().certificate_no == "Altbestand"
    assert svc.calculate_next_calibration(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert svc.calculate_next_calibration(date(2024, 2, 29), 12) == date(2025, 2, 28)
    for offset, state in ((-1,"overdue"), (0,"warning"), (30,"warning"), (31,"ok")):
        assert svc.calibration_status(Gauge(next_calibration=day + timedelta(days=offset)),day) == state
    admin = login(db.session.merge(fixture["user"]))
    role = Role(name="qs-view", active=True, permissions=[
        Permission.query.filter_by(name="quality.view").first() or Permission(name="quality.view")])
    reader_user = User(username="qs-reader", password_hash="unused", active=True, role=role)
    db.session.add(reader_user)
    db.session.commit()
    reader = login(reader_user)
    assert BASE in admin.get("/quality/dashboard").text
    assert "ALT-1" in reader.get(BASE).text and "Messmittel anlegen" not in reader.get(BASE).text
    assert reader.get(BASE+"new").status_code == 403
    assert admin.get(BASE+"new").status_code == 200
    assert admin.post(BASE+"new").status_code == 400
    values = dict(access_csrf=CSRF, gauge_no="qs-01", name="Messschieber", gauge_type="Länge",
                  measuring_range="0 bis 150 mm", resolution="0,01 mm", location="Labor", calibration_interval="12")
    for bad in [dict(calibration_interval="0"),dict(name=" "),dict(last_calibration=day+timedelta(days=1))]:
        assert admin.post(BASE+"new",data=values | bad).status_code == 422
    initial = values | {"gauge_no":"QS-Start","last_calibration":day.isoformat()}
    assert admin.post(BASE+"new", data=initial).status_code == 303
    existing = Gauge.query.filter_by(gauge_no="QS-START").one()
    assert existing.calibrations[0].result == "ok" and svc.usable(existing)
    response = admin.post(BASE+"new", data=values)
    assert response.status_code == 303
    link = response.location
    g = Gauge.query.filter_by(gauge_no="QS-01").one()
    assert not svc.usable(g)
    assert admin.post(BASE+"new",data=values | {"gauge_no":" QS-01 "}).status_code == 422
    assert admin.get(link).status_code == admin.get(link+"/edit").status_code == 200
    assert "QS-01" in admin.get(BASE+"?q=schieber+labor&due=unknown").text
    assert "QS-01" not in admin.get(BASE+"?due=overdue").text
    assert "ALT-1" not in reader.get(BASE+"export.csv?site=Labor").data.decode("utf-8-sig")

    def current():
        db.session.expire_all()
        return g.revision

    def save(path, expected=303, **data):
        response = admin.post(link+path, data={"access_csrf":CSRF,"revision":current(), **data})
        assert response.status_code == expected,(path,response.status_code,response.text[:300])
        db.session.expire_all()
        return response

    for path in ("/edit","/status","/calibration/new","/certificate/1"):
        assert reader.post(link+path,data={"access_csrf":CSRF}).status_code == 403
    old = current()
    save("/edit", **(values | {"serial_no":"ABC", "name":"Messschieber <digital>"}))
    assert "&lt;digital&gt;" in admin.get(link).text
    save("/status",409,revision=old,status="inactive",reason="Parallel")
    assert g.status == "active"
    cal = "/calibration/new"
    assert admin.get(link+cal).status_code == 200
    save(cal,422,calibration_date=day,result="maybe")
    save(cal,422,calibration_date=day+timedelta(days=1),result="ok")
    save(cal,calibration_date=day,result="ok",laboratory="QS",certificate_no="CERT01")
    assert svc.usable(g)
    due = g.next_calibration
    entry = g.calibrations[0]
    assert entry.recorded_by and entry.laboratory=="QS"
    cert = f"/certificate/{entry.id}"
    save(cert,document=(BytesIO(b"wrong"),"test.pdf"))
    assert not entry.certificate_pdf
    pdf = BytesIO()
    doc = Canvas(pdf)
    doc.drawString(40,40,"Test")
    doc.save()
    blob = pdf.getvalue()
    save(cert, document=(BytesIO(blob),"test.pdf"))
    assert reader.get(link+cert+".pdf").status_code == 403
    assert admin.get(link+cert+".pdf").data == blob
    assert reader.get(link+"/label.pdf").status_code == 403
    assert admin.get(link+"/label.pdf").data.startswith(b"%PDF-")
    save(cert,409,document=(BytesIO(blob),"test.pdf"))
    save("/status",status="inspection",reason="Im Labor")
    assert not svc.usable(g)
    save("/status",status="active",reason="Rückgabe")
    assert svc.usable(g)
    save("/edit",**(values | {"calibration_interval":"6"}))
    assert g.next_calibration == due
    plan = QualityInspectionPlan(article=db.session.merge(fixture["article"]),tool=db.session.merge(fixture["tool"]))
    v = QualityInspectionPlanVersion(plan=plan, revision="1.0",status="draft")
    section = QualityInspectionSection(version=v,section_type="gauge",title="Lehre",
        inspection_settings={"frequency":"Start","sample_size":"1","responsible":"QS"})
    db.session.add_all([plan,v,section])
    db.session.commit()
    prefix=f"/quality/inspection-plans/section/{section.id}/"
    def assign(endpoint="gauge"):
        response=admin.post(prefix+endpoint,data=dict(access_csrf=CSRF,revision_token=revision_token(v),
                             gauge_id=g.id,name="Breite",method="Anlegen"))
        db.session.rollback()
        return response.status_code
    assert assign()==303 and not readiness_errors(v)
    assert "Prüfplan " in admin.get(link).text
    save(cal,calibration_date=day,result="failed")
    assert g.status=="blocked" and g.next_calibration is None and readiness_errors(v)
    assert assign()==422 and assign("add_gauge_check")==422
    save("/status",status="active",reason="Test")
    assert g.status=="blocked"
    save(cal,422,calibration_date=day-timedelta(days=1),result="ok")
    save(cal,calibration_date=day,result="ok")
    assert svc.usable(g) and not readiness_errors(v)
    assert len(g.calibrations)==3
    assert ChangeLog.query.filter_by(entity_type="gauge",entity_id=g.id,action="calibration").count()==3
    assert "CERT01" in admin.get("/activity/?type=gauge&q=CERT01").text
    assert "Nicht bestanden" in admin.get("/activity/?type=gauge").text
print("PASS: Messmittel, Migration, Fristen, Status, Rechte, Kalibrierungen, Zertifikate, Aktivitäten, Prüfpläne")
