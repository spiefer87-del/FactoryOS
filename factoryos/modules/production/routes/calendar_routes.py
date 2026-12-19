from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from factoryos.core.auth import role_required
from factoryos.core.access_control import valid_csrf
from factoryos.extensions import db
from factoryos.modules.production.services.calendar_service import (
    WEEKDAYS,
    create_calendar_exception,
    delete_calendar_exception,
    get_calendar_exceptions,
    get_or_create_calendar_settings,
    update_calendar_settings,
    update_calendar_exception,
)

from . import bp


@bp.route("/booking/setup", methods=["GET", "POST"])
@login_required
@role_required("admin")
def booking_calendar_setup():
    settings = get_or_create_calendar_settings(commit=True)

    edit_id = None
    edit_values = None
    edit_error = None
    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "save_weekly_schedule":
                update_calendar_settings(settings, request.form)
                flash("Regelmäßige Produktionszeiten wurden gespeichert.", "success")
            elif action == "add_exception":
                create_calendar_exception(request.form, current_user.id)
                flash("Produktionsfreie Ausnahme wurde hinzugefügt.", "success")
            elif action == "update_exception":
                # The setup page already owns the shared production-calendar lease.
                # Require it for this new write action even when no lease exists.
                if not getattr(request, "saved_lease", None) or not (
                    request.form.get("_lease") or request.headers.get("X-Record-Lease")
                ):
                    abort(409, "Bitte den Produktionskalender erneut zur Bearbeitung öffnen.")
                if not valid_csrf():
                    abort(400, "Formular abgelaufen. Bitte neu laden.")
                edit_id = request.form.get("exception_id", type=int)
                update_calendar_exception(edit_id, request.form)
                flash("Kalenderausnahme wurde geändert.", "success")
                return redirect(url_for("production.booking_calendar_setup", _anchor="exception-" + str(edit_id)))
            else:
                flash("Unbekannte Kalenderaktion.", "danger")
        except ValueError as exc:
            db.session.rollback()
            if action == "update_exception":
                edit_values = dict(request.form)
                edit_values["all_day"] = request.form.get("all_day") == "yes"
                edit_error = str(exc)
            else:
                flash(str(exc), "danger")
        if edit_error is None:
            return redirect(url_for("production.booking_calendar_setup"))
        if not any(item.id == edit_id for item in get_calendar_exceptions()):
            flash(edit_error, "danger")
            return redirect(url_for("production.booking_calendar_setup", _anchor="calendar-exceptions"))

    return render_template(
        "production/booking/calendar_setup.html",
        settings=settings,
        weekdays=WEEKDAYS,
        exceptions=get_calendar_exceptions(),
        today=date.today(),
        edit_id=edit_id,
        edit_values=edit_values,
        edit_error=edit_error,
    ), 400 if edit_error else 200


@bp.route("/booking/setup/exceptions/<int:exception_id>/delete", methods=["POST"])
@login_required
@role_required("admin")
def delete_booking_calendar_exception(exception_id):
    if delete_calendar_exception(exception_id):
        flash("Kalenderausnahme wurde gelöscht.", "success")
    else:
        flash("Kalenderausnahme wurde nicht gefunden.", "danger")
    return redirect(url_for("production.booking_calendar_setup"))
