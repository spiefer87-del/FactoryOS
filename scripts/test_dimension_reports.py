"""Integration checks with synthetic reports and an isolated SQLite database."""
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
from unittest.mock import patch

from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ContentStream
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import inspect

fixture = runpy.run_path(str(Path(__file__).with_name("test_sampling_orders.py")))
app = fixture["app"]

from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.admin.permissions.models import Permission
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.dimension_reports.models import DimensionReport, DimensionResult
from factoryos.modules.dimension_reports.pdf import export_drawing
from factoryos.modules.sampling.models import SamplingOrder
from factoryos.modules.masterdata.articles.models import Article
from factoryos.modules.masterdata.tools.models import Tool
from scripts.upgrade_dimension_reports import run_upgrade

BASE = "/quality/dimension-reports"
CSRF = "measure-report-csrf"
META = dict(title="Erstmessung <Kunde>", reference="M-0815", reason="sampling",
            measured_on="2026-12-10")
POINT = dict(name="Breite", target_value="10", tolerance_minus="0,1", tolerance_plus="0,2", unit="mm")


def client_for(user):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(user.id)
        session["_fresh"] = True
        session["access_csrf"] = CSRF
    return client


def png(size=(1200, 850)):
    buffer = BytesIO()
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((50, 50, size[0] - 50, size[1] - 50), outline="#273948", width=4)
    draw.rectangle((90, 90, size[0] - 90, size[1] - 90), outline="#89939e", width=2)
    draw.ellipse((250, 170, 390, 310), outline="#273948", width=4)
    image.save(buffer, "PNG")
    buffer.seek(0)
    return buffer


def pdf_drawing(password=None, rotated=False):
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=A4, encrypt=password)
    pdf.rect(40, 50, 500, 720, stroke=1)
    pdf.drawString(60, 700, "Synthetic test drawing")
    pdf.showPage()
    pdf.drawString(60, 700, "Second page")
    pdf.save()
    buffer.seek(0)
    if rotated:
        first_page = PdfReader(buffer).pages[0]
        writer = PdfWriter()
        writer.add_page(first_page.rotate(90))
        buffer = BytesIO()
        writer.write(buffer)
        buffer.seek(0)
    return buffer


def page_images(page, reader):
    stream = ContentStream(page.get_contents(), reader)
    return [operands for index, (unused, operator) in enumerate(stream.operations)
            if operator == b"Do" and index > 0
            for operands, setup in [stream.operations[index - 1]] if setup == b"cm"]


with app.app_context():
    # Simulate the upgrade with existing sampling orders and the original QM schema.
    DimensionResult.__table__.drop(db.engine)
    DimensionReport.__table__.drop(db.engine)
    original_tables = set(inspect(db.engine).get_table_names())
    run_upgrade(check_only=True)
    assert set(inspect(db.engine).get_table_names()) == original_tables
    run_upgrade()
    run_upgrade()
    assert set(inspect(db.engine).get_table_names()) - original_tables == {
        "qm_dimension_reports", "qm_dimension_report_results"
    }

    user = db.session.merge(fixture["user"])
    article = Article(article_no="ART-QS-1", article_name="Deckel QS")
    tool = Tool(tool_no="WK-ART-1")
    article.tools.append(tool)
    db.session.add(article)
    other_article = Article(article_no="ART-QS-2", article_name="Gehäuse")
    other_tool = Tool(tool_no="WK-ART-2")
    other_article.tools.append(other_tool)
    db.session.add(other_article)
    db.session.commit()
    user_id = user.id
    META.update(article_id=str(article.id))
    tool_id = str(tool.id)
    with db.engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE qm_dimension_reports DROP COLUMN article_name")
        connection.exec_driver_sql("ALTER TABLE qm_dimension_reports DROP COLUMN sample_count")
        connection.exec_driver_sql("ALTER TABLE qm_dimension_reports DROP COLUMN drawing_width")
        connection.exec_driver_sql("ALTER TABLE qm_dimension_reports DROP COLUMN drawing_height")
        connection.exec_driver_sql("""
            INSERT INTO qm_dimension_reports (title, reason, reference, article_no, tool_no,
                measured_on, created_at, created_by_id, revision)
            VALUES ('Altbericht', 'other', '', '', '', '2026-12-10', CURRENT_TIMESTAMP, ?, 1)
        """, (user_id,))
        connection.exec_driver_sql("""
            INSERT INTO qm_dimension_report_results (report_id, sort_order, rotation, name,
                target_value, tolerance_minus, tolerance_plus, unit, readings, note)
            VALUES (1, 1, 0, 'Altes Merkmal', '10', '1', '1', 'mm', ?, '')
        """, (json.dumps(["10", "9", "10", "11", "10", "9"]),))
    run_upgrade(check_only=True)
    assert "article_name" not in {col["name"] for col in inspect(db.engine).get_columns("qm_dimension_reports")}
    run_upgrade()
    run_upgrade()
    legacy = db.session.get(DimensionReport, 1)
    assert legacy.article_name is None and legacy.sample_count == 6
    assert legacy.drawing_width is None and legacy.drawing_height is None
    assert legacy.points[0].readings == ["10", "9", "10", "11", "10", "9"]
    admin = client_for(user)
    reader_role = Role(name="dimension-reader", active=True)
    view = Permission.query.filter_by(name="quality.view").first() or Permission(name="quality.view")
    reader_role.permissions.append(view)
    reader_user = User(username="qs-reader", role=reader_role, active=True, password_hash="unused")
    outsider_user = User(username="no-qs-access", role=Role(name="no-qs", active=True),
                         active=True, password_hash="unused")
    db.session.add_all([reader_user, outsider_user])
    db.session.commit()
    reader, outsider = client_for(reader_user), client_for(outsider_user)
    assert BASE in admin.get("/quality/dashboard").text
    assert outsider.get(BASE + "/").status_code == 403
    assert reader.get(BASE + "/new").status_code == 403
    assert admin.post(BASE + "/new", data=META).status_code == 400
    assert admin.post(BASE + "/new", data=dict(META, reason="bad", access_csrf=CSRF)).status_code == 400
    assert admin.get(BASE + "/1").status_code == 200
    assert admin.post(BASE + "/new", data=dict(META, article_id="", article_no="FREE", access_csrf=CSRF)).status_code == 400
    assert admin.post(BASE + "/new", data=dict(META, article_id="9999999", access_csrf=CSRF)).status_code == 400
    assert admin.post(BASE + "/new", data=dict(META, tool_id="9999999", access_csrf=CSRF)).status_code == 400
    create_html = admin.get(BASE + "/new").text
    assert "ART-QS-1 · Deckel QS" in create_html and f'data-tools="{tool_id}"' in create_html

    def create(**changes):
        response = admin.post(BASE + "/new", data={**META, "access_csrf": CSRF, **changes})
        assert response.status_code == 303, response.text
        return response.location

    assert admin.post(BASE + "/new", data=dict(META, sample_count="31", access_csrf=CSRF)).status_code == 400
    url = create(article_no="IGNORIEREN", article_name="IGNORIEREN", tool_no="IGNORIEREN", sample_count="7")
    # Other orders use the same marker operations without sharing data.
    second_response = admin.post(BASE + "/new", data={**META, "title": "Reklamation 2",
                                                      "reason": "complaint", "tool_id": tool_id, "access_csrf": CSRF})
    assert second_response.status_code == 303
    other = second_response.location
    report_id = int(url.rsplit("/", 1)[1])

    saved = db.session.get(DimensionReport, report_id)
    assert (saved.article_no, saved.article_name, saved.tool_no) == ("ART-QS-1", "Deckel QS", "")
    assert db.session.get(DimensionReport, int(other.rsplit("/", 1)[1])).tool_no == "WK-ART-1"
    assert "Erstmessung &lt;Kunde&gt;" in reader.get(url).text
    assert "Prüfmaß manuell hinzufügen" not in reader.get(url).text
    assert "Nachträgliche Kundenanforderung" in admin.get(BASE + "/new").text
    assert "Reklamation 2" not in reader.get(BASE + "/?reason=sampling").text
    assert "Reklamation 2" in reader.get(BASE + "/?reason=complaint").text
    assert reader.get(url + "/pdf").status_code == 403

    def stored_revision(path=url):
        db.session.expire_all()
        return str(db.session.get(DimensionReport, int(path.rsplit("/", 1)[1])).revision)

    def form(path, data, report_url=url):
        return admin.post(path, data={"access_csrf": CSRF, "revision_token": stored_revision(report_url), **data})

    def marker(action, data, expected=200, token=None, report_url=url):
        response = admin.post(f"{report_url}/markers/{action}", json=data,
                              headers={"X-Access-CSRF": CSRF, "X-QM-Revision": token or stored_revision(report_url)})
        assert response.status_code == expected, response.text[:1200]
        if expected == 200:
            assert response.headers["X-QM-Revision"] == stored_revision(report_url)
        return response

    assert reader.get(url + "/drawing").status_code == 404
    assert form(url + "/drawing", {"drawing": (BytesIO(b"invalid"), "not.png")}).status_code == 303
    assert reader.get(url + "/drawing").status_code == 404
    assert form(url + "/drawing", {"drawing": (png(), "test.png")}).status_code == 303
    image_response = reader.get(url + "/drawing")
    assert image_response.status_code == 200 and image_response.headers["Cache-Control"] == "private, no-store"
    assert Image.open(BytesIO(image_response.data)).size == (1200, 850)
    saved = db.session.get(DimensionReport, report_id)
    assert (saved.drawing_width, saved.drawing_height) == (1200, 850)
    assert outsider.get(url + "/drawing").status_code == 403
    with patch.dict(os.environ, {"PATH": ""}):
        wrapped = BytesIO(b"\xef\xbb\xbf\n" + pdf_drawing().getvalue())
        assert form(other + "/drawing", {"drawing": (wrapped, "Zeichnung.PDF")}, report_url=other).status_code == 303
        assert reader.get(other + "/drawing").status_code == 200
        assert form(other + "/drawing", {"drawing": (pdf_drawing("passwort"), "protected.pdf")}, report_url=other).status_code == 303
        assert "passwortgeschützt" in admin.get(other).text
        assert form(other + "/drawing", {"drawing": (BytesIO(b"not a pdf"), "broken.pdf")}, report_url=other).status_code == 303
        assert "Die PDF-Datei konnte nicht gelesen werden" in admin.get(other).text
        assert reader.get(other + "/drawing").status_code == 200
    assert form(BASE + "/1/metadata", {**META, "article_id": ""}, report_url=BASE + "/1").status_code == 400
    assert form(BASE + "/1/metadata", META, report_url=BASE + "/1").status_code == 303
    assert form(url + "/metadata", {**META, "reference": "M-0815-2"}).status_code == 303

    start = stored_revision()
    marker("add_point", {"section_id": report_id, "pos_x": 1201, "pos_y": 100}, expected=400)
    marker("add_point", {"section_id": report_id, "pos_x": 100, "pos_y": 851}, expected=400)
    marker("add_point", {"section_id": report_id, "pos_x": "nan", "pos_y": 100}, expected=400)
    assert stored_revision() == start
    first = marker("add_point", {"section_id": report_id, "pos_x": 80, "pos_y": 100}).get_json()
    assert (first["name"], first["unit"], first["tolerance_minus"], first["tolerance_plus"]) == ("", "mm", "0,2", "0,2")
    assert first["measurement_editor"].count('name="sample_reading"') == 7
    assert "Istwert Teil 7" in first["measurement_editor"]
    assert "Prüfmaß 1 bearbeiten" in first["measurement_editor"]
    assert f'name="revision_token" value="{stored_revision()}"' in first["measurement_editor"]
    marker("add_point", {"section_id": report_id, "pos_x": 89, "pos_y": 100}, expected=409, token=start)
    assert form(url + "/drawing", {"drawing": (png(), "replace.png")}).status_code == 409
    second = marker("create_characteristic_with_marker", {
        **POINT, "section_id": report_id, "pos_x": 120, "pos_y": 100,
    }).get_json()
    marker("update_characteristic_position", {"id": second["id"], "x": 400, "y": 120})
    marker("rotate_characteristic_marker", {"id": second["id"], "rotation": 15})
    assert reader.post(f"{url}/markers/delete_characteristic_marker", json={"id": second["id"]},
                       headers={"X-Access-CSRF": CSRF, "X-QM-Revision": stored_revision()}).status_code == 403
    marker("delete_characteristic_marker", {"id": second["id"]}, report_url=other, expected=404)
    measure_url = f"{url}/measurement/{second['id']}"
    response = form(measure_url, {**POINT, "sample_reading": ["9,9", "", "abc", "", "", "", "10,2"]})
    assert response.status_code == 400 and "Istwert Teil 3" in response.text and 'value="abc"' in response.text
    assert form(measure_url, {**POINT, "sample_reading": ["10"]}).status_code == 400
    incomplete = ["9,9", "", "10", "", "", "", "10,17"]
    assert form(measure_url, {**POINT, "sample_reading": incomplete}).status_code == 303
    reader_html = reader.get(url).text
    assert '>Unvollständig</td>' in reader_html and "Teil 7: 10,17" in reader_html and "Teil 2: " not in reader_html
    assert form(url + "/metadata", dict(META, sample_count="6")).status_code == 400
    assert db.session.get(DimensionReport, report_id).sample_count == 7
    complete = ["9,9", "10", "10,01", "10,03", "10,1", "10,19", "10,2"]
    assert form(measure_url, {**POINT, "sample_reading": complete, "note": "Grenzwerte"}).status_code == 303
    assert ">i. O.</td>" in reader.get(url).text
    assert form(url + "/measurement", {**POINT, "name": "Länge", "sample_reading": ["10,21", "", "", "", "", "", ""]}).status_code == 303
    assert "n. i. O." in reader.get(url).text
    pdf_response = admin.get(url + "/pdf")
    assert f"Massbericht-ART-QS-1-Deckel-QS-{report_id}.pdf" in pdf_response.headers["Content-Disposition"]
    landscape_pdf = PdfReader(BytesIO(pdf_response.data))
    pages = landscape_pdf.pages
    assert len(pages) == 2 and "Messprotokoll" in pages[0].extract_text() and not pages[0].images
    assert "Teil 7" in pages[0].extract_text() and "10,2" in pages[0].extract_text()
    assert "Zeichnung mit Messstempeln" in pages[1].extract_text() and len(pages[1].images) == 1
    assert "Messprotokoll" not in pages[1].extract_text()
    assert pages[0].mediabox.width < pages[0].mediabox.height
    assert pages[1].mediabox.width > pages[1].mediabox.height
    assert page_images(pages[1], landscape_pdf)[0][0] > pages[1].mediabox.width * 0.85

    # The drawing-only export shares PDF permissions, even for direct requests.
    drawing_only_url = url + "/pdf?part=drawing"
    assert reader.get(drawing_only_url).status_code == 403
    assert "Nur Zeichnung als PDF" not in reader.get(url).text
    single = admin.get(drawing_only_url)
    assert f"Zeichnung-ART-QS-1-Deckel-QS-{report_id}.pdf" in single.headers["Content-Disposition"]
    single_pdf = PdfReader(BytesIO(single.data))
    assert len(single_pdf.pages) == 1
    page = single_pdf.pages[0]
    assert not page.extract_text().strip() and page.mediabox.width > page.mediabox.height
    assert len(page.images) == 1 and page_images(page, single_pdf)[0][0] > page.mediabox.width * 0.85
    assert any(r > 140 and g < 95 and b < 95 for r, g, b in page.images[0].image.getdata())
    portrait_sheet = PdfReader(BytesIO(admin.get(other + "/pdf?part=drawing").data))
    assert len(portrait_sheet.pages) == 1
    assert portrait_sheet.pages[0].mediabox.height > portrait_sheet.pages[0].mediabox.width

    portrait_pdf = admin.get(other + "/pdf")
    portrait = PdfReader(BytesIO(portrait_pdf.data))
    assert len(portrait.pages) == 2 and portrait.pages[-1].mediabox.height > portrait.pages[-1].mediabox.width
    assert page_images(portrait.pages[-1], portrait)[0][3] > portrait.pages[-1].mediabox.height * 0.85
    assert form(other + "/drawing", {"drawing_action": "replace", "drawing": (pdf_drawing(rotated=True), "rotated.pdf")}, report_url=other).status_code == 303
    rotated = PdfReader(BytesIO(admin.get(other + "/pdf").data))
    assert rotated.pages[-1].mediabox.width > rotated.pages[-1].mediabox.height

    # Legacy report keeps its original canvas and marker coordinates after export.
    legacy = db.session.get(DimensionReport, 1)
    legacy_canvas = Image.new("RGB", (1600, 1200), "white")
    ImageDraw.Draw(legacy_canvas).rectangle((490, 60, 1110, 1140), outline="black", width=5)
    buffer = BytesIO()
    legacy_canvas.save(buffer, "JPEG")
    legacy.drawing, legacy.drawing_name = buffer.getvalue(), "old.jpg"
    legacy.points[0].pos_x, legacy.points[0].pos_y = 500, 1120
    db.session.commit()
    unchanged = legacy.drawing
    _, marks, cropped_width, cropped_height = export_drawing(legacy)
    assert cropped_width < cropped_height and marks[0]["x"] < 100 and marks[0]["y"] > 1000
    old_pdf = PdfReader(BytesIO(admin.get(BASE + "/1/pdf").data))
    assert old_pdf.pages[-1].mediabox.height > old_pdf.pages[-1].mediabox.width
    assert legacy.drawing == unchanged and (legacy.points[0].pos_x, legacy.points[0].pos_y) == (500, 1120)

    plain_report = create(article_id=str(other_article.id), sample_count="8")
    assert form(plain_report + "/measurement", {**POINT, "sample_reading": ["10"] * 8}, report_url=plain_report).status_code == 303
    plain_pdf = admin.get(plain_report + "/pdf")
    assert "Geh%C3%A4use" in plain_pdf.headers["Content-Disposition"]
    plain_pages = PdfReader(BytesIO(plain_pdf.data)).pages
    assert "Teil 8" in "".join(page.extract_text() for page in plain_pages)
    assert not any(page.images for page in plain_pages)

    fixture_dir = os.environ.get("FACTORYOS_DIMENSION_FIXTURE")
    if fixture_dir:
        folder = Path(fixture_dir)
        folder.joinpath("measurement-seven-parts.pdf").write_bytes(pdf_response.data)
        folder.joinpath("portrait-report.pdf").write_bytes(portrait_pdf.data)
        folder.joinpath("new-report.html").write_text(create_html, encoding="utf-8")
        folder.joinpath("report.html").write_text(admin.get(url).text, encoding="utf-8")
        folder.joinpath("drawing.jpg").write_bytes(image_response.data)
        new_id = first["id"] + 100
        editor = first["measurement_editor"].replace(f"measurement-{first['id']}", f"measurement-{new_id}")
        folder.joinpath("marker.json").write_text(
            json.dumps(first | {"id": new_id, "number": 4, "measurement_editor": editor}), encoding="utf-8"
        )
    marker("delete_characteristic_marker", {"id": first["id"]})
    db.session.expire_all()
    point = db.session.get(DimensionResult, second["id"])
    assert point.sort_order == 1 and point.rotation == 15 and (point.pos_x, point.pos_y) == (400, 120)

    # Replacing or removing just the drawing keeps all measurements.
    drawing_url = url + "/drawing"
    remove_url = drawing_url + "/remove"
    html = admin.get(url).text
    assert "Zeichnung ersetzen" in html and "Zeichnung entfernen" in html and "test.png" in html
    assert "Zeichnung ersetzen" not in reader.get(url).text and "Zeichnung entfernen" not in reader.get(url).text
    assert reader.post(remove_url, data=dict(access_csrf=CSRF, confirm_remove="yes",
                                             revision_token=stored_revision())).status_code == 403
    assert reader.post(drawing_url, data=dict(access_csrf=CSRF, drawing_action="replace",
                                              drawing=(png(), "test.png"), revision_token=stored_revision())).status_code == 403
    assert admin.post(remove_url, data=dict(confirm_remove="yes", revision_token=stored_revision())).status_code == 400
    assert form(remove_url, {}).status_code == 400
    assert form(remove_url, dict(confirm_remove="yes", revision_token=start)).status_code == 409
    revision = stored_revision()
    assert form(drawing_url, dict(drawing_action="replace", drawing=(BytesIO(b"invalid"), "broken.pdf"))).status_code == 303
    assert "nicht gelesen" in admin.get(url).text
    assert form(drawing_url, dict(drawing_action="replace", keep_markers="yes", drawing=(pdf_drawing(), "new.pdf"))).status_code == 303
    assert "Seitenformat hat sich geändert" in admin.get(url).text
    assert stored_revision() == revision and reader.get(drawing_url).data == image_response.data
    assert (point.pos_x, point.pos_y, point.rotation) == (400, 120, 15)
    assert form(drawing_url, dict(drawing_action="replace", keep_markers="yes", drawing=(png(), "revB.png"))).status_code == 303
    assert stored_revision() != revision and saved.drawing_name == "revB.png"
    assert (point.pos_x, point.pos_y, point.rotation) == (400, 120, 15)
    # Preview is read-only. Same aspect ratio at different resolution scales stamps.
    preview_url = drawing_url + "/preview"
    original_revision = stored_revision()
    assert reader.post(preview_url, data=dict(access_csrf=CSRF, revision_token=original_revision)).status_code == 403
    assert admin.post(preview_url, data=dict(revision_token=original_revision)).status_code == 400
    assert form(preview_url, dict(drawing=(png(), "stale.png"), revision_token=start)).status_code == 409
    assert form(preview_url, dict(drawing=(pdf_drawing(), "wrong.pdf"))).status_code == 400
    preview = form(preview_url, dict(drawing=(png((600, 425)), "klein.png")))
    assert preview.status_code == 200 and preview.mimetype == "image/png"
    assert preview.headers["Cache-Control"] == "private, no-store"
    with Image.open(BytesIO(preview.data)) as rendered:
        assert any(r > 140 and g < 80 and b < 80 for r, g, b in rendered.crop((170, 35, 230, 85)).getdata())
    assert stored_revision() == original_revision and saved.drawing_name == "revB.png"
    assert (point.pos_x, point.pos_y, point.rotation) == (400, 120, 15)
    assert form(drawing_url, dict(drawing_action="replace", keep_markers="yes",
                                  drawing=(png((600, 425)), "klein.png"))).status_code == 303
    assert (point.pos_x, point.pos_y, point.rotation) == (200, 60, 15)
    assert point.readings == complete and saved.points[1].pos_x is None
    assert "Stempelpositionen übernehmen" in admin.get(url).text
    assert "Stempelpositionen übernehmen" not in reader.get(url).text

    # Legacy portrait page centered on 1600 x 1200, with no width/height metadata.
    old_url = BASE + "/1"
    assert 'name="keep_markers"' in admin.get(old_url).text
    assert form(old_url + "/drawing/preview", dict(drawing=(png((880, 1600)), "revision.png")),
                report_url=old_url).status_code == 200
    assert legacy.drawing == unchanged
    assert form(old_url + "/drawing", dict(drawing_action="replace", keep_markers="yes",
                                          drawing=(png((880, 1600)), "revision.png")), report_url=old_url).status_code == 303
    assert legacy.drawing_width == 880 and legacy.drawing_height == 1600
    assert legacy.points[0].pos_x == 40 and round(legacy.points[0].pos_y, 3) == 1493.333
    assert len(legacy.points[0].readings) == 6

    assert form(drawing_url, dict(drawing_action="replace", drawing=(pdf_drawing(), "hoch.pdf"))).status_code == 303
    assert saved.drawing_height > saved.drawing_width and saved.drawing_name == "hoch.pdf"
    assert (point.pos_x, point.pos_y, point.rotation) == (None, None, 0)
    assert point.readings == complete and point.note == "Grenzwerte" and point.sort_order == 1
    assert len(saved.points) == 2 and 'id="report-placement"' in admin.get(url).text
    position = dict(id=point.id, x=110, y=230)
    marker("place_existing_marker", position, expected=404, report_url=other)
    marker("place_existing_marker", dict(position, x=saved.drawing_width + 1), expected=400)
    assert marker("place_existing_marker", position).get_json()["number"] == 1
    marker("place_existing_marker", position, expected=409)
    assert len(saved.points) == 2 and (point.pos_x, point.pos_y) == (110, 230)
    assert export_drawing(saved)[1] == [dict(x=110, y=230, number=1, rotation=0)]
    assert form(remove_url, dict(confirm_remove="yes")).status_code == 303
    assert reader.get(drawing_url).status_code == 404 and "Zeichnung hochladen" in admin.get(url).text
    assert (saved.drawing, saved.drawing_name, saved.drawing_width, saved.drawing_height) == (None,) * 4
    assert (point.pos_x, point.pos_y) == (None, None)
    assert len(saved.points) == 2 and point.readings == complete and point.note == "Grenzwerte"
    marker("place_existing_marker", position, expected=404)
    without = PdfReader(BytesIO(admin.get(url + "/pdf").data))
    assert len(without.pages) == 1 and "10,2" in without.pages[0].extract_text()
    assert form(drawing_url, {"drawing": (png(), "neu.png")}).status_code == 303
    marker("place_existing_marker", position)
    assert point.readings == complete and point.sort_order == 1 and len(saved.points) == 2
    assert len(PdfReader(BytesIO(admin.get(url + "/pdf").data)).pages) == 2

    # Explicit bulk removal needs confirmation and applies only to the selected report.
    remove_all = dict(confirm_remove="yes", remove_scope="all")
    confirmed = dict(remove_all, confirm_delete_all="yes")
    assert reader.post(remove_url, data=dict(confirmed, access_csrf=CSRF, revision_token=stored_revision())).status_code == 403
    assert form(remove_url, dict(remove_all, remove_scope="invalid")).status_code == 400
    before_delete = stored_revision()
    confirmation = form(remove_url, remove_all)
    assert confirmation.status_code == 200 and "Prüfmerkmale insgesamt · 2" in confirmation.text
    assert "Erfasste Istwerte · 8" in confirmation.text and "Abbrechen" in confirmation.text
    assert stored_revision() == before_delete and len(saved.points) == 2 and saved.drawing_name == "neu.png"
    marker("rotate_characteristic_marker", dict(id=point.id, rotation=30))
    assert form(remove_url, dict(confirmed, revision_token=before_delete)).status_code == 409
    assert len(saved.points) == 2 and saved.drawing_name == "neu.png"
    other_points = [(p.id, p.readings) for p in legacy.points]
    assert form(remove_url, confirmed).status_code == 303
    db.session.expire_all()
    assert saved.drawing is None and saved.drawing_name is None and saved.points == []
    assert saved.article_no == "ART-QS-1" and saved.sample_count == 7
    assert DimensionResult.query.filter_by(report_id=report_id).count() == 0
    assert [(p.id, p.readings) for p in legacy.points] == other_points
    assert "Zeichnung hochladen" in admin.get(url).text
    assert form(drawing_url, dict(drawing=(png(), "restart.png"))).status_code == 303
    assert marker("add_point", dict(section_id=report_id, pos_x=300, pos_y=150)).get_json()["number"] == 1

    # No label required, including after clearing a label on a previously saved dimension.
    precise = dict(target_value="10", tolerance_minus="0,01", tolerance_plus="0", unit="µin")
    position = dict(section_id=report_id, pos_x=30, pos_y=50)
    unnamed = marker("create_characteristic_with_marker", dict(precise, **position)).get_json()
    assert unnamed["name"] == "" and unnamed["unit"] == "µin"
    path = url + "/measurement/" + str(unnamed["id"])
    payload = dict(precise, sample_reading=["9,99"] * 7, note="Passung")
    assert form(path, dict(payload, name="Tiefe")).status_code == 303
    assert form(path, dict(payload, name="   ")).status_code == 303
    assert form(path, dict(payload, tolerance_plus="")).status_code == 400
    assert form(path, dict(payload, name="x"*201)).status_code == 400
    db.session.expire_all()
    point = db.session.get(DimensionResult, unnamed["id"])
    assert (point.name, point.unit, point.tolerance_minus, point.tolerance_plus) == ("", "µin", "0,01", "0")
    assert ">i. O.</td>" in admin.get(url).text
    assert "Prüfmaß 2: Passung" in PdfReader(BytesIO(admin.get(url + "/pdf").data)).pages[0].extract_text()
    marker("delete_characteristic_marker", dict(id=point.id))

    # Browser-compressed files keep their source label. AJAX errors never replace a drawing.
    disposable = create(title="Entfernen")
    disposable_id = int(disposable.rsplit("/", 1)[1])
    assert admin.get(disposable + "/pdf?part=drawing").status_code == 404
    assert "Nur Zeichnung als PDF" not in admin.get(disposable).text
    for image, expected in [(BytesIO(b"wrong"), 400), (png(), 200)]:
        response = admin.post(disposable + "/drawing", headers={"Accept": "application/json"},
                              data=dict(revision_token=stored_revision(disposable), access_csrf=CSRF,
                                        drawing=(image, "seite.png"), original_name="0123.pdf", drawing_action="upload"))
        assert response.status_code == expected and response.is_json
    assert response.get_json()["saved"]
    assert db.session.get(DimensionReport, disposable_id).drawing_name == "0123.pdf"
    assert form(disposable + "/measurement", dict(POINT, sample_reading=["10"]), report_url=disposable).status_code == 303
    marker("add_point", dict(section_id=disposable_id, pos_x=30, pos_y=80), report_url=disposable)

    def test_role(name, rights):
        role = Role(name=name, active=True)
        db.session.add(role)
        for right in rights:
            role.permissions.append(Permission.query.filter_by(name=right).first() or Permission(name=right))
        member = User(username=name, role=role, active=True, password_hash="unused")
        db.session.add(member)
        db.session.commit()
        return client_for(member)

    inspector = test_role("qs-edit", ["quality.inspect", "quality.view"])
    manager = test_role("qs-delete", ["quality.view", "quality.delete"])
    delete_url = disposable + "/delete"
    data = dict(confirm_delete_report="yes", access_csrf=CSRF, revision_token=stored_revision(disposable),
                created_at=db.session.get(DimensionReport, disposable_id).created_at.isoformat())
    for blocked in [outsider, reader, inspector]:
        assert blocked.get(delete_url).status_code == 403
        assert blocked.post(delete_url, data=data).status_code == 403
    assert "Maßbericht löschen" not in inspector.get(disposable).text
    assert "Maßbericht löschen" in manager.get(disposable).text
    assert "Erfasste Istwerte · 1" in manager.get(delete_url).text
    assert manager.post(delete_url, data=dict(data, access_csrf="")).status_code == 400
    assert manager.post(delete_url, data=dict(data, confirm_delete_report="")).status_code == 400
    assert manager.post(delete_url, data=dict(data, revision_token="0")).status_code == 409
    assert DimensionResult.query.filter_by(report_id=disposable_id).count() == 2
    # Even delete permission cannot override another editor's active lease.
    assert manager.post(delete_url, data=data).status_code == 409
    import re
    ticket = re.search('name="ticket" value="([^"]+)"', admin.get(disposable).text).group(1)
    assert admin.post("/notifications/record-lock", data=dict(
        access_csrf=CSRF, op="end", ticket=ticket)).status_code == 303
    assert manager.post(delete_url, data=data).status_code == 303
    assert admin.get(disposable).status_code == 404
    assert db.session.get(DimensionReport, disposable_id) is None
    assert DimensionResult.query.filter_by(report_id=disposable_id).count() == 0
    assert admin.get(drawing_url).status_code == 200 and saved.points[0].sort_order == 1

    sample = SamplingOrder.query.first()
    assert sample is not None
    sample.snapshot = {**sample.snapshot, "tool": {"number": "HIST-558"}}
    db.session.commit()
    listing = admin.get("/orders/sampling/").text
    assert "<th>Werkzeugnummer</th>" in listing and "<td>HIST-558</td>" in listing

print("PASS: Maßberichte, Migration, Zeichnungen, Marker, Toleranz, PDF, Rollen und Werkzeugnummer")
