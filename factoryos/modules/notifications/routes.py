"""Personal inbox, recipient selection and voluntary Telegram pairing."""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from factoryos.core.access_control import valid_csrf, allowed
from factoryos.extensions import db
from factoryos.models.machine import Machine
from factoryos.models.user import User
from factoryos.modules.quality.gauges.models import Gauge
from . import service, telegram
from .models import Channel, Notice, Recipient

bp = Blueprint("notifications", __name__, url_prefix="/notifications")


def manage(topic):
    if topic == "gauges":
        return allowed("quality.view") and allowed("quality.inspect")
    return topic == "faults" and allowed("ADMIN")


@bp.app_context_processor
def bell():
    return dict(notification_count=lambda: service.unread(current_user))


@bp.context_processor
def context():
    state = service.monitor()
    return dict(topics=service.TOPICS, monitor=state, online=service.fresh(state),
                managers=[k for k in service.TOPICS if manage(k)])


@bp.before_request
def protect():
    if request.method == "POST" and not valid_csrf():
        abort(400, "Formular abgelaufen. Bitte neu laden.")


@bp.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


@bp.get("/count")
@login_required
def count():
    return {"count":service.unread(current_user)}


@bp.get("/")
@login_required
def index():
    mode = request.args.get("show","open")
    if mode not in ("open","unread","history"):
        mode = "open"
    query = service.inbox(current_user)
    if mode=="history":
        query = query.filter(Notice.resolved_at.isnot(None))
    else:
        query = query.filter_by(resolved_at=None)
        if mode=="unread":
            query = query.filter_by(read_at=None)
    page = query.order_by(Notice.created_at.desc(), Notice.id.desc()).paginate(
        page=max(1,request.args.get("page",1,type=int)), per_page=20, error_out=False)
    return render_template("notifications/inbox.html", page=page, mode=mode,
        default_missing=manage("gauges") and not default_valid("gauges"))


@bp.post("/read")
@login_required
def read():
    ident = request.form.get("id")
    query = service.inbox(current_user)
    if ident=="all":
        query.filter_by(read_at=None,resolved_at=None).update({"read_at":datetime.utcnow()},
                                                            synchronize_session=False)
    else:
        item_id = request.form.get("id",type=int)
        if not item_id or not 1 <= item_id < 2**63:
            abort(400)
        item = query.filter_by(id=item_id).first_or_404()
        if request.form.get("action")=="unread" and not item.resolved_at:
            item.read_at = None
        elif not item.read_at:
            item.read_at = datetime.utcnow()
        if request.form.get("action")=="open":
            db.session.commit()
            if item.topic=="gauges":
                return redirect(url_for("quality_gauges.gauge_detail",gauge_id=item.target),303)
            return redirect(url_for("production.machine_control",machine_id=item.target),303)
    db.session.commit()
    return redirect(url_for(".index",show=request.form.get("show","open")),303)


def default_valid(topic):
    rule = db.session.get(Recipient,(topic,0))
    return rule and rule.user_id and service.eligible(db.session.get(User,rule.user_id),topic)


@bp.route("/recipients", methods=["GET","POST"])
@login_required
def recipients():
    source = request.form if request.method=="POST" else request.args
    topic = source.get("topic","gauges")
    if not manage(topic):
        abort(403)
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
        uid = source.get("user_id",type=int)
        revision = source.get("revision",type=int)
        if ("target" not in source or "user_id" not in source or (source["user_id"] and (not uid or not 1<=uid<=2147483647))
                or revision is None or not 0 <= revision <= 2147483647):
            abort(400)
        if not service.set_recipient(topic,target,uid,revision):
            flash("Zuordnung nicht gespeichert. Bitte Berechtigung und aktuellen Stand prüfen.", "danger")
        else:
            flash("Zuständigkeit gespeichert.", "success")
        return redirect(url_for(".recipients",topic=topic,target=target),303)
    people = {u.id:u.username for u in service.users() if service.eligible(u,topic)}
    rules = {rule.target:rule for rule in Recipient.query.filter_by(topic=topic)}
    return render_template("notifications/recipients.html", topic=topic, target=target,
        choices=choices, users=people, rules=rules, rule=rules.get(target), default_valid=default_valid(topic))


@bp.route("/telegram", methods=["GET","POST"])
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
