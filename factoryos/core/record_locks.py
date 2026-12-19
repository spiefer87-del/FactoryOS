"""Exclusive editor leases. SQLite serializes claims, writes, releases and watches."""
from hashlib import sha256
import json
import time
from urllib.parse import urlsplit
from uuid import uuid4

from flask import abort, current_app, flash, has_request_context, redirect, request, url_for
from flask_login import current_user
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.notifications.models import RecordLock as Lock, RecordWatch as Watch, Notice
from .access_control import allowed, can_manage_user, csrf_token, policy

TTL = 180
EDIT = {}
WRITE = {}
LABELS = {}
STRICT = {"tool_error.edit", "production.booking_calendar_setup",
          "production.delete_booking_calendar_exception"}


def register(kind, label, key, prefix, editors, actions=""):
    """An editor owns the parent row, including its subordinate actions."""
    LABELS[kind] = label
    for name in editors.split():
        EDIT[prefix + "." + name] = (kind, key)
    for name in actions.split():
        WRITE[prefix + "." + name] = (kind, key)


for table, label, key in (
    ("articles", "Artikel", "article_id"), ("tools", "Werkzeug", "tool_id"),
    ("machines", "Maschine", "machine_id"), ("customers", "Kunde", "customer_id"),
    ("materials", "Material", "material_id"),
):
    register(table, label, key, table, "edit", "delete")
    STRICT.add(table + ".edit")
    if table in ("tools", "materials"):
        register(table, label, key, table, "", "upload_documents delete_document")

register("tools", "Werkzeug", "tool_id", "tools", "spare_part")
register("orders", "Auftrag / Projekt", "order_id", "orders", "edit complete", "delete")
register("orders", "Auftrag / Projekt", "order_id", "production_deviations", "confirm")
register("orders", "Auftrag / Projekt", "project_id", "projects", "detail", "action")
register("sampling_orders", "Musterung", "sampling_id", "sampling", "edit", "complete external_followup")
register("gauge", "Messmittel", "gauge_id", "quality_gauges", "gauge_edit gauge_calibration_new",
         "gauge_update_status gauge_upload")
register("gauge_group", "Prüfmittelgruppe", "group_id", "quality_gauges", "group_form")
register("qm_dimension_reports", "Maßbericht", "report_id", "dimension_reports", "detail",
         "delete_report drawing marker preview_drawing remove_drawing remove_measurement save_measurement update_metadata")
register("setup_reports", "Einstellbericht", "report_id", "setup_reports", "detail", "context save scan")
register("article_defects", "Artikelabweichung", "entry_id", "article_defects", "edit", "delete_entry")
register("tool_errors", "Werkzeugfehler", "error_id", "tool_error", "edit",
         "delete close_route new_revision release_route return_to_draft_route start_review_route set_tool_status_route")
register("users", "Benutzer", "user_id", "admin_users", "edit_user", "delete_user")
register("roles", "Rolle", "role_id", "admin_roles", "edit_role", "delete_role_route")
register("matrix", "Berechtigungsmatrix", None, "admin_permissions", "permission_matrix")
register("calendar", "Produktionskalender", None, "production", "booking_calendar_setup",
         "delete_booking_calendar_exception")
register("time_bookings", "Buchung", "booking_id", "production", "edit_booking_time edit_booking_end_time")
register("time_bookings", "Buchung", "booking_id", "booking_review", "detail repair")
WRITE.update(EDIT)

# Each editor closes to a list. A client-supplied return URL must never decide
# where a signed release goes, especially for shared scopes (orders/projects).
OVERVIEWS = {
    "articles.edit": "articles.list",
    "tools.edit": "tools.list_tools",
    "tools.spare_part": "tools.spare_parts_list",
    "machines.edit": "machines.list_machines",
    "customers.edit": "customers.overview",
    "materials.edit": "materials.list_materials",
    "orders.edit": "orders.overview",
    "orders.complete": "orders.overview",
    "production_deviations.confirm": "orders.overview",
    "projects.detail": "projects.dashboard",
    "sampling.edit": "sampling.overview",
    "quality_gauges.gauge_edit": "quality_gauges.gauge_home",
    "quality_gauges.gauge_calibration_new": "quality_gauges.gauge_home",
    "quality_gauges.group_form": "quality_gauges.group_list",
    "dimension_reports.detail": "dimension_reports.overview",
    "setup_reports.detail": "setup_reports.overview",
    "article_defects.edit": "article_defects.overview",
    "tool_error.edit": "tool_error.list_errors",
    "admin_users.edit_user": "admin_users.list_users",
    "admin_roles.edit_role": "admin_roles.list_roles",
    "admin_permissions.permission_matrix": "admin.dashboard",
    "production.booking_calendar_setup": "production.booking_dashboard",
    "production.edit_booking_time": "booking_review.journal",
    "production.edit_booking_end_time": "booking_review.journal",
    "booking_review.detail": "booking_review.journal",
    "booking_review.repair": "booking_review.journal",
}


def overview_url(endpoint, args):
    destination = OVERVIEWS[endpoint]
    if not allowed(policy(destination, current_app.view_functions[destination])):
        return url_for("core.home")
    if destination == "setup_reports.overview":
        return url_for(destination, tool_id=args["tool_id"])
    return url_for(destination)



# Show the owner on ordinary detail pages without acquiring a lease for reading.
DETAIL = {name + ".detail": name + ".edit" for name in
          ("articles", "tools", "machines", "customers", "materials", "orders", "sampling",
           "article_defects", "tool_error")}
DETAIL["quality_gauges.gauge_detail"] = "quality_gauges.gauge_edit"
NUMBERS = {"articles":"article_no", "tools":"tool_no", "customers":"customer_no",
           "machines":"machine_no", "materials":"material_no", "gauge":"gauge_no",
           "gauge_group":"group_code", "orders":"order_no", "tool_errors":"error_no"}
PARENTS = {
    "tools.image_primary": ("tools", "tool_images", "tool_id", "image_id"),
    "article_defects.delete_photo": ("article_defects", "article_defect_photos", "defect_id", "photo_id"),
    "tool_error.update_marker": ("tool_errors", "tool_error_images", "tool_error_id", "image_id"),
    "tool_error.delete_temp_image": ("tool_errors", "tool_error_images", "tool_error_id", "image_id"),
}
INLINE = {"dimension_reports.detail", "setup_reports.detail", "projects.detail",
          "booking_review.detail", "production.booking_calendar_setup", "admin_permissions.permission_matrix"}
IMPORTS = {"machines.import_machines", "materials.import_materials", "orders.import_orders",
           "tools.import_tools", "tool_error.import_errors"}


def scope(endpoint, args):
    kind, key = WRITE[endpoint]
    return kind, args.get(key) if key else 1


def field(table, rid, column="id"):
    t = db.metadata.tables[table]
    return db.session.scalar(db.select(t.c[column]).where(t.c.id == rid))


def exists(kind, rid):
    return kind in ("calendar", "matrix") or field(kind, rid) is not None


def eligible(endpoint, args, user):
    if not user or endpoint not in EDIT or endpoint not in current_app.view_functions:
        return False
    if not allowed(policy(endpoint, current_app.view_functions[endpoint]), user):
        return False
    kind, rid = scope(endpoint, args)
    if not rid or not exists(kind, rid):
        return False
    if endpoint == "admin_users.edit_user":
        return can_manage_user(db.session.get(User, rid), user)
    if endpoint.startswith("quality_gauges."):
        return allowed("quality.view", user)
    if endpoint == "dimension_reports.detail":
        return allowed("quality.inspect", user)
    if endpoint == "setup_reports.detail":
        return (allowed("setup_reports.edit", user) and field(kind, rid, "state") == "draft"
                and field(kind, rid, "tool_id") == args["tool_id"])
    if endpoint == "tools.spare_part" and args.get("part_id"):
        return field("tool_spare_parts", args["part_id"], "tool_id") == rid
    if endpoint == "booking_review.detail":
        return any(allowed("production." + name, user) for name in
                   ("edit_booking_time", "edit_setup_time", "cancel_booking", "delete_booking"))
    if endpoint == "projects.detail":
        from factoryos.modules.projects.services.workspace_service import CLOSED, Member
        member = (field(kind, rid, "project_leader_id") == user.id
                  or db.session.get(Member, (rid, user.id)) is not None)
        manage = allowed("projects.manage", user)
        return (field(kind, rid, "is_project") and (member or allowed("projects.view_all", user))
                and (manage or (member and allowed("projects.work", user) and field(kind, rid, "status") not in CLOSED)))
    return True


def session_key():
    return sha256(csrf_token().encode()).hexdigest()


def mine(row):
    return row and row.user_id == current_user.id and row.session_key == session_key()


def reserve(key):
    # Even an absent row must serialize with another process creating its first lease.
    db.session.execute(db.update(Lock).where(Lock.kind == key[0], Lock.target == key[1])
                       .values(expires=Lock.expires).execution_options(synchronize_session=False))
    row = db.session.get(Lock, key, populate_existing=True)
    if row and row.expires <= time.time():
        release(row)
        return None
    return row


def deliver(key):
    for w in Watch.query.filter_by(kind=key[0], target=key[1]).all():
        if eligible(w.endpoint, w.args, db.session.get(User, w.user_id)):
            # Only registered editor endpoints with integer path parameters are stored.
            number = field(w.kind, w.target, NUMBERS[w.kind]) if w.kind in NUMBERS else f"#{w.target}"
            destination = json.dumps([w.endpoint, w.args], separators=(",", ":"))
            db.session.add(Notice(user_id=w.user_id, topic="record_available", target=w.target,
                event_key=uuid4().hex + ":" + destination, delivery="off",
                title=LABELS[w.kind] + " wieder verfügbar",
                body=f"{LABELS[w.kind]} {number} wurde freigegeben. Beim Öffnen wird die Verfügbarkeit erneut geprüft."))
        db.session.delete(w)
    db.session.flush()


def notice_url(item):
    endpoint, args = json.loads(item.event_key.split(":", 1)[1])
    if eligible(endpoint, args, current_user):
        return url_for(endpoint, **args)


def release(row):
    key = row.kind, row.target
    db.session.delete(row)
    db.session.flush()
    deliver(key)


def sweep():
    # The notification worker already holds the writer lock.
    for row in Lock.query.filter(Lock.expires <= int(time.time())).all():
        release(row)


def signer():
    return URLSafeSerializer(current_app.secret_key, salt="record-editor-v1")


def banner(row, endpoint, args):
    kind, rid = scope(endpoint, args)
    owner = bool(mine(row))
    request.record_readonly = not owner
    user = db.session.get(User, row.user_id) if row else None
    request.record_lock = dict(
        owner=owner, busy=bool(row), username=user.username if user else "anderer Benutzer",
        nonce=row.nonce if owner else "", retry=url_for(endpoint, **args),
        watching=bool(db.session.get(Watch, (kind, rid, current_user.id))),
        token=signer().dumps([current_user.id, endpoint, args, row.nonce if owner else None]))


def command():
    try:
        uid, endpoint, args, nonce = signer().loads(request.form.get("ticket", ""))
    except BadSignature:
        abort(400)
    if uid != current_user.id or endpoint not in EDIT:
        abort(403)
    key = scope(endpoint, args)
    op = request.form.get("op")
    row = reserve(key)
    if op in ("renew", "end"):
        if not mine(row) or row.nonce != nonce:
            db.session.rollback()
            return {"error": "Bearbeitung abgelaufen. Bitte erneut öffnen."}, 409
        if op == "renew":
            if not eligible(endpoint, args, current_user):
                release(row)
                db.session.commit()
                abort(403)
            row.expires = int(time.time()) + TTL
            db.session.commit()
            return "", 204
        release(row)
    elif op in ("watch", "cancel"):
        if not eligible(endpoint, args, current_user):
            abort(403)
        watch = db.session.get(Watch, (*key, uid))
        if op == "cancel":
            if watch:
                db.session.delete(watch)
        elif row and not mine(row):
            if not watch:
                db.session.add(Watch(kind=key[0], target=key[1], user_id=uid, endpoint=endpoint, args=args))
        else:
            flash("Die Sperre ist bereits aufgehoben. Bitte erneut öffnen.", "info")
    else:
        abort(400)
    db.session.commit()
    if op == "end":
        return redirect(overview_url(endpoint, args), 303)
    return redirect(url_for(endpoint, **args, record_view=1), 303)


def reject(message):
    db.session.rollback()
    abort(409, description=message)


def guard(key, check_token=False):
    # Parse uploaded bodies before obtaining the SQLite writer lock.
    token = None
    if check_token:
        token = request.headers.get("X-Record-Lease") or request.form.get("_lease")
    row = reserve(key)
    if row and not mine(row):
        holder = db.session.get(User, row.user_id)
        reject("In Bearbeitung durch " + (holder.username if holder else "einen anderen Benutzer")
               + ". Änderungen wurden nicht gespeichert. Bitte erneut öffnen.")
    if check_token and (token or request.endpoint in STRICT) and (not row or row.nonce != token):
        reject("Bearbeitung abgelaufen. Bitte Eingaben sichern und den Datensatz erneut öffnen.")
    return row


def before():
    ep, args = request.endpoint, request.view_args
    if not ep or request.method not in ("GET", "POST"):
        return
    if ep == "auth.logout":
        db.session.execute(db.update(Lock).where(Lock.user_id == current_user.id).values(expires=Lock.expires))
        for row in Lock.query.filter_by(user_id=current_user.id, session_key=session_key()).all():
            release(row)
        db.session.commit()
        return
    if request.method == "POST":
        if ep in ("article_defects.delete_photo", "article_defects.delete_entry") and not allowed("defects.edit"):
            abort(403)
        if ep == "tool_error.upload_temp" and request.form.get("tool_error_id"):
            rid = request.form.get("tool_error_id", type=int)
            if not rid or not exists("tool_errors", rid):
                abort(404)
            guard(("tool_errors", rid), True)
        if ep in ("tool_error.edit", "tool_error.create") and request.form.get("tool_status"):
            rid = request.form.get("tool_id", type=int)
            if rid and field("tools", rid, "tool_status") != request.form["tool_status"]:
                guard(("tools", rid))
    if request.method == "POST" and ep in PARENTS:
        kind, parent, column, param = PARENTS[ep]
        rid = field(parent, args[param], column)
        if rid:
            guard((kind, rid), True)
        return
    if request.method == "GET" and ep in DETAIL:
        editor = DETAIL[ep]
        row = db.session.get(Lock, scope(editor, args))
        if row and row.expires > time.time() and not mine(row) and eligible(editor, args, current_user):
            banner(row, editor, args)
        return
    if ep not in WRITE:
        return
    key = scope(ep, args)
    if key[1] is None:  # group_form without a group id creates a new group
        return
    if request.method == "GET":
        if ep not in EDIT or not eligible(ep, args, current_user):
            return
        row = reserve(key)
        if not row and not request.args.get("record_view") and exists(*key):
            row = Lock(kind=key[0], target=key[1], user_id=current_user.id,
                       session_key=session_key(), nonce=uuid4().hex)
            db.session.add(row)
            request.new_lease = (key, row.nonce)
        if mine(row):
            row.expires = int(time.time()) + TTL
        banner(row, ep, args)
        db.session.commit()
        return
    if ep in ("booking_review.detail", "dimension_reports.delete_report", "projects.action"):
        # Check action-specific permissions/confirmation in the handler first.
        return
    protect_editor()
    if ep in ("articles.delete", "tools.delete"):
        links = db.metadata.tables["article_tools"].c
        if ep == "tools.delete":
            for rid in db.session.scalars(db.select(links.article_id).where(links.tool_id == key[1])).all():
                guard(("articles", rid))
            errors = db.metadata.tables["tool_errors"].c
            for rid in db.session.scalars(db.select(errors.id).where(errors.tool_id == key[1])).all():
                guard(("tool_errors", rid))
        else:
            for rid in db.session.scalars(db.select(links.tool_id).where(links.article_id == key[1])).all():
                guard(("tools", rid))
    if ep == "admin_users.delete_user":
        Watch.query.filter_by(user_id=key[1]).delete(synchronize_session=False)
        for row in Lock.query.filter_by(user_id=key[1]).all():
            release(row)
    if ep == "tool_error.set_tool_status_route":
        tool = field("tool_errors", key[1], "tool_id")
        if tool:
            guard(("tools", tool))


def protect_editor():
    ep, args = request.endpoint, request.view_args
    key = scope(ep, args)
    row = guard(key, True)
    if row:
        request.saved_lease = key, row.nonce
        editor = {"qm_dimension_reports": "dimension_reports.detail",
                  "setup_reports": "setup_reports.detail"}.get(key[0], ep)
        if editor in EDIT:
            banner(row, editor, {k: v for k, v in args.items() if k not in ("point_id", "operation")})


def after(response):
    if hasattr(request, "record_lock"):
        response.headers["Cache-Control"] = "private, no-store"
    cleanup = getattr(request, "new_lease", None) if response.status_code >= 300 else None
    saved = getattr(request, "saved_lease", None)
    if saved and response.status_code in (302, 303):
        if (request.endpoint in EDIT and request.endpoint not in INLINE
                and urlsplit(response.location).path != request.path) or not exists(*saved[0]):
            cleanup = saved
    if cleanup:
        # Never commit pending application data on a failed render/validation redirect.
        db.session.rollback()
        key, nonce = cleanup
        row = reserve(key)
        if row and row.nonce == nonce:
            release(row)
        db.session.commit()
    return response


def install_record_locks(app):
    app.before_request(before)
    app.after_request(after)


@event.listens_for(Session, "before_flush")
def check_secondary_writes(session, context, instances):
    """Cover imports and changes of an article's tool links via a different editor."""
    if not has_request_context():
        return
    ep = request.endpoint
    if ep not in IMPORTS and ep not in {"articles.edit", "articles.create", "articles.delete",
                                         "orders.import_row", "tool_error.edit", "tool_error.create"}:
        return
    keys = set()
    for obj in session.new | session.dirty | session.deleted:
        table = getattr(obj, "__tablename__", None)
        if (table in LABELS and obj not in session.new and getattr(obj, "id", None)
                and (obj in session.deleted or session.is_modified(obj, include_collections=False))):
            keys.add((table, obj.id))
        if table == "articles":
            links = inspect(obj).attrs.tools.history
            keys.update(("tools", t.id) for t in (*links.added, *links.deleted) if t.id)
    if not keys:
        return
    # Stay on the flush transaction. Nested Session.flush/rollback is not allowed.
    conn = session.connection()
    table = Lock.__table__
    conn.execute(table.update().where(table.c.target == -1).values(expires=table.c.expires))
    for kind, rid in keys:
        row = conn.execute(db.select(table).where(table.c.kind == kind, table.c.target == rid,
                            table.c.expires > int(time.time()))).first()
        if row and not mine(row):
            abort(409, f"{LABELS[kind]} #{rid} ist in Bearbeitung. Bitte später erneut versuchen.")
