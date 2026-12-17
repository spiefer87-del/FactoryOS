"""Messmittel und Kalibrierungen. Änderungen und Aktivitäten werden gemeinsam gespeichert."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta
from flask import has_request_context
from flask_login import current_user
from sqlalchemy import func

from factoryos.core.services.change_log_service import log_change, record_entity, snapshot
from factoryos.extensions import db
from .models import Gauge, GaugeCalibration, GaugeGroup
from .groups import SCOPES

STATES = {"active": "Aktiv", "inspection": "In Prüfung", "blocked": "Gesperrt", "inactive": "Außer Betrieb"}
DUE = {"overdue": "Überfällig", "warning": "Binnen 30 Tagen", "ok": "Im Zeitplan", "unknown": "Ohne Termin"}
RESULTS = {"ok": "Bestanden", "failed": "Nicht bestanden"}
FIELDS = {"gauge_no": ("Messmittelnummer", 50), "name": ("Bezeichnung", 200),
          "gauge_type": ("Messmittelart", 50), "location": ("Standort", 100),
          "manufacturer": ("Hersteller", 100), "serial_no": ("Seriennummer", 100),
          "measuring_range": ("Messbereich", 100), "resolution": ("Auflösung", 100),
          "comment": ("Hinweise", 2000)}
TRACKED = (*FIELDS, "plan_usage", "group_code", "variant", "internal_interval", "external_interval",
           "internal_last", "external_last", "internal_due", "external_due", "calibration_interval", "status", "last_calibration", "next_calibration")


class Conflict(Exception):
    pass


def today():
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def scopes(gauge):
    return [scope for scope in SCOPES if getattr(gauge, scope + "_interval")]


def sync_dates(gauge):
    # The existing inspection plan SQL checks next_calibration >= today.
    # No overall clearance unless EVERY required check has a date.
    active = scopes(gauge)
    dates = [getattr(gauge, scope + "_due") for scope in active]
    gauge.next_calibration = min(dates) if dates and all(dates) else None
    gauge.last_calibration = max((d for d in (gauge.internal_last, gauge.external_last) if d), default=None)


def schedule(gauge):
    return [dict(key=k, label=SCOPES[k], months=getattr(gauge,k+"_interval"),
                 last=getattr(gauge,k+"_last"), due=getattr(gauge,k+"_due"),
                 failed=getattr(gauge,k+"_failed")) for k in scopes(gauge)]


def date_status(due, day=None):
    if not due:
        return "unknown"
    days = (due - (day or today())).days
    return "overdue" if days < 0 else "warning" if days <= 30 else "ok"


def priority_due(gauge, day=None):
    # An overdue check must stay visible even when the other check has no date.
    if gauge.next_calibration:
        return gauge.next_calibration
    cutoff = day or today()
    return min((d for d in (gauge.internal_due, gauge.external_due) if d and d < cutoff), default=None)


def calibration_status(gauge, day=None):
    return date_status(priority_due(gauge, day), day)


def usable(gauge):
    return bool(gauge and gauge.status == "active" and calibration_status(gauge) in ("warning", "ok"))


def calculate_next_calibration(calibration_date, interval):
    try:
        months = int(interval)
        if calibration_date and 1 <= months <= 120:
            return calibration_date + relativedelta(months=months)
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def clean(data, key, label, limit, required=False):
    value = (data.get(key) or "").strip()
    if required and not value:
        raise ValueError(f"{label} bitte angeben.")
    if len(value) > limit:
        raise ValueError(f"{label} darf höchstens {limit} Zeichen lang sein.")
    return value


def parse_day(raw):
    try:
        value = date.fromisoformat(raw or "")
    except ValueError:
        raise ValueError("Bitte ein gültiges Kalibrierdatum angeben.") from None
    if value > today():
        raise ValueError("Das Kalibrierdatum darf nicht in der Zukunft liegen.")
    return value


def claim(gauge_id, revision):
    # SQLite serializes writers before re-reading the current data.
    changed = db.session.execute(db.update(Gauge).where(
        Gauge.id == gauge_id, Gauge.revision == revision
    ).values(revision=Gauge.revision + 1).execution_options(synchronize_session=False))
    if changed.rowcount != 1:
        raise Conflict("Das Messmittel wurde bereits geändert. Bitte neu laden und die Angaben prüfen.")
    db.session.expire_all()
    return db.session.get(Gauge, gauge_id)


def master_values(data, gauge=None):
    values = {key: clean(data, key, label, limit, key in ("name", "gauge_no"))
              for key, (label, limit) in FIELDS.items()}
    usage = data.get("plan_usage", gauge.plan_usage if gauge else None) or None
    if usage not in (None, "dimension", "gauge"):
        raise ValueError("Bitte die Verwendung im Prüfplan prüfen.")
    values["plan_usage"] = usage
    number = values["gauge_no"].upper()
    if len(number) > 50:
        raise ValueError("Messmittelnummer zu lang.")
    if gauge and gauge.gauge_no:
        number = gauge.gauge_no
    if not gauge or not gauge.gauge_no:
        if Gauge.query.filter(func.upper(func.trim(Gauge.gauge_no)) == number).first():
            raise ValueError("Diese Messmittelnummer ist bereits vergeben.")
    values["gauge_no"] = number
    # Older internal callers may still supply a single interval without a scope.
    if "group_code" not in data and "calibration_interval" in data and not gauge:
        values["calibration_interval"] = parse_interval(data["calibration_interval"])
        return values
    code = data.get("group_code")
    values["group_code"] = code
    if code != "custom":
        if not gauge:
            # Acquire the same SQLite write lock as group edits before reading the group.
            db.session.execute(db.update(GaugeGroup).where(GaugeGroup.group_code == code)
                               .values(revision=GaugeGroup.revision))
        group = GaugeGroup.query.filter_by(group_code=code).populate_existing().first()
        if not group or (not group.active and (not gauge or gauge.group_code != code)):
            raise ValueError("Bitte eine aktive Prüfmittelgruppe oder eine eigene Messmittelart wählen.")
        token = data.get("group_version")
        if token and token != f"{group.id}-{group.revision}":
            raise ValueError("Die Gruppe wurde zwischenzeitlich geändert. Bitte Ausführung und Intervalle prüfen.")
        values.update(gauge_type=group.name, variant=group.variant)
    else:
        variant = data.get("variant", "")
        if variant not in ("", "analog", "digital") or not values["gauge_type"]:
            raise ValueError("Bitte eine eigene Messmittelart und eine gültige Ausführung angeben.")
        values["variant"] = variant
    for scope in SCOPES:
        key = scope + "_interval"
        raw = data.get(key)
        values[key] = parse_interval(raw) if raw else None
        if not values[key] and data.get(scope + "_last"):
            raise ValueError(f"{SCOPES[scope]} benötigt ein Intervall zum angegebenen Datum.")
    if not any(values[k + "_interval"] for k in SCOPES):
        raise ValueError("Bitte mindestens ein Prüfintervall angeben.")
    return values


def parse_interval(raw):
    raw = str(raw or "")
    if not raw.isascii() or not raw.isdigit() or len(raw) > 3 or not 1 <= int(raw) <= 120:
        raise ValueError("Bitte ein Prüfintervall von 1 bis 120 Monaten angeben.")
    return int(raw)


def create_gauge(data):
    gauge = Gauge(**master_values(data), status="active")
    initial = []
    for scope in scopes(gauge) or [None]:
        key = scope + "_last" if scope else "last_calibration"
        if data.get(key):
            initial.append((scope, parse_day(data[key])))
    db.session.add(gauge)
    record_entity(gauge, "gauge", "create", TRACKED, category="quality")
    for scope, day in initial:
        save_calibration(gauge, {"calibration_date": day.isoformat(), "inspection_scope": scope,
                                 "result": "ok", "note": "Bei der Anlage als letzte bestandene Prüfung übernommen."})
    db.session.commit()
    return gauge


def update_schedule(gauge, values, data):
    if not scopes(gauge) and (gauge.last_calibration or gauge.next_calibration or gauge.calibration_interval):
        target = data.get("assign_previous")
        if target not in SCOPES or not values[target + "_interval"]:
            raise ValueError("Bitte die bisherige Frist einer geplanten Prüfart zuordnen.")
        values[target + "_last"] = gauge.last_calibration
        values[target + "_due"] = gauge.next_calibration
        values["calibration_interval"] = None
    for scope in scopes(gauge):
        if values[scope + "_interval"]:
            continue
        if getattr(gauge, scope + "_failed"):
            raise ValueError("Eine nicht bestandene Prüfart muss zuerst erfolgreich nachgeprüft werden.")
        if data.get("remove_" + scope) != "yes":
            raise ValueError(f"Bitte das Beenden der Prüfart „{SCOPES[scope]}“ bestätigen.")
        values[scope + "_last"] = values[scope + "_due"] = None


def edit_gauge(gauge, data):
    before = snapshot(gauge, TRACKED)
    values = master_values(data, gauge)
    if values["name"] != gauge.name:
        from ..inspection_plan.models import QualityInspectionGaugeCheck as Check, QualityInspectionCharacteristic as Measure
        if Check.query.filter_by(gauge_id=gauge.id).first() or Measure.query.filter_by(gauge_id=gauge.id).first():
            raise ValueError("Die Bezeichnung ist bereits in einem Prüfplan hinterlegt und bleibt unverändert.")
    update_schedule(gauge, values, data)
    for key, value in values.items():
        setattr(gauge, key, value)
    sync_dates(gauge)
    if not record_entity(gauge, "gauge", "update", TRACKED, before=before, category="quality"):
        db.session.rollback()
        return False
    db.session.commit()
    return True


def create_gauge_calibration(gauge_id, data, *, revision=None):
    gauge = claim(gauge_id, revision) if revision is not None else db.session.get(Gauge, gauge_id)
    if not gauge:
        raise ValueError("Messmittel nicht gefunden.")
    entry = save_calibration(gauge, data)
    db.session.commit()
    return entry


def save_calibration(gauge, data):
    day = parse_day(data.get("calibration_date"))
    active = scopes(gauge)
    scope = data.get("inspection_scope")
    if (active and scope not in active) or (not active and scope):
        raise ValueError("Bitte eine für dieses Messmittel geplante Prüfart wählen.")
    last = getattr(gauge, scope + "_last") if scope else gauge.last_calibration
    interval = getattr(gauge, scope + "_interval") if scope else gauge.calibration_interval
    if last and day < last:
        raise ValueError("Das Datum liegt vor der zuletzt erfassten Kalibrierung.")
    result = data.get("result")
    if result not in RESULTS:
        raise ValueError("Bitte das Ergebnis der Kalibrierung auswählen.")
    due = calculate_next_calibration(day, interval) if result == "ok" else None
    if result == "ok" and not due:
        raise ValueError("Bitte zuerst ein gültiges Kalibrierintervall im Messmittel eintragen.")
    entry = GaugeCalibration(gauge_id=gauge.id, inspection_scope=scope, interval_months=interval, calibration_date=day, next_calibration=due, result=result,
        laboratory=clean(data, "laboratory", "Prüfstelle", 150),
        certificate_no=clean(data, "certificate_no", "Zertifikatsnummer", 100),
        note=clean(data, "note", "Bemerkung", 2000),
        recorded_by=current_user.username if has_request_context() and current_user.is_authenticated else None)
    old = gauge.status
    if scope:
        setattr(gauge, scope + "_last", day)
        setattr(gauge, scope + "_due", due)
        setattr(gauge, scope + "_failed", result == "failed")
        sync_dates(gauge)
    else:
        gauge.last_calibration = day
        gauge.next_calibration = due
    if result == "failed":
        gauge.status = "blocked"
    elif gauge.status != "inactive":
        gauge.status = "blocked" if gauge.internal_failed or gauge.external_failed else "active"
    db.session.add(entry)
    db.session.flush()
    fields = snapshot(entry, ("calibration_date", "next_calibration", "laboratory", "certificate_no", "note"))
    if scope:
        fields.update(inspection_scope=SCOPES[scope], interval_months=interval)
    fields.update(calibration_id=entry.id, result=RESULTS[result])
    if old != gauge.status:
        fields["status"] = {"old": old, "new": gauge.status}
    log_change("gauge", gauge.id, "calibration", fields, "quality", gauge.gauge_no)
    return entry


def update_gauge_status(gauge_id, new_status, *, revision=None, reason=""):
    gauge = claim(gauge_id, revision) if revision is not None else db.session.get(Gauge, gauge_id)
    if not gauge or new_status not in STATES or new_status == gauge.status:
        raise ValueError("Bitte einen anderen Status auswählen.")
    if new_status == "active" and (gauge.status == "blocked" or calibration_status(gauge) not in ("warning", "ok")):
        raise ValueError("Zur Aktivierung ist eine gültige, bestandene Kalibrierung erforderlich.")
    if gauge.status == "blocked" and new_status != "inactive":
        raise ValueError("Ein gesperrtes Messmittel benötigt zuerst eine bestandene Kalibrierung.")
    changed_fields = ("status", "next_calibration", "internal_due", "external_due")
    before = snapshot(gauge, changed_fields)
    gauge.status = new_status
    if new_status == "blocked":
        gauge.internal_due = gauge.external_due = gauge.next_calibration = None
    audit = record_entity(gauge, "gauge", "update", changed_fields, before=before, category="quality")
    if reason:
        audit.changes = {**audit.changes, "reason": reason}
    db.session.commit()
    return gauge
