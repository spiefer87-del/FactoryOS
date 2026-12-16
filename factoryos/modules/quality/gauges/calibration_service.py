"""Messmittel und Kalibrierungen. Änderungen und Aktivitäten werden gemeinsam gespeichert."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from dateutil.relativedelta import relativedelta
from flask import has_request_context
from flask_login import current_user
from sqlalchemy import func

from factoryos.core.services.change_log_service import log_change, record_entity, snapshot
from factoryos.extensions import db
from .models import Gauge, GaugeCalibration

STATES = {"active": "Aktiv", "inspection": "In Prüfung", "blocked": "Gesperrt", "inactive": "Außer Betrieb"}
DUE = {"overdue": "Überfällig", "warning": "Binnen 30 Tagen", "ok": "Im Zeitplan", "unknown": "Ohne Termin"}
RESULTS = {"ok": "Bestanden", "failed": "Nicht bestanden"}
TYPES = ("Messschieber", "Bügelmessschraube", "Messuhr", "Höhenmessgerät", "Grenzlehrdorn",
         "Gewindelehre", "Prüfstift", "Waage", "Profilprojektor", "Koordinatenmessgerät", "Sonstiges")
FIELDS = {"gauge_no": ("Messmittelnummer", 50), "name": ("Bezeichnung", 200),
          "gauge_type": ("Messmittelart", 50), "location": ("Standort", 100),
          "manufacturer": ("Hersteller", 100), "serial_no": ("Seriennummer", 100),
          "measuring_range": ("Messbereich", 100), "resolution": ("Auflösung", 100),
          "comment": ("Hinweise", 2000)}
TRACKED = (*FIELDS, "calibration_interval", "status", "last_calibration", "next_calibration")


class Conflict(Exception):
    pass


def today():
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def calibration_status(gauge, day=None):
    if not gauge.next_calibration:
        return "unknown"
    days = (gauge.next_calibration - (day or today())).days
    return "overdue" if days < 0 else "warning" if days <= 30 else "ok"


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
    number = values["gauge_no"].upper()
    if len(number) > 50:
        raise ValueError("Messmittelnummer zu lang.")
    if gauge and gauge.gauge_no:
        number = gauge.gauge_no
    if not gauge or not gauge.gauge_no:
        if Gauge.query.filter(func.upper(func.trim(Gauge.gauge_no)) == number).first():
            raise ValueError("Diese Messmittelnummer ist bereits vergeben.")
    values["gauge_no"] = number
    raw = str(data.get("calibration_interval") or "")
    if not raw.isascii() or not raw.isdigit() or len(raw) > 3 or not 1 <= int(raw) <= 120:
        raise ValueError("Bitte ein Kalibrierintervall von 1 bis 120 Monaten angeben.")
    values["calibration_interval"] = int(raw)
    return values


def create_gauge(data):
    gauge = Gauge(**master_values(data), status="active")
    if data.get("last_calibration"):
        gauge.last_calibration = parse_day(data["last_calibration"])
        gauge.next_calibration = calculate_next_calibration(gauge.last_calibration, gauge.calibration_interval)
    db.session.add(gauge)
    record_entity(gauge, "gauge", "create", TRACKED, category="quality")
    if gauge.last_calibration:
        # A supplied date explicitly confirms a prior pass. Preserve provenance for the journal.
        save_calibration(gauge, {"calibration_date": gauge.last_calibration.isoformat(),
                                 "result": "ok", "note": "Bei der Anlage als letzte bestandene Kalibrierung übernommen."})
    db.session.commit()
    return gauge


def edit_gauge(gauge, data):
    before = snapshot(gauge, TRACKED)
    values = master_values(data, gauge)
    if values["name"] != gauge.name:
        from ..inspection_plan.models import QualityInspectionGaugeCheck as Check
        if Check.query.filter_by(gauge_id=gauge.id).first():
            raise ValueError("Die Bezeichnung ist bereits in einem Prüfplan hinterlegt und bleibt unverändert.")
    for key, value in values.items():
        setattr(gauge, key, value)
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
    if gauge.last_calibration and day < gauge.last_calibration:
        raise ValueError("Das Datum liegt vor der zuletzt erfassten Kalibrierung.")
    result = data.get("result")
    if result not in RESULTS:
        raise ValueError("Bitte das Ergebnis der Kalibrierung auswählen.")
    due = calculate_next_calibration(day, gauge.calibration_interval) if result == "ok" else None
    if result == "ok" and not due:
        raise ValueError("Bitte zuerst ein gültiges Kalibrierintervall im Messmittel eintragen.")
    entry = GaugeCalibration(gauge_id=gauge.id, calibration_date=day, next_calibration=due, result=result,
        laboratory=clean(data, "laboratory", "Prüfstelle", 150),
        certificate_no=clean(data, "certificate_no", "Zertifikatsnummer", 100),
        note=clean(data, "note", "Bemerkung", 2000),
        recorded_by=current_user.username if has_request_context() and current_user.is_authenticated else None)
    old = gauge.status
    gauge.last_calibration = day
    gauge.next_calibration = due
    if result == "failed":
        gauge.status = "blocked"
    elif gauge.status != "inactive":
        gauge.status = "active"
    db.session.add(entry)
    db.session.flush()
    fields = snapshot(entry, ("calibration_date", "next_calibration", "laboratory", "certificate_no", "note"))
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
    before = snapshot(gauge, ("status", "next_calibration"))
    gauge.status = new_status
    if new_status == "blocked":
        gauge.next_calibration = None
    audit = record_entity(gauge, "gauge", "update", ("status", "next_calibration"), before=before, category="quality")
    if reason:
        audit.changes = {**audit.changes, "reason": reason}
    db.session.commit()
    return gauge
