from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import login_required
from sqlalchemy import extract, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from factoryos.core.access_control import valid_csrf
from factoryos.core.services.change_log_service import log_change, same_value, snapshot
from factoryos.extensions import db

from . import bp
from ..models import Tool, ToolSparePart
from ..queries.tool_queries import get_tool
from ..spare_parts import ANNUAL_STAMP, CATEGORIES, canonical_category


CATALOG_FILTERS = ("q", "category", "status", "year")

TEXT_FIELDS = {
    "name": ("Bezeichnung", 150, True),
    "category": ("Kategorie", 80, True),
    "part_no": ("Ersatzteilnummer", 100, True),
    "supplier": ("Lieferant", 150, False),
    "supplier_part_no": ("Lieferanten- / Bestellnummer", 100, False),
    "position": ("Einbauposition", 100, False),
    "note": ("Notiz", 1000, False),
}
FIELDS = (*TEXT_FIELDS, "interval_months", "next_replacement", "quantity_per_change", "archived")


def read_part(form, editing):
    values = {}
    for key, (label, length, required) in TEXT_FIELDS.items():
        value = form.get(key, "").strip()
        if required and not value:
            raise ValueError(f"{label} bitte ausfüllen.")
        if len(value) > length:
            raise ValueError(f"{label} darf höchstens {length} Zeichen enthalten.")
        values[key] = value

    values["category"] = canonical_category(values["category"])

    raw_quantity = form.get("quantity_per_change", "").strip()
    try:
        quantity = int(raw_quantity) if raw_quantity else None
        if quantity is not None and not 1 <= quantity <= 1_000_000:
            raise ValueError
    except ValueError:
        raise ValueError("Stück je Wechsel muss zwischen 1 und 1.000.000 liegen.") from None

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

    return dict(values, interval_months=interval, next_replacement=due_date, quantity_per_change=quantity,
                archived=editing and form.get("archived") == "1")


@bp.get("/spare-parts")
@login_required
def spare_parts_list():
    today = datetime.now(ZoneInfo("Europe/Berlin")).date()
    part = ToolSparePart
    search = request.args.get("q", "").strip()[:200]
    category = canonical_category(request.args.get("category", "")[:80])
    status = request.args.get("status", "active")
    if status not in ("active", "archived", "all"):
        status = "active"
    year = request.args.get("year", "")
    if year != "undated" and not (len(year) == 4 and year.isascii() and year.isdigit() and int(year) > 0):
        year = ""

    stored_categories = db.session.execute(select(part.category).distinct()).scalars()
    categories = sorted(set(CATEGORIES).union(stored_categories), key=str.casefold)
    date_year = extract("year", part.next_replacement)
    recorded_years = db.session.execute(select(date_year).where(part.next_replacement.is_not(None)).distinct()).scalars()
    years = sorted({str(number).zfill(4) for number in (*recorded_years, today.year, today.year + 1)})
    if year and year != "undated" and year not in years:
        years = sorted([*years, year])

    query = select(part, Tool).join(Tool, part.tool_id == Tool.id)
    if category:
        query = query.where(part.category == category)
    if status != "all":
        query = query.where(part.archived.is_(status == "archived"))
    if year == "undated":
        query = query.where(part.next_replacement.is_(None))
    elif year:
        query = query.where(date_year == int(year))
    rows = db.session.execute(query.order_by(Tool.tool_no, part.name, part.part_no, part.id)).all()
    if search:
        terms = search.casefold().split()
        rows = [(item, tool) for item, tool in rows if matches_catalog_search(item, tool, terms)]

    active = [item for item, _ in rows if not item.archived] if category == ANNUAL_STAMP else []
    return render_template(
        "masterdata/tools/spare_parts_list.html", rows=rows, categories=categories, years=years,
        filters=dict(q=search, category=category, status=status, year=year),
        annual_stamp=ANNUAL_STAMP, today=today, active_count=len(active),
        tool_count=len({item.tool_id for item in active}),
        known_quantity=sum(item.quantity_per_change or 0 for item in active),
        missing_quantity=sum(item.quantity_per_change is None for item in active),
    )


def matches_catalog_search(part, tool, terms):
    fields = (tool.tool_no, tool.external_tool_no, tool.name, part.name, part.category,
              part.part_no, part.supplier, part.supplier_part_no, part.position, part.note)
    text = " ".join(field for field in fields if field).casefold()
    return all(term in text for term in terms)


@bp.route("/<int:tool_id>/spare-parts/new", methods=["GET", "POST"])
@bp.route("/<int:tool_id>/spare-parts/<int:part_id>/edit", methods=["GET", "POST"])
@login_required
def spare_part(tool_id, part_id=None):
    tool = get_tool(tool_id)
    part = ToolSparePart.query.filter_by(id=part_id, tool_id=tool.id).first_or_404() if part_id is not None else None
    values = snapshot(part, FIELDS) if part is not None else {}
    back = url_for("tools.detail", tool_id=tool_id, _anchor="ersatzteile")
    if request.args.get("from_catalog") == "1":
        back = url_for("tools.spare_parts_list", **{
            key: request.args[key][:200] for key in CATALOG_FILTERS if key in request.args
        })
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
                return redirect(back, code=303)
        values = {**request.form, "archived": request.form.get("archived") == "1"}

    return render_template("masterdata/tools/spare_part_form.html", tool=tool, part_id=part_id,
                           values=values, version=version, categories=CATEGORIES,
                           text_fields=TEXT_FIELDS, error=error, back=back), status
