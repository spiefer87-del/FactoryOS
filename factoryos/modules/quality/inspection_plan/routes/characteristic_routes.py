from flask import request, jsonify, redirect, url_for, render_template
from flask_login import login_required

from factoryos.extensions import db
from ..models import QualityInspectionCharacteristic
from ..services.builder_service import readiness_errors, revision_token

from factoryos.modules.quality.inspection_plan.services.marker_service import (
    create_marker,
    create_characteristic_with_marker,
    update_marker_position,
    delete_marker,
    update_marker_rotation
)

from . import bp
from ..services.instruments import selection, choices, suitable


def marker_response(characteristic):
    section = characteristic.section
    version = section.version
    return jsonify(
        success=True,
        status="ok",
        id=characteristic.id,
        number=characteristic.sort_order,
        instrument=characteristic.instrument_label,
        name=characteristic.name,
        target_value=characteristic.target_value,
        tolerance_minus=characteristic.tolerance_minus,
        tolerance_plus=characteristic.tolerance_plus,
        unit=characteristic.unit,
        pos_x=characteristic.pos_x,
        pos_y=characteristic.pos_y,
        section_id=section.id,
        measurement_editor=render_template(
            "quality/inspection_plan/sections/measurement_editor.html",
            section=section, editable=True, new_marker_measurement=characteristic,
            revision_token=revision_token(version), form_id=None,
            instruments=choices()['dimension'], suitable=suitable,
        ),
        readiness=list(readiness_errors(version).values()),
        history=render_template("quality/inspection_plan/components/change_log.html", version=version),
    )


@bp.route("/set_characteristic_position", methods=["POST"])
@login_required
def quality_set_characteristic_position():

    data = request.get_json()

    characteristic = create_marker(
        data["section_id"],
        data["x"],
        data["y"]
    )

    return jsonify({"id": characteristic.id})


@bp.route("/update_characteristic_position", methods=["POST"])
@login_required
def quality_update_characteristic_position():

    data = request.get_json()

    char = db.session.get(QualityInspectionCharacteristic, data["id"])

    if char.section.version.status != "draft":
        return jsonify({"error": "revision locked"}), 403

    update_marker_position(
        data["id"],
        data["x"],
        data["y"]
    )

    return jsonify({"success": True})


@bp.route("/delete_characteristic_marker", methods=["POST"])
@login_required
def quality_delete_characteristic_marker():

    data = request.get_json()

    char = db.session.get(QualityInspectionCharacteristic, data.get("id"))

    if char.section.version.status != "draft":
        return jsonify({"error": "revision locked"}), 403

    delete_marker(char.id)

    return jsonify({"success": True})


@bp.route("/create_characteristic_with_marker", methods=["POST"])
@login_required
def quality_create_characteristic_with_marker():

    data = request.json if request.is_json else request.form

    try:
        gauge_id = selection(data.get('gauge_id'), 'dimension')
    except ValueError as exc:
        db.session.rollback()
        return jsonify(error=str(exc)), 422
    characteristic = create_characteristic_with_marker(dict(data, gauge_id=gauge_id))

    # ==========================================
    # NORMALER FORM SUBMIT
    # ==========================================

    if not request.is_json:

        section = characteristic.section
        version = section.version

        return redirect(
            url_for(
                "inspection.quality_version_edit",
                plan_id=version.plan_id,
                version_id=version.id
            )
        )

    # ==========================================
    # AJAX RETURN
    # ==========================================

    return marker_response(characteristic)

@bp.route("/add_point", methods=["POST"])
@login_required
def quality_add_point():

    data = request.get_json()

    characteristic = create_marker(
        data.get("section_id"),
        data.get("pos_x"),
        data.get("pos_y")
    )

    return marker_response(characteristic)

@bp.route("/rotate_characteristic_marker", methods=["POST"])
@login_required
def quality_rotate_characteristic_marker():

    data = request.get_json()

    char = db.session.get(
        QualityInspectionCharacteristic,
        data["id"]
    )

    if not char:
        return jsonify({
            "error": "marker not found"
        }), 404

    if char.section.version.status != "draft":
        return jsonify({
            "error": "revision locked"
        }), 403

    update_marker_rotation(
        data["id"],
        data["rotation"]
    )

    return jsonify({
        "success": True
    })
