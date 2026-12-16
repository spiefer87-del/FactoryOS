"""Small human-readable events, committed with the report mutation."""
from factoryos.core.services.change_log_service import log_change

from .service import REASONS


def report_fields(report):
    return {
        "title": report.title,
        "article_no": report.article_no,
        "article_name": report.article_name,
        "tool_no": report.tool_no,
        "report_reason": REASONS.get(report.reason, report.reason),
        "report_reference": report.reference,
        "report_date": report.measured_on.strftime("%d.%m.%Y"),
        "sample_count": report.sample_count,
    }


def point_fields(point):
    fields = {
        "characteristic": point.name,
        "nominal": point.target_value,
        "tolerance_minus": point.tolerance_minus,
        "tolerance_plus": point.tolerance_plus,
        "unit": point.unit,
        "note": point.note,
    }
    # Keep part numbers even if individual readings are empty or later cleared.
    fields.update({f"reading_{i}": value for i, value in enumerate(point.readings, 1) if value})
    return fields


def differences(before, after):
    changes = {}
    for key in dict.fromkeys([*before, *after]):
        old, new = before.get(key), after.get(key)
        if old != new and not (old in (None, "") and new in (None, "")):
            changes[key] = {"old": old, "new": new}
    return changes


def record(report, action, changes=None):
    """Snapshot the identifying data so deletions and later edits remain intelligible."""
    details = {"article_no": report.article_no, "article_name": report.article_name,
               "tool_no": report.tool_no, "report_reference": report.reference}
    details.update(changes or {})
    event = log_change("dimension_report", report.id, action,
                       changes={k: v for k, v in details.items() if v not in (None, "")},
                       category="quality", entity_name=f"#{report.id} · {report.title}"[:200])
    if action == "create":
        # The feed uses this pair (ID, timestamp) to recognize legacy reports.
        event.created_at = report.created_at


def created(report):
    fields = report_fields(report)
    fields.pop("title")
    record(report, "create", fields)


def metadata_edited(report, before):
    changes = differences(before, report_fields(report))
    if changes:
        record(report, "update", changes)


def removed(report, action):
    details = {"drawing_name": report.drawing_name}
    if action in ("delete", "drawing_clear"):
        details.update(characteristic_count=len(report.points),
                       reading_count=sum(bool(v) for p in report.points for v in p.readings))
    else:
        details["measurements_kept"] = len(report.points)
    record(report, action, details)


def drawing_saved(report, previous, stamp_count, keep):
    details = {"drawing_name": report.drawing_name}
    if previous:
        if previous != report.drawing_name:
            details["drawing_name"] = {"old": previous, "new": report.drawing_name}
        if stamp_count:
            details["stamps_kept" if keep else "stamps_reset"] = stamp_count
    record(report, "drawing_replace" if previous else "drawing_upload", details)


def point_event(report, point, action, changes=None):
    fields = {"report_point": f"Nr. {point.sort_order}" + (f" · {point.name}" if point.name else "")}
    if action in ("measurement_remove", "stamp_delete"):
        fields["reading_count"] = sum(bool(v) for v in point.readings)
    fields.update(changes or {})
    record(report, action, fields)


def measurement_saved(report, point, before=None, stamped=False):
    values = point_fields(point)
    if before is None:
        values.pop("characteristic")
        point_event(report, point, "stamp_create" if stamped else "measurement_add", values)
    else:
        changes = differences(before, values)
        if changes:
            action = "readings_update" if all(k.startswith("reading_") for k in changes) else "measurement_update"
            point_event(report, point, action, changes)
