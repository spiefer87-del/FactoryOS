from datetime import datetime
from flask import render_template, request, url_for
from flask_login import login_required,current_user
from factoryos.core.auth import has_permission
from factoryos.modules.production.services.order_statistics import local_label,local_time

from factoryos.modules.production.services.timeline_service import (
    HORIZONS, get_machine_timeline, parse_timeline_range, validate_timeline_range,
)

from . import bp


@bp.route("/")
@login_required
def dashboard():

    return render_template(
        "production/dashboard.html"
    )


def _preset_start(value):
    if value is None:
        return None
    try:
        start = datetime.fromisoformat(value)
        if start.tzinfo is None and 1970 <= start.year <= 2100:
            return start
    except ValueError:
        pass
    raise ValueError("Ungültiger Beginn der Timeline. Bitte den Zeitraum neu wählen.")


def _custom_fields(start, end):
    fields = {}
    for key, stamp in (("von", start), ("bis", end)):
        wall = local_time(stamp)
        fields[key] = wall.strftime("%Y-%m-%dT%H:%M:%S" if wall.second else "%Y-%m-%dT%H:%M")
        if wall.replace(fold=0).utcoffset() != wall.replace(fold=1).utcoffset():
            fields[key + "_fold"] = str(wall.fold)
    return fields


def _adjacent_url(selected, start, end, direction):
    # Work in UTC so each neighbouring window shares exactly one boundary,
    # including both occurrences of the repeated hour in Berlin.
    shift = (end - start) * direction
    first, last = start + shift, end + shift
    try:
        validate_timeline_range(first, last)
    except ValueError:
        return None
    params = (_custom_fields(first, last) if selected == "custom"
              else {"start_utc": first.isoformat()})
    return url_for("production.booking_dashboard", zeitraum=selected, _anchor="timeline", **params)


@bp.route("/booking")
@login_required
def booking_dashboard():
    selected = request.args.get("zeitraum", "24h")
    if selected not in HORIZONS and selected != "custom":
        selected = "24h"
    error = None
    previous_url = next_url = None
    try:
        if selected == "custom":
            start, end = parse_timeline_range(request.args.get("von", ""), request.args.get("bis", ""),
                                              request.args.get("von_fold", ""), request.args.get("bis_fold", ""))
            timeline = get_machine_timeline("custom", range_start=start, range_end=end)
        else:
            timeline = get_machine_timeline(selected, range_start=_preset_start(request.args.get("start_utc")))
        start, end = timeline["range_start"], timeline["range_end"]
        previous_url = _adjacent_url(selected, start, end, -1)
        next_url = _adjacent_url(selected, start, end, 1)
    except (ValueError, OverflowError) as exc:
        error = str(exc) + " Angezeigt werden vorläufig 24 Stunden um jetzt. Bitte Eingabe korrigieren."
        timeline = get_machine_timeline()
    fields = (request.args if selected == "custom"
              else _custom_fields(timeline["range_start"], timeline["range_end"]))
    from factoryos.modules.production.services.tool_mount_service import tool_snapshot,tool_label
    tool_mounts={lane['machine'].id:tool_label(tool_snapshot(lane['machine'].id)) for lane in timeline['lanes']}
    return render_template(
        "production/booking/dashboard.html",
        **timeline,
        tool_mounts=tool_mounts,
        can_correct_time=has_permission(current_user,"production.edit_booking_time"),
        local_label=local_label,
        selected_horizon=selected,range_error=error,
        previous_url=previous_url, next_url=next_url,
        custom_fields=fields,
    ),400 if error else 200
