"""Verwaltung der Prüfmittelgruppen und ihrer Zuordnungen."""
import re

from factoryos.core.services.change_log_service import record_entity, snapshot
from factoryos.extensions import db
from .calibration_service import Conflict, clean, parse_interval
from .models import Gauge, GaugeGroup

FIELDS = ("group_code", "name", "variant", "internal_interval", "external_interval", "active")
LINK_FIELDS = ("group_code", "gauge_type", "variant")


def catalog():
    return {row.group_code: row for row in GaugeGroup.query.order_by(GaugeGroup.group_code)}


def validate(data):
    code = clean(data, "group_code", "Gruppennummer", 16, True).upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,15}", code) or code == "CUSTOM":
        raise ValueError("Bitte eine gültige Gruppennummer wählen. CUSTOM ist reserviert.")
    variant = data.get("variant", "")
    if variant not in ("", "analog", "digital"):
        raise ValueError("Bitte eine gültige Ausführung wählen.")
    if data.get("active") not in ("1", "0"):
        raise ValueError("Bitte einen Status wählen.")
    values = dict(group_code=code, name=clean(data, "name", "Messmittelart", 50, True),
                  variant=variant, active=data["active"] == "1")
    for field in ("internal_interval", "external_interval"):
        values[field] = parse_interval(data[field]) if data.get(field) else None
    return values


def save_group(group, data, revision=None):
    values = validate(data)
    if group is None:
        group = GaugeGroup(**values)
        db.session.add(group)
        before = None
    else:
        result = db.session.execute(db.update(GaugeGroup).where(
            GaugeGroup.id == group.id, GaugeGroup.revision == revision
        ).values(revision=GaugeGroup.revision + 1).execution_options(synchronize_session=False))
        if result.rowcount != 1:
            raise Conflict("Die Gruppe wurde bereits geändert. Bitte den aktuellen Stand öffnen.")
        db.session.refresh(group)
        before = snapshot(group, FIELDS)
        if any(before[k] != values[k] for k in ("group_code", "name", "variant")):
            linked = Gauge.query.filter_by(group_code=group.group_code).all()
            if linked and data.get("confirm_count") != str(len(linked)):
                raise ValueError("Bitte die Änderung für die angezeigten Messmittel bestätigen.")
            for gauge in linked:
                old = snapshot(gauge, LINK_FIELDS)
                gauge.group_code, gauge.gauge_type, gauge.variant = (
                    values["group_code"], values["name"], values["variant"])
                gauge.revision += 1
                record_entity(gauge, "gauge", "update", LINK_FIELDS, before=old,
                              category="quality", entity_name=gauge.gauge_no)
        for key, value in values.items():
            setattr(group, key, value)
    log = record_entity(group, "gauge_group", "create" if before is None else "update",
                        FIELDS, before=before, category="quality",
                        entity_name=group.group_code + " · " + group.title)
    if not log:
        db.session.rollback()
        return False
    db.session.commit()
    return True
