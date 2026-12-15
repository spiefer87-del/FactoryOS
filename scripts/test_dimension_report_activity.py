"""Run the real report workflow in the existing in-memory test app, then check its feed."""
from pathlib import Path
import runpy

fixture = runpy.run_path(str(Path(__file__).with_name("test_dimension_reports.py")))
app = fixture["app"]

from factoryos.core.models.change_log import ChangeLog
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.dimension_reports.models import DimensionReport

BASE = fixture["BASE"]
CSRF = fixture["CSRF"]
admin = fixture["admin"]
url = fixture["url"]
article = "ART-QS-1"
kind = "dimension_report"


def feed(client, **filters):
    response = client.get("/activity/", query_string={"type": kind, "limit": "all", **filters})
    assert response.status_code == 200
    return response.text


with app.app_context():
    logs = ChangeLog.query.filter_by(entity_type=kind)
    before = logs.count()
    html = feed(admin)
    assert 'value="dimension_report" selected' in html and 'Maßberichte</option>' in html
    assert 'Maßbericht #' in feed(admin, type="")
    assert 'Maßbericht #' not in feed(admin, type="qm_plan")
    assert html.count('Maßbericht angelegt (Altbestand)') == 1
    assert html.count('data-activity-source="dimension_report_history"') == 1
    assert html.count('data-activity-source="change_log"') == before
    assert '&lt;Kunde&gt;' in html and '<Kunde>' not in html
    assert 'WK-ART-1' in html and 'Istwert Teil 7' in html and '10,17' in html
    assert "Drehung" in html and '15°' in html
    assert 'stamps_kept' not in html and 'drawing_replace' not in html and 'stamps_reset' not in html
    assert 'reading_' not in html and 'revision_token' not in html and 'broken.pdf' not in html
    assert 'Keine weiteren inhaltlichen Änderungen protokolliert' not in html
    assert logs.count() == before
    for label in ('Berichtsdaten geändert', 'Zeichnung hochgeladen', 'Zeichnung ersetzt',
                  'Zeichnung entfernt', 'Zeichnung und Prüfmerkmale gelöscht', 'Stempel übernommen',
                  'Stempel zurückgesetzt', 'Prüfmerkmal mit Stempel angelegt', 'Stempel gesetzt',
                  'Stempel verschoben', 'Stempel gedreht', 'Stempel und Prüfmerkmal gelöscht',
                  'Prüfmerkmal angelegt', 'Prüfmerkmal geändert', 'Maßbericht gelöscht',
                  'Maßbericht als PDF exportiert', 'Zeichnung als PDF exportiert'):
        assert label in html, label
    assert logs.filter_by(entity_id=fixture["disposable_id"], action="delete").count() == 1
    deleter = User.query.filter_by(username="qs-delete").one()
    assert "Maßbericht gelöscht" in feed(admin, actor=deleter.id, q="gelöscht " + article)
    assert "Maßbericht angelegt" not in feed(admin, actor=deleter.id)
    assert "Stempel gedreht" in feed(admin, q="BREITE gedreht art-qs-1", limit="5")
    assert "Stempel gedreht" not in feed(admin, q="unbekannter Suchtext")
    assert 'Maßbericht #' not in feed(admin, actor='system')
    assert fixture["reader"].get("/activity/").status_code == 403
    no_quality = fixture["test_role"]("activity-only", ["activity.view"])
    for selected in ("", kind):
        restricted = feed(no_quality, type=selected)
        assert "Maßbericht #" not in restricted and "qs-delete" not in restricted
        assert 'value="dimension_report"' not in restricted and article not in restricted
    viewer = fixture["test_role"]("activity-qs", ["activity.view", "quality.view"])
    assert "Stempel verschoben" in feed(viewer)

    # Reading, previewing, failed writes and no-op edits produce no extra events.
    report = db.session.get(DimensionReport, fixture["report_id"])
    point = report.points[0]
    form, marker = fixture["form"], fixture["marker"]
    admin.get(url)
    admin.get(url + "/drawing")
    admin.get(url + "/delete")
    assert form(url + "/drawing/remove", dict(confirm_remove="yes", remove_scope="all")).status_code == 200
    assert form(url + "/drawing/preview", dict(drawing=(fixture["png"](), "test.png"))).status_code == 200
    assert form(url + "/metadata", dict(fixture["META"], reason="unknown")).status_code == 400
    marker("update_characteristic_position", dict(id=point.id, x=point.pos_x, y=point.pos_y))
    marker("rotate_characteristic_marker", dict(id=point.id, rotation=point.rotation))
    assert logs.count() == before

    # A single reading changes, is cleared, and is not copied into another sample.
    edit = url + "/measurement/" + str(point.id)
    values = dict(fixture["POINT"], sample_reading=["", "", "10,18", "", "", "", ""])
    assert form(edit, values).status_code == 303
    assert form(edit, values).status_code == 303
    assert logs.count() == before + 1
    values["sample_reading"][2] = ""
    assert form(edit, values).status_code == 303
    assert logs.order_by(ChangeLog.id.desc()).first().changes["reading_3"] == {"old": "10,18", "new": None}
    assert "Istwert Teil 3" in feed(admin, q="Istwerte geändert 10,18")
    assert form(edit + "/remove", {}).status_code == 303
    assert "Prüfmerkmal gelöscht" in feed(admin, q="Breite gelöscht")

    # A recycled report number must not duplicate creation entries.
    new_url = fixture["create"](title="Neue Prüfung")
    assert feed(admin).count('Maßbericht angelegt (Altbestand)') == 1
    assert feed(admin, q="Neue Prüfung").count('data-activity-source=') == 1

print("PASS: Maßbericht-Aktivitäten, Altbestand, Berechtigungen, Filter und Suche")
