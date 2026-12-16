"""Older forms use the same permission, revision and calibration checks."""
from flask_login import login_required
from . import bp


@bp.route("/section/<int:section_id>/add_gauge_check", methods=["POST"])
@login_required
def quality_add_gauge_check(section_id):
    from .builder_routes import quality_save_gauge
    return quality_save_gauge(section_id)
