"""Personal inbox, recipient selection and voluntary Telegram pairing."""
from datetime import datetime
from io import BytesIO
import re
import secrets

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for, send_file
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from factoryos.core.access_control import valid_csrf
from factoryos.core.auth import has_permission
from factoryos.extensions import db
from factoryos.models.machine import Machine
from factoryos.models.user import User
from factoryos.modules.quality.gauges.models import Gauge
from . import service, telegram, mail, files, plan_watch
from .models import Channel, Notice, Recipient, MessageContext, MessageFile

bp = Blueprint("notifications", __name__)


@bp.post("/notifications/record-lock")
@login_required
def record_lock():
    from factoryos.core.record_locks import command
    return command()


@bp.app_context_processor
def bell():
    return dict(notification_count=lambda: service.unread(current_user))


@bp.context_processor
def context():
    state = service.monitor()
    return dict(topics=service.TOPICS, monitor=state, online=service.fresh(state))


@bp.before_request
def protect():
    if request.method == "POST" and not valid_csrf():
        abort(400, "Formular abgelaufen. Bitte neu laden.")


@bp.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.get("/notifications/count")
@login_required
def count():
    return {"count":service.unread(current_user)}


@bp.get("/notifications/")
@login_required
def index():
    mode = request.args.get("show", "open")
    if mode not in ("open", "unread", "mail", "alerts", "history"):
        mode = "open"
    page = mail.page_for(current_user, mode, request.args.get("page", 1, type=int))
    return render_template("notifications/inbox.html", page=page, mode=mode)


@bp.get("/notifications/sent")
@login_required
def outbox():
    page = mail.page_for(current_user, "sent", request.args.get("page", 1, type=int))
    return render_template("notifications/inbox.html", page=page, mode="sent")


@bp.post("/notifications/read")
@login_required
def read():
    ident = request.form.get("id")
    action = request.form.get("action", "read")
    if action not in ("open", "read", "unread"):
        abort(400)
    query = service.inbox(current_user)
    received = mail.incoming(current_user)
    mode = request.form.get("show", "open")
    if ident == "all":
        now = datetime.utcnow()
        if mode != "mail":
            query.filter_by(read_at=None, resolved_at=None).update(
                {"read_at": now}, synchronize_session=False)
        if mode != "alerts":
            received.filter_by(read_at=None).update({"read_at": now}, synchronize_session=False)
    else:
        item_id = request.form.get("id", type=int)
        if not item_id or not 1 <= item_id < 2**63:
            abort(400)
        internal = request.form.get("kind") == "mail"
        item = (received if internal else query).filter_by(id=item_id).first_or_404()
        if action == "unread" and (internal or not item.resolved_at):
            item.read_at = None
        elif not item.read_at:
            item.read_at = datetime.utcnow()
        if action == "open":
            db.session.commit()
            if internal:
                return redirect(url_for(".message", mid=item_id), 303)
            if item.topic == "record_available":
                from factoryos.core.record_locks import notice_url
                destination = notice_url(item)
                if not destination:
                    flash("Der Datensatz ist nicht mehr verfügbar oder die Berechtigung fehlt.", "warning")
                return redirect(destination or url_for(".index"), 303)
            if item.topic == plan_watch.TOPIC:
                from factoryos.modules.quality.inspection_plan.models import QualityInspectionPlanVersion as Version
                latest = Version.query.filter_by(plan_id=item.target).order_by(Version.id.desc()).first()
                if not latest:
                    flash("Dieser Prüfplan ist nicht mehr vorhanden.", "warning")
                    return redirect(url_for(".index"), 303)
                return redirect(url_for("inspection.quality_version_edit",
                                        plan_id=item.target, version_id=latest.id), 303)
            if item.topic == "gauges":
                return redirect(url_for("quality_gauges.gauge_detail", gauge_id=item.target), 303)
            return redirect(url_for("production.machine_control", machine_id=item.target), 303)
    db.session.commit()
    return redirect(url_for(".index", show=mode), 303)


def linked_order(order_id):
    if not has_permission(current_user, "orders.view"):
        abort(403)
    if not order_id or not 1 <= order_id < 2**63:
        abort(404)
    return mail.orders().filter_by(id=order_id).first_or_404()


@bp.get("/notifications/orders/<int:order_id>")
@login_required
def order_mail(order_id):
    order = linked_order(order_id)
    page = mail.page_for(current_user, "order", request.args.get("page", 1, type=int), order)
    return render_template("notifications/inbox.html", page=page, mode="order", order=order)


@bp.get("/notifications/messages/<int:mid>/files/<int:fid>")
@login_required
def download(mid, fid):
    if max(mid, fid) >= 2**63:
        abort(404)
    item = mail.personal(current_user, mid)
    ctx = MessageContext.query.filter_by(message_id=item.id).first_or_404()
    file = MessageFile.query.filter_by(id=fid, first_id=ctx.first_id).first_or_404()
    response = send_file(BytesIO(file.content), download_name=file.name, as_attachment=True,
                         mimetype="application/octet-stream", conditional=False)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@bp.get("/notifications/messages/<int:mid>")
@login_required
def message(mid):
    if mid >= 2**63:
        abort(404)
    item = mail.personal(current_user, mid)
    parent = mail.personal(current_user, item.parent_id) if item.parent_id else None
    sent = item.sender_id == current_user.id
    ctx = db.session.get(MessageContext, mid)
    names = mail.outgoing_names(current_user, ctx) if sent and ctx else [item.recipient.username]
    attachments = MessageFile.query.filter_by(first_id=ctx.first_id).order_by(MessageFile.id).all() if ctx and ctx.files else []
    order = mail.orders().filter_by(id=ctx.order_id).first() if ctx and ctx.order_id else None
    detached = ctx and ctx.order_no and not order
    reply = not sent and not detached and item.sender_id in mail.choices(current_user.id, order)
    return render_template("notifications/message.html", item=item, parent=parent, sent=sent,
                           reply=reply, names=names, attachments=attachments, order=order, context=ctx)


@bp.route("/notifications/new", methods=["GET", "POST"])
@login_required
def compose():
    uid = current_user.id
    parent = order = None
    if "reply" in request.args:
        mid = request.args.get("reply", type=int)
        if not mid or not 1 <= mid < 2**63 or "order" in request.args:
            abort(404)
        parent = mail.incoming(current_user).filter_by(id=mid).first_or_404()
        ctx = db.session.get(MessageContext, mid)
        if ctx and ctx.order_no:
            order = linked_order(ctx.order_id)
    elif "order" in request.args:
        order = linked_order(request.args.get("order", type=int))
    choices = mail.choices(uid, order)
    subject = ""
    if parent:
        subject = (parent.subject if parent.subject.startswith("AW: ") else "AW: " + parent.subject)[:120]
    subject = request.form.get("subject", subject).strip()
    body = request.form.get("body", "").replace("\r\n", "\n").strip()
    raw = request.form.getlist("recipient")
    selected = request.form.getlist("recipient", type=int)
    submission = secrets.token_hex(16)
    error = None
    if request.method == "POST":
        submission = request.form.get("submission", "")
        if not re.fullmatch("[a-f0-9]{32}", submission):
            abort(400)
        if (len(raw) != len(selected) or not 1 <= len(selected) <= 20 or
                len(set(selected)) != len(selected) or set(selected) - choices.keys() or
                (parent and selected != [parent.sender_id])):
            error = "Bitte 1 bis 20 verfügbare Personen auswählen, jede Person nur einmal."
        elif not subject or len(subject) > 120 or any(c in subject for c in "\n\r\x00"):
            error = "Bitte einen einzeiligen Betreff mit bis zu 120 Zeichen eingeben."
        elif not body or len(body) > 5000 or "\x00" in body:
            error = "Bitte eine Nachricht mit bis zu 5.000 Zeichen eingeben."
        else:
            try:
                attachments = files.parse(request.files.getlist("attachments"))
            except ValueError as exc:
                error = str(exc)
            else:
                error = mail.send(uid, selected, subject, body, submission, parent, order, attachments)
                if not error:
                    flash("Nachricht gesendet.", "success")
                    return redirect(url_for(".outbox"), 303)
        if any(f.filename for f in request.files.getlist("attachments")):
            error += " Bitte die Anhänge erneut auswählen."
    return render_template("notifications/compose.html", choices=choices, selected=selected[:20],
                           parent=parent, subject=subject, body=body, submission=submission,
                           order=order, error=error), 400 if error else 200


@bp.route("/notifications/recipients", methods=["GET","POST"])
@bp.route("/admin/notifications", methods=["GET","POST"])
@login_required
def recipients():
    source = request.form if request.method=="POST" else request.args
    topic = source.get("topic","gauges")
    if topic not in service.TOPICS:
        abort(400)
    target = source.get("target",0,type=int)
    if "target" in source and (target<0 or str(target)!=source["target"]):
        abort(400)
    if topic=="gauges":
        choices = {g.id:f"{g.gauge_no} · {g.name}" for g in Gauge.query.order_by(Gauge.gauge_no)}
    else:
        choices = {m.id:m.machine_no for m in Machine.query.order_by(Machine.machine_no)}
    if target and target not in choices:
        abort(404)
    if request.method=="POST":
        raw = source.getlist("user_id")
        # A blank hidden value explicitly permits clearing the last checkbox.
        ids = [value for value in raw if value != ""]
        revision = source.get("revision",type=int)
        if ("target" not in source or not raw or
                any(not re.fullmatch(r"[1-9][0-9]{0,9}", value) or int(value)>2147483647 for value in ids)
                or revision is None or not 0 <= revision <= 2147483647):
            abort(400)
        if not service.set_recipients(topic, target, [int(value) for value in ids], revision):
            flash("Zuordnung nicht gespeichert. Bitte Berechtigung und aktuellen Stand prüfen.", "danger")
        else:
            flash("Zuständigkeit gespeichert.", "success")
        return redirect(url_for(".recipients",topic=topic,target=target),303)
    people = {u.id:u.username for u in service.users() if service.eligible(u,topic)}
    rules = {rule.target:rule for rule in Recipient.query.filter_by(topic=topic)}
    groups = {key: members for (area,key), members in service.assignments().items() if area == topic}
    selected = groups.get(target, set())
    names = {key: [people.get(uid, "Nicht mehr berechtigt") for uid in sorted(members)]
             for key, members in groups.items()}
    return render_template("notifications/recipients.html", topic=topic, target=target,
        choices=choices, users=people, names=names, selected=selected, invalid=selected-people.keys(),
        rule=rules.get(target), default_valid=bool(groups.get(0,set()) & people.keys()))


@bp.route("/notifications/telegram", methods=["GET","POST"])
@login_required
def channel():
    state = service.monitor()
    ready = service.fresh(state) and state.telegram_status=="ready"
    link = db.session.get(Channel,current_user.id)
    available = [t for t in service.TOPICS if service.eligible(current_user,t)]
    if request.method=="POST":
        action = request.form.get("action")
        prefs = {key:key in available and request.form.get(key)=="1" for key in service.TOPICS}
        if action=="unlink":
            telegram.unlink(current_user.id)
            db.session.commit()
            flash("Telegram-Verbindung getrennt.", "success")
        elif not any(prefs.values()):
            flash("Bitte mindestens einen Bereich auswählen.", "danger")
        elif action=="pair" and ready and not link:
            try:
                success = telegram.pair(current_user.id, request.form.get("code",""), **prefs)
            except IntegrityError:
                db.session.rollback()
                success = False
            if not success:
                db.session.rollback()
                flash("Code ungültig oder abgelaufen. Im privaten Chat erneut /start senden.", "danger")
            else:
                flash("Telegram für neue Meldungen aktiviert.", "success")
        elif action=="save" and link:
            for topic, value in prefs.items():
                setattr(link,topic,value)
                if not value:
                    telegram.unlink(current_user.id,[topic],remove=False)
            db.session.commit()
            flash("Telegram-Einstellungen gespeichert.", "success")
        else:
            abort(400)
        return redirect(url_for(".channel"),303)
    return render_template("notifications/telegram.html", link=link, ready=ready, available=available)
