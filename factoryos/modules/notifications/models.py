"""Private inbox, dispatch rules and optional Telegram pairing."""
from datetime import datetime
from factoryos.extensions import db


class Recipient(db.Model):
    __tablename__ = "notification_recipient"
    topic = db.Column(db.String(20), primary_key=True)
    target = db.Column(db.Integer, primary_key=True)  # 0 = default for this topic
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    revision = db.Column(db.Integer, nullable=False, default=1)


class Notice(db.Model):
    __tablename__ = "notification"
    __table_args__ = (
        db.Index("ix_notice_inbox", "user_id", "resolved_at", "read_at"),
        db.Index("ix_notice_dispatch", "delivery", "retry_at"),
        db.UniqueConstraint("user_id", "event_key"),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    topic = db.Column(db.String(20), nullable=False)
    target = db.Column(db.Integer, nullable=False)
    event_key = db.Column(db.String(140), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    body = db.Column(db.String(400), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    read_at = db.Column(db.DateTime)
    resolved_at = db.Column(db.DateTime)
    delivery = db.Column(db.String(20), nullable=False, default="off")
    attempts = db.Column(db.Integer, default=0, nullable=False)
    retry_at = db.Column(db.DateTime)


class Channel(db.Model):
    __tablename__ = "notification_channel"
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)
    chat_id = db.Column(db.BigInteger, nullable=False, unique=True)
    bot_id = db.Column(db.BigInteger, nullable=False)
    gauges = db.Column(db.Boolean, nullable=False, default=True)
    faults = db.Column(db.Boolean, nullable=False, default=True)


class Pairing(db.Model):
    __tablename__ = "notification_pairing"
    chat_id = db.Column(db.BigInteger, primary_key=True)
    digest = db.Column(db.String(64), nullable=False, unique=True)
    expires_at = db.Column(db.DateTime, nullable=False)


class Monitor(db.Model):
    __tablename__ = "notification_monitor"
    id = db.Column(db.Integer, primary_key=True)
    last_scan = db.Column(db.DateTime)
    bot_id = db.Column(db.BigInteger)
    bot_name = db.Column(db.String(64))
    cursor = db.Column(db.BigInteger)
    telegram_status = db.Column(db.String(16), nullable=False, default="off")


TABLES = (Recipient, Notice, Channel, Pairing, Monitor)
