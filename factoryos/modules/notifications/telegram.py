"""Private, opt-in Telegram delivery. The web process needs no bot token."""
from datetime import datetime, timedelta
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import secrets
from time import monotonic

from sqlalchemy.dialects.sqlite import insert
from factoryos.extensions import db
from factoryos.models.user import User
from .models import Channel, Notice, Pairing
from .service import eligible, monitor

TOKEN_PATH = Path.home() / ".config" / "factoryos" / "telegram.token"
PENDING = ("pending", "retry", "sending")


def token():
    if not TOKEN_PATH.exists():
        return None
    if TOKEN_PATH.is_symlink() or TOKEN_PATH.stat().st_mode & 0o077:
        raise ValueError("Token-Datei prüfen")
    value = TOKEN_PATH.read_text().strip()
    if not re.fullmatch(r"[0-9]{5,20}:[A-Za-z0-9_-]{20,128}", value):
        raise ValueError("Token-Format prüfen")
    return value


class DeliveryError(Exception):
    def __init__(self, status=0, delay=0):
        self.status, self.delay = status, delay


def client(secret):
    def call(method, **params):
        conn = HTTPSConnection("api.telegram.org", timeout=6)
        try:
            conn.request("POST", "/bot" + secret + "/" + method, json.dumps(params),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = json.loads(response.read(2_000_000))
            if not data.get("ok"):
                raise DeliveryError(response.status, int(data.get("parameters", {}).get("retry_after", 0)))
            return data["result"]
        except DeliveryError:
            raise
        except Exception:
            # Raw network errors can contain bot credentials.
            raise DeliveryError() from None
        finally:
            conn.close()
    return call


def unlink(uid, topics=("gauges", "faults"), remove=True):
    Notice.query.filter(Notice.user_id==uid, Notice.topic.in_(topics),
                        Notice.delivery.in_(PENDING)).update({"delivery":"cancelled"})
    if remove:
        Channel.query.filter_by(user_id=uid).delete()


def pair(uid, code, gauges, faults):
    now = datetime.utcnow()
    digest = sha256(code.strip().upper().encode()).hexdigest()
    pending = Pairing.query.filter(Pairing.digest==digest, Pairing.expires_at>now).first()
    if not pending or db.session.get(Channel, uid) or not monitor() or not monitor().bot_id:
        return False
    chat = pending.chat_id
    if not Pairing.query.filter_by(digest=digest).delete():
        return False
    db.session.add(Channel(user_id=uid, bot_id=monitor().bot_id, chat_id=chat,
                           gauges=gauges, faults=faults))
    db.session.commit()
    return True


def receive(call):
    state = monitor()
    me = call("getMe")
    if state.bot_id != me["id"]:
        Pairing.query.delete()
        Channel.query.delete()
        Notice.query.filter(Notice.delivery.in_(PENDING)).update({"delivery":"cancelled"})
        state.bot_id, state.cursor = me["id"], None
    state.bot_name = me["username"]
    Pairing.query.filter(Pairing.expires_at <= datetime.utcnow()).delete()
    db.session.commit()
    params = dict(timeout=1, limit=20, allowed_updates=["message"])
    if state.cursor is not None:
        params["offset"] = state.cursor
    for update in call("getUpdates", **params):
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        cid = chat.get("id")
        command = (message.get("text") or "").strip()
        reply = None
        if chat.get("type") == "private" and cid and cid == message.get("from", {}).get("id"):
            if command == "/stop":
                Pairing.query.filter_by(chat_id=cid).delete()
                link = Channel.query.filter_by(chat_id=cid).first()
                if link:
                    unlink(link.user_id)
                reply = "FactoryOS · Telegram-Versand beendet."
            elif command == "/start":
                if Channel.query.filter_by(chat_id=cid).first():
                    reply = "Bereits verbunden. Mit /stop trennst du die Verbindung."
                else:
                    code = secrets.token_hex(8).upper()
                    values = dict(digest=sha256(code.encode()).hexdigest(),
                                  expires_at=datetime.utcnow()+timedelta(minutes=10))
                    db.session.execute(insert(Pairing).values(chat_id=cid, **values)
                                       .on_conflict_do_update(index_elements=["chat_id"], set_=values))
                    reply = ("FactoryOS · Diesen Code innerhalb von 10 Minuten unter Benachrichtigungen → "
                             "Telegram eingeben. Nicht weitergeben.\n\n" + code)
        state.cursor = update["update_id"] + 1
        db.session.commit()
        if reply:
            try:
                call("sendMessage", chat_id=cid, text=reply)
            except DeliveryError as exc:
                if exc.status != 403:
                    raise


def dispatch(call, seconds=25):
    deadline = monotonic() + seconds
    now = datetime.utcnow()
    ids = db.session.scalars(db.select(Notice.id).where(
        Notice.delivery.in_(PENDING), Notice.resolved_at.is_(None),
        db.or_(Notice.retry_at.is_(None), Notice.retry_at<=now)
    ).order_by(Notice.id).limit(30)).all()
    for ident in ids:
        if monotonic() >= deadline:
            return
        claim = db.session.execute(db.update(Notice).where(
            Notice.id==ident, Notice.delivery.in_(PENDING), Notice.resolved_at.is_(None),
            db.or_(Notice.retry_at.is_(None), Notice.retry_at<=now)
        ).values(delivery="sending", retry_at=now+timedelta(minutes=5), attempts=Notice.attempts+1)
            .execution_options(synchronize_session=False))
        db.session.commit()
        if not claim.rowcount:
            continue
        item = db.session.get(Notice, ident)
        link = db.session.get(Channel, item.user_id)
        if (item.delivery!="sending" or item.resolved_at or not link or link.bot_id!=monitor().bot_id
                or not eligible(db.session.get(User,item.user_id),item.topic) or not getattr(link,item.topic)):
            if item.delivery=="sending":
                item.delivery="cancelled"
            db.session.commit()
            continue
        try:
            call("sendMessage", chat_id=link.chat_id,
                 text="FactoryOS · " + item.title + "\nDetails unter Benachrichtigungen in der App.")
        except DeliveryError as exc:
            if exc.status in (400,403) or item.attempts >= 5:
                item.delivery = "failed"
            else:
                item.delivery = "retry"
                item.retry_at = datetime.utcnow() + timedelta(seconds=max(60*2**(item.attempts-1), exc.delay))
            db.session.commit()
            if exc.status in (401,429):
                raise
        else:
            item.delivery = "sent"
            db.session.commit()


def run_telegram():
    try:
        secret = token()
        if secret:
            call = client(secret)
            receive(call)
            dispatch(call)
        else:
            Pairing.query.delete()
            Notice.query.filter(Notice.delivery.in_(PENDING)).update({"delivery":"cancelled"})
        monitor().telegram_status = "ready" if secret else "off"
    except Exception:
        db.session.rollback()
        monitor().telegram_status = "error"
    db.session.commit()
