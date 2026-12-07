from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from factoryos.core.access_control import valid_csrf
from factoryos.core.services.change_log_service import log_change, same_value, snapshot
from factoryos.extensions import db

from . import bp
from ..models import ToolSparePart
from ..queries.tool_queries import get_tool


CATEGORIES = ("Jahresstempel", "Datumsstempel", "Auswerfer", "Dichtungen",
              "Heißkanal", "Einsätze", "Führungen", "Sonstiges")

TEXT_FIELDS = {
    "name": ("Bezeichnung", 150, True),
    "category": ("Kategorie", 80, True),
    "part_no": ("Ersatzteilnummer", 100, True),
    "supplier": ("Lieferant", 150, False),
    "supplier_part_no": ("Lieferanten- / Bestellnummer", 100, False),
    "position": ("Einbauposition", 100, False),
    "note": ("Notiz", 1000, False),
}
FIELDS = (*TEXT_FIELDS, "interval_months", "next_replacement", "archived")


def read_part(form, editing):
    values = {}
    for key, (label, length, required) in TEXT_FIELDS.items():
        value = form.get(key, "").strip()
        if required and not value:
            raise ValueError(f"{label} bitte ausfüllen.")
        if len(value) > length:
            raise ValueError(f"{label} darf höchstens {length} Zeichen enthalten.")
        values[key] = value

    raw_interval = form.get("interval_months", "").strip()
    try:
        interval = int(raw_interval) if raw_interval else None
        if interval is not None and not 1 <= interval <= 120:
            raise ValueError
    except ValueError:
        raise ValueError("Das Wechselintervall muss zwischen 1 und 120 Monaten liegen.") from None

    raw_date = form.get("next_replacement", "").strip()
    try:
        due_date = date.fromisoformat(raw_date) if raw_date else None
    except ValueError:
        raise ValueError("Bitte ein gültiges Datum für den nächsten Wechsel eingeben.") from None

    return dict(values, interval_months=interval, next_replacement=due_date,
                archived=editing and form.get("archived") == "1")


@bp.route("/<int:tool_id>/spare-parts/new", methods=["GET", "POST"])
@bp.route("/<int:tool_id>/spare-parts/<int:part_id>/edit", methods=["GET", "POST"])
@login_required
def spare_part(tool_id, part_id=None):
    tool = get_tool(tool_id)
    part = ToolSparePart.query.filter_by(id=part_id, tool_id=tool.id).first_or_404() if part_id is not None else None
    values = snapshot(part, FIELDS) if part is not None else {}
    error = None
    status = 200
    version = part.version if part is not None else None

    if request.method == "POST":
        if not valid_csrf():
            abort(400, "Formular abgelaufen. Bitte neu laden.")
        if part is not None and request.form.get("version") != str(version):
            abort(409, "Das Ersatzteil wurde inzwischen geändert. Bitte neu öffnen.")
        try:
            updated = read_part(request.form, part is not None)
        except ValueError as exc:
            error, status = str(exc), 422
        else:
            tool_number = tool.tool_no
            if part is None:
                db.session.add(ToolSparePart(tool_id=tool.id, **updated))
                action, before = "spare_part_create", {}
            else:
                before = values
                for field, value in updated.items():
                    setattr(part, field, value)
                action = "spare_part_update"
                if before["archived"] != updated["archived"]:
                    action = "spare_part_archive" if updated["archived"] else "spare_part_restore"

            names = {"category": "spare_part_category", "name": "spare_part_name"}
            after = {**updated, "next_replacement": updated["next_replacement"].isoformat()
                     if updated["next_replacement"] else None}
            changes = {
                names.get(field, field): {"old": before.get(field), "new": value}
                for field, value in after.items() if not same_value(before.get(field), value)
            }
            if changes:
                if "spare_part_name" not in changes:
                    changes["spare_part_name"] = updated["name"]
                log_change("tool", tool.id, action, changes=changes, category="tool_spare_parts", entity_name=tool_number)
            try:
                db.session.commit()
            except StaleDataError:
                db.session.rollback()
                abort(409, "Das Ersatzteil wurde inzwischen geändert. Bitte neu öffnen.")
            except IntegrityError as exc:
                db.session.rollback()
                message = str(exc.orig)
                if "Werkzeug fuer Ersatzteil fehlt" in message:
                    abort(404)
                if "tool_spare_parts.tool_id, tool_spare_parts.part_no, tool_spare_parts.position" not in message:
                    raise
                error = "Diese Ersatzteilnummer ist an dieser Einbauposition bereits erfasst."
                status = 409
            else:
                flash("Ersatzteil gespeichert.", "success")
                return redirect(url_for("tools.detail", tool_id=tool_id, _anchor="ersatzteile"), code=303)
        values = {**request.form, "archived": request.form.get("archived") == "1"}

    return render_template("masterdata/tools/spare_part_form.html", tool=tool, part_id=part_id,
                           values=values, version=version, categories=CATEGORIES,
                           text_fields=TEXT_FIELDS, error=error), status
