from datetime import date, datetime
from io import BytesIO
from math import isfinite
from zoneinfo import ZoneInfo

from flask import abort, Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from factoryos.core.access_control import valid_csrf
from factoryos.core.auth import has_permission, permission_required
from factoryos.extensions import db
from factoryos.core.measurement_defaults import QUICK_MEASUREMENT
from factoryos.modules.masterdata.articles.models import Article
from factoryos.modules.masterdata.tools.models import Tool

from . import activity
from .models import DimensionReport, DimensionResult
from .service import (
    LEGACY_DRAWING_SIZE, REASONS, measurement_data,
    prepare_drawing, read_readings, read_sample_count, result_status, transferred_markers,
)

bp = Blueprint("dimension_reports", __name__, url_prefix="/quality/dimension-reports")
METADATA = (
    ("title", "Bezeichnung", 200), ("reference", "Referenz", 160),
)


@bp.before_request
def check_csrf():
    if request.method == "POST" and current_user.is_authenticated and not valid_csrf():
        abort(400, "Formular abgelaufen. Bitte neu laden.")


def detail_url(report_id, anchor=None):
    return url_for("dimension_reports.detail", report_id=report_id, _anchor=anchor)


def metadata(data, sample_count=1):
    values = {}
    for key, label, maximum in METADATA:
        value = data.get(key, "").strip()
        if (key == "title" and not value) or len(value) > maximum:
            raise ValueError(f"{label}: Bitte eine gültige Angabe mit höchstens {maximum} Zeichen eingeben.")
        values[key] = value
    reason = data.get("reason")
    if reason not in REASONS:
        raise ValueError("Bitte einen Anlass auswählen.")
    try:
        measured_on = date.fromisoformat(data.get("measured_on", ""))
    except ValueError as error:
        raise ValueError("Bitte ein gültiges Messdatum eingeben.") from error
    article = selected_record(Article, data.get("article_id", ""), "Artikel")
    tool_id = data.get("tool_id", "").strip()
    tool = selected_record(Tool, tool_id, "Werkzeug") if tool_id else None
    return dict(values, reason=reason, measured_on=measured_on, article_no=article.article_no,
                article_name=article.article_name, tool_no=tool.tool_no if tool else "",
                sample_count=read_sample_count(data.get("sample_count", str(sample_count))))


def selected_record(model, raw_id, label):
    if raw_id.isascii() and raw_id.isdecimal() and len(raw_id) <= 18:
        record = db.session.get(model, int(raw_id))
        if record is not None:
            return record
    raise ValueError(f"{label}: Bitte einen vorhandenen Eintrag aus den Stammdaten auswählen.")


def catalogue():
    articles = db.session.scalars(
        select(Article).options(selectinload(Article.tools)).order_by(Article.article_no, Article.id)
    ).all()
    tools = db.session.scalars(select(Tool).order_by(Tool.tool_no, Tool.id)).all()
    return dict(articles=articles, tools=tools)


def submitted_revision(data):
    token = request.headers.get("X-QM-Revision") or data.get("revision_token")
    if not isinstance(token, str) or not token.isascii() or not token.isdecimal() or len(token) > 18:
        abort(409, "Der Maßbericht wurde zwischenzeitlich geändert. Bitte neu laden.")
    return int(token)


def claim_report(report_id, data):
    token = submitted_revision(data)
    updated = db.session.execute(
        update(DimensionReport).where(DimensionReport.id == report_id, DimensionReport.revision == token)
        .values(revision=DimensionReport.revision + 1)
    )
    report = db.get_or_404(DimensionReport, report_id)
    if updated.rowcount != 1:
        abort(409, "Der Maßbericht wurde zwischenzeitlich geändert. Bitte neu laden.")
    return report


def fields_view(report, **extra):
    choices = catalogue() if has_permission(current_user, "quality.inspect") else {}
    if choices and "metadata_values" not in extra:
        article_id = next((str(article.id) for article in choices["articles"] if article.article_no == report.article_no), "")
        tool_id = next((str(tool.id) for tool in choices["tools"] if tool.tool_no == report.tool_no), "")
        extra["metadata_values"] = dict(title=report.title, reference=report.reference, article_id=article_id,
                                        tool_id=tool_id, reason=report.reason, measured_on=report.measured_on.isoformat(),
                                        sample_count=report.sample_count)
    return render_template("quality/dimension_reports/detail.html", report=report, reasons=REASONS,
                           result_status=result_status, metadata_fields=METADATA,
                           revision_token=report.revision, **choices, **extra)


def get_point(report_id, point_id):
    return db.first_or_404(select(DimensionResult).where(
        DimensionResult.report_id == report_id, DimensionResult.id == point_id
    ))


def next_point(report, values):
    return DimensionResult(report_id=report.id, sort_order=len(report.points) + 1, **values)


@bp.get("/")
@login_required
def overview():
    reason = request.args.get("reason", "")
    query = select(DimensionReport).order_by(DimensionReport.measured_on.desc(), DimensionReport.id.desc())
    if reason in REASONS:
        query = query.where(DimensionReport.reason == reason)
    reports = db.session.scalars(query).all()
    return render_template("quality/dimension_reports/list.html", reports=reports, reasons=REASONS, selected=reason)


@bp.route("/new", methods=["GET", "POST"])
@login_required
def create():
    values = {"measured_on": datetime.now(ZoneInfo("Europe/Berlin")).date().isoformat()}
    error = None
    if request.method == "POST":
        values = request.form
        try:
            report = DimensionReport(**metadata(values), created_by_id=current_user.id)
        except ValueError as exc:
            error = str(exc)
        else:
            db.session.add(report)
            db.session.flush()
            activity.created(report)
            db.session.commit()
            return redirect(detail_url(report.id), code=303)
    return render_template("quality/dimension_reports/new.html", values=values, reasons=REASONS,
                           metadata_fields=METADATA, error=error, **catalogue()), 400 if error else 200


@bp.get("/<int:report_id>")
@login_required
def detail(report_id):
    return fields_view(db.get_or_404(DimensionReport, report_id))


@bp.route("/<int:report_id>/delete", methods=["GET", "POST"])
@login_required
@permission_required("quality.delete")
def delete_report(report_id):
    if request.method != "POST":
        report = db.get_or_404(DimensionReport, report_id)
        return render_template("quality/dimension_reports/delete.html", report=report,
                               revision_token=report.revision,
                               reading_count=sum(bool(v) for p in report.points for v in p.readings))
    if request.form.get("confirm_delete_report") != "yes":
        abort(400, "Bitte das Löschen des Maßberichts bestätigen.")
    from factoryos.core.record_locks import protect_editor
    protect_editor()
    report = claim_report(report_id, request.form)
    # A new report may reuse the ID of a deleted SQLite row.
    if request.form.get("created_at") != report.created_at.isoformat():
        abort(409, "Dieser Maßbericht wurde zwischenzeitlich ersetzt.")
    activity.removed(report, "delete")
    db.session.delete(report)
    db.session.commit()
    current_app.logger.info("Maßbericht %s gelöscht durch Benutzer %s", report_id, current_user.id)
    flash(f"Maßbericht #{report_id} wurde gelöscht.", "success")
    return redirect(url_for("dimension_reports.overview"), code=303)


@bp.post("/<int:report_id>/metadata")
@login_required
def update_metadata(report_id):
    report = claim_report(report_id, request.form)
    try:
        values = metadata(request.form, report.sample_count)
        if values["sample_count"] < report.sample_count and any(
            any(point.readings[values["sample_count"]:]) for point in report.points
        ):
            raise ValueError("Stichprobe kann nicht verkleinert werden. Für die wegfallenden Teile sind bereits Istwerte erfasst.")
    except ValueError as error:
        db.session.rollback()
        return fields_view(report, metadata_values=request.form,
                           metadata_error=str(error)), 400
    before = activity.report_fields(report)
    for key, value in values.items():
        setattr(report, key, value)
    activity.metadata_edited(report, before)
    db.session.commit()
    flash("Berichtsdaten gespeichert.", "success")
    return redirect(detail_url(report_id, "berichtsdaten"), code=303)


def detach_markers(report):
    # Only the placement belongs to the drawing. Keep each result and its number.
    for point in report.points:
        point.pos_x = point.pos_y = None
        point.rotation = 0


def current_drawing(report_id):
    report = db.get_or_404(DimensionReport, report_id)
    if report.revision != submitted_revision(request.form):
        abort(409, "Der Maßbericht wurde zwischenzeitlich geändert. Bitte neu laden.")
    if not report.drawing_name:
        abort(404)
    return report


@bp.post("/<int:report_id>/drawing/remove")
@login_required
def remove_drawing(report_id):
    if request.form.get("confirm_remove") != "yes":
        abort(400, "Bitte das Entfernen der Zeichnung bestätigen.")
    scope = request.form.get("remove_scope", "drawing")
    if scope not in ("drawing", "all"):
        abort(400)
    if scope == "all" and request.form.get("confirm_delete_all") != "yes":
        report = current_drawing(report_id)
        readings = sum(bool(value) for point in report.points for value in point.readings)
        return render_template("quality/dimension_reports/confirm_remove.html", report=report,
                               revision_token=report.revision, reading_count=readings)

    report = claim_report(report_id, request.form)
    if not report.drawing_name:
        abort(404)
    activity.removed(report, "drawing_clear" if scope == "all" else "drawing_remove")
    if scope == "all":
        # delete-orphan removes results of this report in the same transaction.
        report.points.clear()
        message = "Zeichnung, Prüfmerkmale und Messwerte wurden entfernt."
    else:
        detach_markers(report)
        message = "Zeichnung entfernt. Alle Prüfmerkmale und Messwerte sind erhalten."
    report.drawing = report.drawing_name = None
    report.drawing_width = report.drawing_height = None
    db.session.commit()
    flash(message, "success")
    return redirect(detail_url(report_id, "masspruefung"), code=303)


@bp.post("/<int:report_id>/drawing/preview")
@login_required
def preview_drawing(report_id):
    from factoryos.modules.quality.inspection_plan.services.marker_service import render_qm_markers

    report = current_drawing(report_id)
    try:
        content, width, height = prepare_drawing(request.files.get("drawing"))
        positions = transferred_markers(report, width, height)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    stamps = [dict(x=x, y=y, number=point.sort_order, rotation=point.rotation)
              for point, x, y in positions]
    # Keep the preview at native resolution, including portrait drawings.
    preview = render_qm_markers(BytesIO(content), stamps, (width + 0.5) / 11.811, (height + 0.5) / 11.811)
    return send_file(preview, mimetype="image/png", conditional=False, max_age=0)


def drawing_error(report_id, message):
    if request.accept_mimetypes.best == "application/json":
        return jsonify(error=message), 400
    flash(message, "danger")
    return redirect(detail_url(report_id), code=303)


@bp.route("/<int:report_id>/drawing", methods=["GET", "POST"])
@login_required
def drawing(report_id):
    if request.method in ("GET", "HEAD"):
        report = db.get_or_404(DimensionReport, report_id)
        if not report.drawing_name:
            abort(404)
        return send_file(BytesIO(report.drawing), mimetype="image/jpeg", conditional=False, max_age=0)
    try:
        upload = request.files.get("drawing")
        content, width, height = prepare_drawing(upload)
    except ValueError as error:
        return drawing_error(report_id, str(error))
    report = claim_report(report_id, request.form)
    previous = report.drawing_name
    replacing = bool(previous)
    if replacing and request.form.get("drawing_action") != "replace":
        abort(409, "Es ist bereits eine Zeichnung vorhanden. Bitte „Zeichnung ersetzen“ wählen.")
    message = "Zeichnung ersetzt." if replacing else "Zeichnung hochgeladen."
    stamp_count = sum(point.pos_x is not None for point in report.points) if replacing else 0
    keep = request.form.get("keep_markers") == "yes"
    if stamp_count:
        if keep:
            try:
                positions = transferred_markers(report, width, height)
            except ValueError as error:
                db.session.rollback()
                return drawing_error(report_id, f"{error} Die bisherige Zeichnung bleibt erhalten.")
            for point, x, y in positions:
                point.pos_x, point.pos_y = x, y
            message += " Bitte die übernommenen Stempelpositionen prüfen."
        else:
            detach_markers(report)
            message += " Prüfmaße und Messwerte sind erhalten. Bitte die Stempel neu setzen."
    report.drawing = content
    report.drawing_width = width
    report.drawing_height = height
    # The browser may have rendered the first PDF page to a smaller image.
    report.drawing_name = (request.form.get("original_name", "").strip() or upload.filename)[:255]
    activity.drawing_saved(report, previous, stamp_count, keep)
    db.session.commit()
    flash(message, "success")
    if request.accept_mimetypes.best == "application/json":
        return jsonify(saved=True)
    return redirect(detail_url(report_id, "masspruefung"), code=303)


@bp.post("/<int:report_id>/measurement", defaults={"point_id": None})
@bp.post("/<int:report_id>/measurement/<int:point_id>")
@login_required
def save_measurement(report_id, point_id):
    report = claim_report(report_id, request.form)
    point = get_point(report_id, point_id) if point_id is not None else None
    try:
        values = measurement_data(request.form)
        values["readings"] = read_readings(request.form.getlist("sample_reading"), report.sample_count)
        note = request.form.get("note", "").strip()
        if len(note) > 500:
            raise ValueError("Bemerkung: Höchstens 500 Zeichen eingeben.")
        values["note"] = note
    except ValueError as error:
        db.session.rollback()
        return fields_view(report, measurement_error=str(error),
                           submitted=request.form, open_id=point_id), 400
    before = activity.point_fields(point) if point is not None else None
    if point is None:
        point = next_point(report, values)
        db.session.add(point)
    else:
        for key, value in values.items():
            setattr(point, key, value)
    activity.measurement_saved(report, point, before)
    db.session.commit()
    return redirect(detail_url(report_id, f"measurement-{point.id}"), code=303)


@bp.post("/<int:report_id>/measurement/<int:point_id>/remove")
@login_required
def remove_measurement(report_id, point_id):
    report = claim_report(report_id, request.form)
    point = get_point(report_id, point_id)
    activity.point_event(report, point, "measurement_remove")
    remove_point(report, point)
    db.session.commit()
    return redirect(detail_url(report_id, "messwerte"), code=303)


def remove_point(report, point):
    db.session.delete(point)
    for position, other in enumerate((item for item in report.points if item.id != point.id), 1):
        other.sort_order = position


def number(data, key, limit):
    try:
        value = float(data[key])
    except (KeyError, ValueError, TypeError, OverflowError) as error:
        raise ValueError("Ungültige Markerposition oder Drehung.") from error
    if not isfinite(value) or not 0 <= value <= limit:
        raise ValueError("Markerposition oder Drehung außerhalb des gültigen Bereichs.")
    return value


MARKER_ENDPOINTS = {
    "add_point", "create_characteristic_with_marker", "update_characteristic_position",
    "rotate_characteristic_marker", "delete_characteristic_marker", "place_existing_marker",
}


@bp.post("/<int:report_id>/markers/<operation>")
@login_required
def marker(report_id, operation):
    if operation not in MARKER_ENDPOINTS:
        abort(404)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    report = claim_report(report_id, data)
    width = report.drawing_width or LEGACY_DRAWING_SIZE[0]
    height = report.drawing_height or LEGACY_DRAWING_SIZE[1]
    try:
        if operation in ("add_point", "create_characteristic_with_marker"):
            if not report.drawing_name or str(data.get("section_id")) != str(report_id):
                abort(404)
            values = measurement_data(data) if operation == "create_characteristic_with_marker" else dict(QUICK_MEASUREMENT)
            values["pos_x"] = number(data, "pos_x", width)
            values["pos_y"] = number(data, "pos_y", height)
            point = next_point(report, values)
            db.session.add(point)
            db.session.flush()
            activity.measurement_saved(report, point, stamped=True)
            payload = {key: getattr(point, key) for key in ("id", "name", "target_value", "tolerance_minus",
                                                            "tolerance_plus", "unit", "pos_x", "pos_y")}
            payload.update(number=point.sort_order, section_id=report_id,
                           measurement_editor=render_template(
                               "quality/dimension_reports/measurement.html", report=report, point=point,
                               editable=True, revision_token=report.revision))
        else:
            point_id = data.get("id")
            if not str(point_id).isascii() or not str(point_id).isdecimal() or len(str(point_id)) > 18:
                abort(404)
            point = get_point(report_id, int(point_id))
            payload = {}
            if operation == "place_existing_marker":
                if not report.drawing_name:
                    abort(404)
                if point.pos_x is not None:
                    abort(409, "Das Prüfmaß hat bereits einen Stempel.")
                point.pos_x = number(data, "x", width)
                point.pos_y = number(data, "y", height)
                activity.point_event(report, point, "stamp_place")
                payload = dict(id=point.id, number=point.sort_order, pos_x=point.pos_x, pos_y=point.pos_y)
            elif point.pos_x is None:
                abort(404)
            elif operation == "delete_characteristic_marker":
                activity.point_event(report, point, "stamp_delete")
                remove_point(report, point)
            elif operation == "rotate_characteristic_marker":
                previous = point.rotation
                point.rotation = number(data, "rotation", 360) % 360
                if point.rotation != previous:
                    activity.point_event(report, point, "stamp_rotate", {
                        "stamp_angle": {"old": f"{previous:g}°", "new": f"{point.rotation:g}°"}
                    })
            else:
                previous = (point.pos_x, point.pos_y)
                point.pos_x = number(data, "x", width)
                point.pos_y = number(data, "y", height)
                if (point.pos_x, point.pos_y) != previous:
                    activity.point_event(report, point, "stamp_move")
    except ValueError as error:
        db.session.rollback()
        return jsonify(error=str(error)), 400
    revision = report.revision
    db.session.commit()
    return jsonify(success=True, **payload), 200, {"X-QM-Revision": str(revision)}


@bp.get("/<int:report_id>/pdf")
@login_required
def pdf(report_id):
    from .pdf import drawing_pdf, report_filename, report_pdf

    report = db.get_or_404(DimensionReport, report_id)
    drawing_only = request.args.get("part") == "drawing"
    if drawing_only and not report.drawing_name:
        abort(404)
    article_name = report.article_name
    if not article_name and report.article_no:
        article_name = db.session.scalar(select(Article.article_name).where(Article.article_no == report.article_no))
    document = drawing_pdf(report) if drawing_only else report_pdf(report)
    response = send_file(document, mimetype="application/pdf",
                         download_name=report_filename(report, article_name, drawing_only),
                         as_attachment=True, max_age=0)
    if request.method == "GET" and response.status_code == 200:
        activity.record(report, "drawing_export" if drawing_only else "report_export",
                        {"drawing_name": report.drawing_name} if drawing_only else {"sample_count": report.sample_count})
        db.session.commit()
    return response


@bp.after_request
def protect_private_data(response):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
