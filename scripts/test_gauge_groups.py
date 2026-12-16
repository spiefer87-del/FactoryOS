"""Integration tests with the isolated in-memory gauge fixture, never the deployed DB."""
import runpy
from pathlib import Path

fixture = runpy.run_path(str(Path(__file__).with_name("test_gauges.py")))
from factoryos.extensions import db
from factoryos.modules.quality.gauges.models import Gauge, GaugeGroup
from factoryos.modules.quality.gauges.groups import DEFAULT_GROUPS
from scripts.upgrade_gauges import run_upgrade

app = fixture["app"]
admin, reader = fixture["admin"], fixture["reader"]
home, csrf = fixture["BASE"], fixture["CSRF"]
groups = home + "groups"
new = groups + "/new"


def post(path, data, status=303):
    response = admin.post(path, data=dict(access_csrf=csrf, **data))
    assert response.status_code == status, (path, response.status_code, response.text[:150])
    db.session.expire_all()


with app.app_context():
    # Simulate the installed 1.5 database, including existing devices and history.
    assert db.engine.url.database in (None, ":memory:")
    GaugeGroup.__table__.drop(db.engine)
    run_upgrade(True)
    assert not db.inspect(db.engine).has_table("gauge_group")
    run_upgrade()
    run_upgrade()
    assert {g.group_code for g in GaugeGroup.query.all()} == set(DEFAULT_GROUPS)
    assert groups in admin.get(home).text
    assert "Gruppe anlegen" in admin.get(groups).text
    assert "Gruppe anlegen" not in reader.get(groups).text
    assert reader.get(new).status_code == 403
    assert reader.post(new, data=dict(access_csrf=csrf)).status_code == 403
    assert admin.post(new).status_code == 400
    data = dict(group_code="pm-130", name="Sondermessuhr", variant="digital",
                internal_interval="3", external_interval="18", active="1")
    for bad in (dict(group_code="100"), dict(group_code="custom"), dict(group_code="A/B"),
                dict(variant="x"), dict(internal_interval="0"), dict(external_interval="121"),
                dict(name=" "), dict(active="bad")):
        post(new, data | bad, 422)
    post(new, data)
    post(new, data | dict(group_code="PM-130"), 422)
    group = GaugeGroup.query.filter_by(group_code="PM-130").one()
    edit = f"{groups}/{group.id}/edit"
    assert reader.get(edit).status_code == 403
    assert reader.post(edit, data=dict(access_csrf=csrf)).status_code == 403
    assert admin.get(edit).status_code == 200
    assert 'data-internal="3" data-external="18"' in admin.get(home+"new").text
    assert "Sondermessuhr" in admin.get("/activity/?type=gauge_group").text
    device = dict(gauge_no="PM-1", name="Eigene Bezeichnung", group_code=group.group_code,
                  internal_interval="8", external_interval="36", internal_last="2026-01-01",
                  external_last="2026-02-02")
    post(home+"new", device | dict(group_version="1-999"), 422)
    post(home+"new", device)
    gauge = Gauge.query.filter_by(gauge_no="PM-1").one()
    assert gauge.gauge_type=="Sondermessuhr" and gauge.variant=="digital"
    assert "PM-1" in admin.get(home+"?group=PM-130").text
    old_version = gauge.revision
    def fixed():
        return (gauge.name, gauge.gauge_no, gauge.internal_interval, gauge.external_interval,
                gauge.internal_due, gauge.external_due, gauge.next_calibration,
                [(e.id,e.inspection_scope,e.next_calibration) for e in gauge.calibrations])
    before = fixed()
    post(edit, data | dict(revision=1,internal_interval="1",external_interval=""))
    assert group.internal_interval == 1 and not group.external_interval
    assert fixed()==before
    post(edit, data | dict(revision=1), 409)
    changed = data | dict(revision=2,group_code="131", name="Messuhr klein", variant="analog")
    post(edit, changed, 422)
    post(edit, changed | dict(confirm_count="2"), 422)
    post(edit, changed | dict(confirm_count="1",group_code="120"), 422)
    assert group.group_code==gauge.group_code=="PM-130" and gauge.revision==old_version
    post(edit, changed | dict(confirm_count="1"))
    assert gauge.gauge_type=="Messuhr klein" and gauge.variant=="analog" and gauge.group_code=="131"
    assert fixed()==before and gauge.revision == old_version+1
    post(home+f"{gauge.id}/edit", device | dict(revision=old_version), 409)
    assert "PM-1" in admin.get(home+"export.csv?group=131").text
    post(edit, changed | dict(revision=3,active="0"))
    assert 'value="131"' not in admin.get(home+"new").text
    assert 'value="131"' in admin.get(home+f"{gauge.id}/edit").text
    assert "PM-1" in admin.get(home+"?group=131").text
    post(home+"new", device | dict(group_code="131",gauge_no="PM-2"), 422)
    post(edit, changed | dict(revision=4,active="1"))
    assert 'value="131"' in admin.get(home+"new").text
    default = GaugeGroup.query.filter_by(group_code="400").one()
    post(f"{groups}/{default.id}/edit",dict(revision=1,group_code="405",name="Prüfstifte",
         variant="",active="0",confirm_count="1"))
    run_upgrade()
    db.session.expire_all()
    assert GaugeGroup.query.count()==14 and not GaugeGroup.query.filter_by(group_code="400").first()
    assert Gauge.query.filter_by(gauge_no="ALT-1").one().group_code=="405"
    assert not default.active and fixed()==before
print("PASS: Migration 1.5, Gruppen, Rechte, Zuordnung, Konflikte, Aktivität, Fristen, Reaktivierung")
