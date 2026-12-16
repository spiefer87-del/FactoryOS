"""Private mail and paginated inbox. Only list fields are selected for previews."""
from datetime import datetime
import hashlib
import json
import secrets

from sqlalchemy import literal, func, or_
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import selectinload

from factoryos.core.auth import has_permission
from factoryos.extensions import db
from factoryos.models.user import User
from factoryos.modules.admin.roles.models import Role
from factoryos.modules.orders.models import Order
from .models import Message, MessageContext, MessageFile, Notice
from .service import inbox, visible_mail


def contacts(uid):
    return User.query.outerjoin(User.role).filter(
        User.active.is_(True), User.id != uid,
        or_(User.role_id.is_(None), Role.active.is_(True))
    ).order_by(func.lower(User.username), User.id)


def choices(uid, order):
    people = contacts(uid)
    if order:
        people = people.options(selectinload(User.role).selectinload(Role.permissions))
        return {u.id: u.username for u in people if has_permission(u, "orders.view")}
    return dict(people.with_entities(User.id, User.username).all())


def orders():
    return Order.query.filter(Order.is_project.isnot(True), ~Order.sampling.has())


def incoming(user):
    return visible_mail(user).filter_by(recipient_id=user.id)


def personal(user, mid):
    return visible_mail(user).filter(Message.id == mid, or_(
        Message.recipient_id == user.id, Message.sender_id == user.id
    )).first_or_404()


def outgoing_names(user, context):
    return [u.username for u in User.query.join(Message, Message.recipient_id == User.id)
            .join(MessageContext, MessageContext.message_id == Message.id)
            .filter(MessageContext.first_id == context.first_id, Message.sender_id == user.id)
            .order_by(User.username)]


def page_for(user, mode, page, order=None):
    # Apply visibility rules before merging and paging. The two tables can share IDs.
    ctx = MessageContext
    sent = mode == "sent"
    outgoing = Message.sender_id == user.id
    peer = db.case((outgoing, Message.recipient_id), else_=Message.sender_id) if order else (
        Message.recipient_id if sent else Message.sender_id)
    mail = visible_mail(user).join(User, User.id == peer).outerjoin(ctx, ctx.message_id == Message.id)
    first_copy = or_(ctx.first_id.is_(None), ctx.first_id == Message.id)
    if order:
        mail = mail.filter(ctx.order_id == order.id, or_(
            Message.recipient_id == user.id, db.and_(outgoing, first_copy)))
    else:
        mail = mail.filter(outgoing, first_copy) if sent else mail.filter(Message.recipient_id == user.id)
    mail = mail.with_entities(
        Message.id.label("id"), literal("mail").label("kind"), Message.created_at.label("created_at"),
        Message.subject.label("title"), func.substr(Message.body, 1, 161).label("body"),
        User.username.label("peer"), Message.read_at.label("read_at"),
        literal(None).label("resolved_at"), literal(None).label("delivery"),
        outgoing.label("outgoing"), ctx.recipients.label("recipients"),
        ctx.files.label("files"), ctx.order_no.label("order_no")
    )
    alerts = inbox(user).with_entities(
        Notice.id.label("id"), Notice.topic.label("kind"), Notice.created_at.label("created_at"),
        Notice.title.label("title"), Notice.body.label("body"), literal(None).label("peer"),
        Notice.read_at.label("read_at"), Notice.resolved_at.label("resolved_at"),
        Notice.delivery.label("delivery"), literal(False).label("outgoing"),
        literal(None).label("recipients"), literal(None).label("files"), literal(None).label("order_no")
    )
    if mode == "history":
        query = alerts.filter(Notice.resolved_at.isnot(None))
    elif sent or mode == "mail" or order:
        query = mail
    else:
        alerts = alerts.filter(Notice.resolved_at.is_(None))
        if mode == "unread":
            alerts = alerts.filter(Notice.read_at.is_(None))
            mail = mail.filter(Message.read_at.is_(None))
        query = alerts if mode == "alerts" else alerts.union_all(mail)
    return query.order_by(db.desc("created_at"), db.desc("id"), "kind").paginate(
        page=max(1, min(page, 1000000000)), per_page=20, error_out=False)


def send(uid, recipients, subject, body, submission, parent, order, files):
    # All copies, their attachments and the read receipt on a reply commit together.
    fingerprint = hashlib.sha256(json.dumps([
        sorted(recipients), subject, body, parent.id if parent else None, order.id if order else None,
        [(name, hashlib.sha256(data).hexdigest()) for name, data in files]
    ]).encode()).hexdigest()
    order_id = order.id if order else None
    now = datetime.utcnow()
    common = dict(sender_id=uid, subject=subject, body=body, created_at=now,
                  parent_id=parent.id if parent else None)
    stmt = insert(Message).values(
        **common, recipient_id=recipients[0], submission=submission
    ).on_conflict_do_nothing(index_elements=["sender_id", "submission"])
    if not db.session.execute(stmt).rowcount:
        previous = Message.query.filter_by(sender_id=uid, submission=submission).one()
        ctx = db.session.get(MessageContext, previous.id)
        same = ctx and ctx.fingerprint == fingerprint
        db.session.rollback()
        return None if same else "Dieses Formular wurde bereits verwendet. Bitte öffne eine neue Nachricht."
    first = Message.query.filter_by(sender_id=uid, submission=submission).one()
    # Check again under SQLite's write lock after potentially slow PDF processing.
    db.session.expire_all()
    if order and (not has_permission(db.session.get(User, uid), "orders.view") or
                  not orders().filter_by(id=order_id).first()):
        db.session.rollback()
        return "Der Auftrag ist nicht mehr verfügbar."
    if set(recipients) - choices(uid, order).keys():
        db.session.rollback()
        return "Mindestens ein Empfänger ist nicht mehr verfügbar."
    copies = [first]
    for recipient in recipients[1:]:
        item = Message(**common, recipient_id=recipient, submission=secrets.token_hex(16))
        db.session.add(item)
        copies.append(item)
    db.session.flush()
    for item in copies:
        db.session.add(MessageContext(
            message_id=item.id, first_id=first.id, recipients=len(copies), files=len(files),
            order_id=order.id if order else None, order_no=order.order_no if order else None,
            fingerprint=fingerprint))
    for name, data in files:
        db.session.add(MessageFile(first_id=first.id, name=name, size=len(data), content=data))
    if parent and not parent.read_at:
        parent.read_at = now
    db.session.commit()
    return None
