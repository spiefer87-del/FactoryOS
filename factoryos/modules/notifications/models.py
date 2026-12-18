"""Private inbox, dispatch rules and optional Telegram pairing."""
from datetime import datetime
from factoryos.extensions import db


class Recipient(db.Model):
    __tablename__ = "notification_recipient"
    topic = db.Column(db.String(20), primary_key=True)
    target = db.Column(db.Integer, primary_key=True)  # 0 = default for this topic
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    revision = db.Column(db.Integer, nullable=False, default=1)


class AdditionalRecipient(db.Model):
    """The first member stays in the existing rule for lossless 1.7 upgrades."""
    __tablename__ = "notification_additional_recipient"
    __table_args__ = (
        db.ForeignKeyConstraint(["topic", "target"],
                                ["notification_recipient.topic", "notification_recipient.target"]),
    )
    topic = db.Column(db.String(20), primary_key=True)
    target = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), primary_key=True)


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


class Message(db.Model):
    """Private one-to-one mail. Kept separate from monitored events and Telegram."""
    __tablename__ = "internal_message"
    __table_args__ = (
        db.Index("ix_mail_in", "recipient_id", "created_at"),
        db.Index("ix_mail_unread", "recipient_id", "read_at"),
        db.Index("ix_mail_sent", "sender_id", "created_at"),
        db.UniqueConstraint("sender_id", "submission"),
        db.CheckConstraint("sender_id <> recipient_id"),
    )
    id = db.Column(db.Integer, primary_key=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])
    parent_id = db.Column(db.Integer, db.ForeignKey("internal_message.id"))
    submission = db.Column(db.String(32), nullable=False)
    subject = db.Column(db.String(120), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    read_at = db.Column(db.DateTime)


class MessageContext(db.Model):
    """One private copy per recipient. Only the first copy appears in Sent."""
    __tablename__ = "internal_message_context"
    message_id = db.Column(db.Integer, db.ForeignKey("internal_message.id"), primary_key=True)
    first_id = db.Column(db.Integer, db.ForeignKey("internal_message.id"), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id", ondelete="SET NULL"), index=True)
    order_no = db.Column(db.String(50))
    recipients = db.Column(db.Integer, nullable=False)
    files = db.Column(db.Integer, nullable=False)
    fingerprint = db.Column(db.String(64), nullable=False)


class MessageFile(db.Model):
    """One private attachment per dispatch, never hosted in the static directory."""
    __tablename__ = "internal_message_file"
    id = db.Column(db.Integer, primary_key=True)
    first_id = db.Column(db.Integer, db.ForeignKey("internal_message.id"), nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    content = db.deferred(db.Column(db.LargeBinary, nullable=False))


class PlanWatch(db.Model):
    """One pending request per person and inspection plan."""
    __tablename__ = "notification_plan_watch"
    plan_id = db.Column(db.Integer, db.ForeignKey("qm_plans.id", ondelete="CASCADE"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    request_id = db.Column(db.String(32), nullable=False)


class RecordLock(db.Model):
    __tablename__ = "record_edit_lock"
    kind = db.Column(db.String(48), primary_key=True)
    target = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    session_key = db.Column(db.String(64), nullable=False)
    nonce = db.Column(db.String(32), nullable=False)
    expires = db.Column(db.Integer, nullable=False, index=True)


class RecordWatch(db.Model):
    __tablename__ = "notification_record_watch"
    kind = db.Column(db.String(48), primary_key=True)
    target = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, primary_key=True)
    endpoint = db.Column(db.String(96), nullable=False)
    args = db.Column(db.JSON, nullable=False)


TABLES = (RecordLock, RecordWatch, PlanWatch, Recipient, AdditionalRecipient, Notice, Channel, Pairing, Monitor, Message, MessageContext, MessageFile)
