import os

from flask import request, redirect, jsonify, current_app, url_for
from flask_login import login_required

from ..models import QualityInspectionSection, QualityInspectionDimensionSnippet

from factoryos.modules.quality.inspection_plan.services.drawing_service import (
    upload_drawing,
    upload_snippets,
    delete_snippet
)

from factoryos.modules.quality.inspection_plan.services.feature_detection_service import (
    detect_drawing_features
)

from . import bp


# --------------------------------------------------
# Upload Drawing
# --------------------------------------------------

@bp.route("/section/<int:section_id>/upload_drawing", methods=["POST"])
@login_required
def quality_upload_drawing(section_id):

    section = QualityInspectionSection.query.get_or_404(section_id)

    file = request.files.get("drawing")

    if not file:
        return redirect(request.referrer or url_for("inspection.quality_inspection_plan"))

    upload_drawing(section, file)

    return redirect(request.referrer or url_for("inspection.quality_inspection_plan"))


# --------------------------------------------------
# Upload Snippet
# --------------------------------------------------

@bp.route("/section/<int:section_id>/upload_snippet", methods=["POST"])
@login_required
def quality_upload_snippet(section_id):

    section = QualityInspectionSection.query.get_or_404(section_id)

    from flask import abort
    from .version_routes import render_editor
    from factoryos.extensions import db

    if section.section_type != 'dimension':
        abort(400)
    uploads = [f for key in ('snippet', 'camera')
               for f in request.files.getlist(key) if f and f.filename]
    wants_json = request.accept_mimetypes.best == 'application/json'
    try:
        upload_snippets(section, uploads, request.form.get('description', '').strip())
    except (ValueError, OSError) as exc:
        db.session.rollback()
        message = str(exc) if isinstance(exc, ValueError) else 'Bild konnte nicht gespeichert werden. Bitte Speicherplatz prüfen.'
        if wants_json:
            return jsonify(error=message), 422
        return render_editor(section.version, {'snippet': message}, dict(request.form),
                             'snippets-' + str(section.id), 422)
    target = url_for('inspection.quality_version_edit', plan_id=section.version.plan_id,
                     version_id=section.version.id, _anchor='section-' + str(section.id))
    return jsonify(url=target) if wants_json else redirect(target, code=303)


# --------------------------------------------------
# Delete Snippet
# --------------------------------------------------

@bp.route("/snippet/<int:snippet_id>/delete", methods=["POST"])
@login_required
def quality_delete_snippet(snippet_id):

    snippet = QualityInspectionDimensionSnippet.query.get_or_404(snippet_id)

    delete_snippet(snippet)

    return redirect(request.referrer or url_for("inspection.quality_inspection_plan"))


# --------------------------------------------------
# Detect Drawing Features
# --------------------------------------------------

@bp.route("/detect_features/<int:section_id>")
@login_required
def detect_features(section_id):

    section = QualityInspectionSection.query.get_or_404(section_id)

    if not section.drawing_path:
        return jsonify([])

    img_path = os.path.join(
        current_app.static_folder,
        section.drawing_path
    )

    circles = detect_drawing_features(img_path)

    return jsonify(circles)


@bp.post('/snippet/<int:snippet_id>/edit')
@login_required
def quality_edit_snippet(snippet_id):
    from factoryos.extensions import db
    from ..services.snippet_editor import update
    snippet = QualityInspectionDimensionSnippet.query.get_or_404(snippet_id)
    try:
        update(snippet, request.get_json())
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 422
    db.session.commit()
    return jsonify(success=True)
