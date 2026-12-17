"""Messmittelstamm, Terminübersicht und Kalibrierjournal."""
import csv
from collections import Counter
from io import BytesIO, StringIO

from flask import (Blueprint, abort, flash, redirect, render_template, request, send_file, url_for)
from flask_login import login_required
from sqlalchemy.exc import IntegrityError

from factoryos.core.access_control import allowed, valid_csrf
from factoryos.core.services.change_log_service import log_change
from factoryos.extensions import db
from .models import Gauge, GaugeCalibration, GaugeGroup
from .groups import EXTRA_TYPES, SCOPES
from . import group_service
from . import calibration_service as service

bp = Blueprint("quality_gauges", __name__, url_prefix="/quality/gauges")
PDF_LIMIT = 8 * 1024 * 1024


@bp.before_request
def protect():
    if not allowed("quality.view"):
        abort(403)
    if request.method == "POST" and not valid_csrf():
        abort(400, "Formular abgelaufen. Bitte neu laden.")


@bp.context_processor
def common():
    return dict(states=service.STATES, due_labels=service.DUE, results=service.RESULTS,
                today=service.today(), usable=service.usable,
                can_edit=allowed("quality.inspect"), display_date=display_date,
                scopes=SCOPES, schedule=service.schedule, date_status=service.date_status,
                priority_due=service.priority_due)


def display_date(value):
    return value.strftime("%d.%m.%Y") if value else "–"


def revision():
    value = request.form.get("revision", type=int)
    if not value or not 1 <= value <= 2147483647:
        raise service.Conflict("Ungültiger Bearbeitungsstand. Bitte neu laden.")
    return value


def detail(gauge_id):
    return redirect(url_for(".gauge_detail", gauge_id=gauge_id), code=303)


@bp.errorhandler(service.Conflict)
def conflict(error):
    db.session.rollback()
    if request.endpoint == "quality_gauges.group_form":
        return render_template("quality/gauges/group_conflict.html", error=str(error)), 409
    return render_template("quality/gauges/conflict.html", error=str(error),
                           gauge_id=request.view_args.get("gauge_id")), 409


def register():
    gauges = Gauge.query.order_by(Gauge.next_calibration.asc().nullslast(), Gauge.gauge_no).all()
    day = service.today()
    due = {g.id: service.calibration_status(g, day) for g in gauges}
    counts = Counter(due[g.id] for g in gauges if g.status == "active")
    counts["all"] = len(gauges)
    counts["blocked"] = sum(g.status == "blocked" for g in gauges)
    filters = {k: request.args.get(k, "").strip() for k in ("q", "state", "due", "kind", "site", "scope", "group", "variant")}
    terms = filters["q"].casefold().split()

    def matches(g):
        scope = filters["scope"]
        status = due[g.id]
        if scope in SCOPES:
            if scope not in service.scopes(g):
                return False
            status = service.date_status(getattr(g, scope + "_due"), day)
        elif scope == "legacy" and service.scopes(g):
            return False
        if any(filters[k] and filters[k] != value for k, value in
               (("kind", g.gauge_type), ("site", g.location), ("state", g.status), ("due", status),
                ("group", g.group_code), ("variant", g.variant))):
            return False
        text = " ".join(getattr(g, k) or "" for k in service.FIELDS).casefold()
        text += " " + (g.group_code or "") + " " + (g.variant or "")
        return all(term in text for term in terms)

    return dict(gauges=[g for g in gauges if matches(g)], due=due, filters=filters, counts=counts,
                kinds=sorted({g.gauge_type for g in gauges if g.gauge_type}, key=str.casefold),
                sites=sorted({g.location for g in gauges if g.location}, key=str.casefold))


@bp.get("/")
@login_required
def gauge_home():
    return render_template("quality/gauges/gauge_home.html", groups=group_service.catalog(), **register())


@bp.get("/export.csv")
@login_required
def gauge_export():
    data = register()
    file = StringIO()
    writer = csv.writer(file, delimiter=";")
    writer.writerow(["Messmittelnummer", "Bezeichnung", "Art", "Standort", "Hersteller", "Seriennummer",
                     "Messbereich", "Auflösung", "Status", "Altintervall (Monate)", "Letzte Kalibrierung",
                     "Nächste Kalibrierung", "Terminstatus", "Prüfmittelgruppe", "Ausführung",
                     "Intern (Monate)", "Intern zuletzt", "Intern fällig", "Intern Status",
                     "Extern (Monate)", "Extern zuletzt", "Extern fällig", "Extern Status"])

    def cell(value):
        text = str(value or "")
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\r", "\t", "\n")) else text

    def check_cells(g, key):
        months = getattr(g, key + "_interval")
        if not months:
            return ("",) * 4
        due = getattr(g, key + "_due")
        status = "Nicht bestanden" if getattr(g, key + "_failed") else service.DUE[service.date_status(due)]
        return months, display_date(getattr(g, key + "_last")), display_date(due), status

    for g in data["gauges"]:
        writer.writerow([cell(v) for v in (g.gauge_no, g.name, g.gauge_type, g.location, g.manufacturer,
            g.serial_no, g.measuring_range, g.resolution, service.STATES.get(g.status, g.status),
            g.calibration_interval, display_date(g.last_calibration), display_date(g.next_calibration),
            service.DUE[data["due"][g.id]], "Individuell" if g.group_code=="custom" else g.group_code,
            g.variant, *check_cells(g, "internal"), *check_cells(g, "external"))])
    return send_file(BytesIO(file.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True,
                     download_name=f"Messmittel-{service.today()}.csv")


@bp.route("/new", methods=["GET", "POST"])
@login_required
def gauge_new():
    return master_form(None)


@bp.route("/<int:gauge_id>/edit", methods=["GET", "POST"])
@login_required
def gauge_edit(gauge_id):
    return master_form(Gauge.query.get_or_404(gauge_id))


def master_form(gauge):
    error = None
    if request.method == "POST":
        try:
            if not request.form.get("group_code"):
                raise ValueError("Bitte die Prüfmittelgruppe auswählen. Bei einem alten Formular die Seite neu laden.")
            if gauge:
                gauge = service.claim(gauge.id, revision())
                changed = service.edit_gauge(gauge, request.form)
                flash("Stammdaten aktualisiert." if changed else "Keine Änderungen.", "success")
            else:
                gauge = service.create_gauge(request.form)
                flash("Messmittel angelegt.", "success")
            return detail(gauge.id)
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            error = str(exc) if isinstance(exc, ValueError) else "Die Messmittelnummer ist bereits vergeben."
    from ..inspection_plan.models import QualityInspectionGaugeCheck as Check
    from ..inspection_plan.models import QualityInspectionCharacteristic as Measure
    linked = gauge is not None and any(model.query.filter_by(gauge_id=gauge.id).first()
                                       for model in (Check, Measure))
    groups = {k: v for k,v in group_service.catalog().items()
              if v.active or (gauge and gauge.group_code == k)}
    types = dict.fromkeys([v.name for v in groups.values()] + list(EXTRA_TYPES))
    return render_template("quality/gauges/master.html", gauge=gauge, error=error, linked=linked,
        groups=groups, gauge_types=types,
        fields=service.FIELDS, sites=db.session.scalars(db.select(Gauge.location).distinct().order_by(Gauge.location)).all(),
        values=request.form if error else (service.snapshot(gauge, service.TRACKED) if gauge else {})), 422 if error else 200


@bp.get("/<int:gauge_id>")
@login_required
def gauge_detail(gauge_id):
    from ..inspection_plan.models import QualityInspectionGaugeCheck as Check
    from ..inspection_plan.definitions import STATUS_LABELS
    gauge = Gauge.query.get_or_404(gauge_id)
    entries = GaugeCalibration.query.filter_by(gauge_id=gauge.id).order_by(
        GaugeCalibration.calibration_date.desc(), GaugeCalibration.id.desc()).all()
    from ..inspection_plan.models import QualityInspectionCharacteristic as Measure
    checks = Check.query.filter_by(gauge_id=gauge.id).order_by(Check.id.desc()).all()
    checks.extend(Measure.query.filter_by(gauge_id=gauge.id).order_by(Measure.id.desc()).all())
    return render_template("quality/gauges/detail.html", gauge=gauge, entries=entries, checks=checks,
        due=service.calibration_status(gauge), plan_states=STATUS_LABELS)


@bp.route("/<int:gauge_id>/calibration/new", methods=["GET", "POST"])
@login_required
def gauge_calibration_new(gauge_id):
    gauge = Gauge.query.get_or_404(gauge_id)
    if not service.scopes(gauge):
        flash("Bitte zuerst die Prüfart und das Intervall im Messmittel festlegen.", "warning")
        return redirect(url_for(".gauge_edit", gauge_id=gauge.id), code=303)
    error = None
    if request.method == "POST":
        try:
            entry = service.create_gauge_calibration(gauge.id, request.form, revision=revision())
            if entry.result == "failed":
                flash("Kalibrierung erfasst. Messmittel gesperrt. Bitte betroffene Prüfpläne prüfen.", "danger")
            else:
                flash(f"{SCOPES[entry.inspection_scope]} bestanden. Nächster Termin am {display_date(entry.next_calibration)}.", "success")
            return detail(gauge_id)
        except ValueError as exc:
            db.session.rollback()
            error = str(exc)
    return render_template("quality/gauges/calibration.html", gauge=gauge, error=error, values=request.form), 422 if error else 200


@bp.post("/<int:gauge_id>/status")
@login_required
def gauge_update_status(gauge_id):
    try:
        reason = service.clean(request.form, "reason", "Begründung", 500, True)
        service.update_gauge_status(gauge_id, request.form.get("status"), reason=reason, revision=revision())
        flash("Status geändert.", "success")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
    return detail(gauge_id)


@bp.post("/<int:gauge_id>/certificate/<int:entry_id>")
@login_required
def gauge_upload(gauge_id, entry_id):
    upload = request.files.get("document")
    data = upload.read(PDF_LIMIT + 1) if upload else b""
    if len(data) > PDF_LIMIT or not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        if request.accept_mimetypes.best == "application/json":
            return {"saved": False}, 422
        flash("Bitte eine PDF-Datei bis 8 MB auswählen.", "danger")
        return detail(gauge_id)
    gauge = service.claim(gauge_id, revision())
    entry = GaugeCalibration.query.filter_by(id=entry_id, gauge_id=gauge_id).first_or_404()
    if entry.certificate_size:
        raise service.Conflict("Zu dieser Kalibrierung liegt bereits ein Zertifikat vor.")
    entry.certificate_pdf = data
    entry.certificate_size = len(data)
    log_change("gauge", gauge_id, "document_add", {"calibration_id": entry.id,
               "calibration_date": entry.calibration_date.isoformat() if entry.calibration_date else None,
               "certificate_no": entry.certificate_no, "description": "Kalibrierzertifikat hinterlegt"},
               "quality", gauge.gauge_no)
    db.session.commit()
    flash("Kalibrierzertifikat hinterlegt.", "success")
    if request.accept_mimetypes.best == "application/json":
        return {"saved": True}
    return detail(gauge_id)


@bp.get("/<int:gauge_id>/certificate/<int:entry_id>.pdf")
@login_required
def gauge_certificate(gauge_id, entry_id):
    entry = GaugeCalibration.query.filter_by(id=entry_id, gauge_id=gauge_id).first_or_404()
    if not entry.certificate_pdf:
        abort(404)
    response = send_file(BytesIO(entry.certificate_pdf), mimetype="application/pdf", as_attachment=True,
                         download_name=f"Kalibrierschein-{gauge_id}-{entry_id}.pdf")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.get("/<int:gauge_id>/label.pdf")
@login_required
def gauge_label(gauge_id):
    """Durable 60 x 35 mm label. Scan for live status, no credentials in the QR code."""
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib.units import mm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen.canvas import Canvas
    from werkzeug.utils import secure_filename

    gauge = Gauge.query.get_or_404(gauge_id)
    address = url_for(".gauge_detail", gauge_id=gauge.id, _external=True)
    number = gauge.gauge_no or f"ID {gauge.id}"
    stream = BytesIO()
    page = Canvas(stream, pagesize=(60 * mm, 35 * mm))
    page.setTitle("Messmittel " + number)
    size = 27 * mm
    code = Drawing(size, size)
    code.add(QrCodeWidget(address, barWidth=size, barHeight=size))
    renderPDF.draw(code, page, 1 * mm, 4 * mm)
    page.setFont("Helvetica-Bold", 7)
    page.drawString(29 * mm, 29 * mm, "FactoryOS  /  QS")
    y = 24 * mm
    number_size = 9 if len(number) <= 24 else 6
    for value, font, height, limit in [(number, "Helvetica-Bold", number_size, 4 if number_size == 6 else 3),
                                       (gauge.name or "", "Helvetica", 7, 2)]:
        page.setFont(font, height)
        # Break long serial-style identifiers even without whitespace.
        remaining = " ".join(value.split())
        for i in range(limit):
            if not remaining:
                break
            line = remaining[:38]
            while stringWidth(line, font, height) > 29 * mm:
                line = line[:-1]
            remaining = remaining[len(line):]
            if remaining and i == limit - 1:
                line = line[:-2] + "…"
            page.drawString(29 * mm, y, line)
            y -= height + 1
        y -= 3
    page.setFont("Helvetica", 6)
    page.drawString(29 * mm, 3 * mm, "Scannen für Status")
    page.showPage()
    page.save()
    stream.seek(0)
    return send_file(stream, mimetype="application/pdf", as_attachment=True,
                     download_name=secure_filename(f"Messmittel-{number}.pdf"))


@bp.get("/groups")
@login_required
def group_list():
    groups = group_service.catalog()
    counts = dict(db.session.execute(db.select(Gauge.group_code, db.func.count(Gauge.id))
                  .group_by(Gauge.group_code)).all())
    return render_template("quality/gauges/group_list.html", groups=groups, counts=counts)


@bp.route("/groups/new", methods=["GET", "POST"])
@bp.route("/groups/<int:group_id>/edit", methods=["GET", "POST"])
@login_required
def group_form(group_id=None):
    group = GaugeGroup.query.get_or_404(group_id) if group_id is not None else None
    error = None
    if request.method == "POST":
        try:
            changed = group_service.save_group(group, request.form, revision() if group else None)
            flash("Prüfmittelgruppe gespeichert." if changed else "Keine Änderungen.", "success")
            return redirect(url_for(".group_list"), code=303)
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            error = str(exc) if isinstance(exc, ValueError) else "Die Gruppennummer ist bereits vergeben."
    count = Gauge.query.filter_by(group_code=group.group_code).count() if group else 0
    values = service.snapshot(group, group_service.FIELDS) if group else {}
    values["active"] = "1" if not group or group.active else "0"
    return render_template("quality/gauges/group_form.html", group=group, count=count,
                           values=request.form if error else values, error=error), 422 if error else 200
