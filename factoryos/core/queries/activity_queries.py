"""Chronological activity feed using each area's original records."""
from datetime import datetime

from sqlalchemy import inspect, or_
from sqlalchemy.orm import joinedload

from factoryos.extensions import db
from factoryos.core.models.change_log import ChangeLog
from factoryos.core.services.activity_presenter import present_change_logs
from factoryos.models.user import User
from factoryos.modules.orders.models import Order
from factoryos.modules.projects.workspace_models import Audit, Member
from factoryos.modules.projects.services.workspace_service import permitted, mine_clause
from factoryos.modules.projects.services.activity_service import present_audits
from .supplemental_activity import supplemental_activity
from factoryos.core.auth import has_permission
from flask_login import current_user

ENTITY_LABELS = {
    'project': 'Projekte', 'article': 'Artikel', 'tool': 'Werkzeuge',
    'machine': 'Maschinen', 'material': 'Materialien', 'tool_error': 'Fehlermeldungen',
    'order': 'Aufträge', 'sampling': 'Musterungen', 'customer': 'Kunden',
    'masterbatch': 'Masterbatches', 'qm_plan': 'Prüfpläne', 'dimension_report': 'Maßberichte',
    'inventory':'Lagerjournal','gauge':'Messmittel','gauge_group':'Prüfmittelgruppen','role':'Rollen und Berechtigungen',
    'user':'Benutzer','calendar':'Produktionskalender',
}
LIMITS = ('5', '15', '25', '50', 'all')


def matches_text(entry, terms):
    author = entry.user.username if entry.user else 'System'
    parts = [getattr(entry, 'entity_label', 'Projekt'), entry.entity_name, entry.action_label,
             author, getattr(entry, 'actor_label', None), entry.when]
    for line in entry.lines:
        parts.extend((line['label'], line.get('old'), line['value']))
    text = ' '.join(' '.join(str(part).split()) for part in parts if part is not None).casefold()
    return all(term in text for term in terms)


def activity_feed(entity_type=None, limit='50', actor=None, search=''):
    limit = limit if limit in LIMITS else '50'
    count = None if limit == 'all' else int(limit)
    terms = search.casefold().split()
    source_limit = None if terms else count
    visible_projects = None
    inspector = inspect(db.engine)
    if permitted('view') and inspector.has_table(Audit.__tablename__) and inspector.has_table(Member.__tablename__):
        visible_projects = Order.query.filter(Order.is_project.is_(True))
        if not permitted('view_all'):
            visible_projects = visible_projects.filter(mine_clause())
    visible_ids = db.select(visible_projects.subquery().c.id) if visible_projects is not None else None

    ordinary = ChangeLog.query.options(joinedload(ChangeLog.user))
    if not has_permission(current_user,'quality.view'):
        ordinary=ordinary.filter(~ChangeLog.entity_type.in_(('gauge','gauge_group','qm_plan','dimension_report')))
    if not has_permission(current_user,'inventory.view'):
        ordinary=ordinary.filter(ChangeLog.entity_type!='inventory')
    if not has_permission(current_user, 'tools.view'):
        ordinary = ordinary.filter(or_(ChangeLog.category.is_(None), ChangeLog.category != 'tool_spare_parts'))
    # Respect project visibility if a previous extension wrote generic project logs.
    if visible_ids is None:
        ordinary = ordinary.filter(ChangeLog.entity_type != 'project')
    else:
        ordinary = ordinary.filter(or_(ChangeLog.entity_type != 'project', ChangeLog.entity_id.in_(visible_ids)))
    available = [row[0] for row in ordinary.with_entities(ChangeLog.entity_type).distinct().all()]
    actors = {row[0] for row in ordinary.with_entities(ChangeLog.user_id).distinct()}
    if actor == 'system':
        ordinary = ordinary.filter(ChangeLog.user_id.is_(None))
    elif actor is not None:
        ordinary = ordinary.filter(ChangeLog.user_id == actor)
    if visible_ids is not None:
        available.append('project')
    if entity_type:
        ordinary = ordinary.filter(ChangeLog.entity_type == entity_type)
    ordinary = ordinary.order_by(ChangeLog.created_at.desc(), ChangeLog.id.desc())
    logs = ordinary.limit(source_limit).all() if source_limit else ordinary.all()

    if visible_ids is not None:
        project_query = Audit.query.filter(Audit.project_id.in_(visible_ids))
        actors.update(row[0] for row in project_query.with_entities(Audit.user_id).distinct())
        if not entity_type or entity_type == 'project':
            if actor == 'system':
                project_query = project_query.filter(Audit.user_id.is_(None))
            elif actor is not None:
                project_query = project_query.filter(Audit.user_id == actor)
            project_query = project_query.order_by(Audit.created_at.desc(), Audit.id.desc())
            project_rows = project_query.limit(source_limit).all() if source_limit else project_query.all()
            logs.extend(present_audits(project_rows))
    extra, types, extra_actors = supplemental_activity(entity_type, source_limit, inspector, actor)
    actors.update(extra_actors)
    logs.extend(extra);available.extend(types)
    logs.sort(key=lambda row: (row.created_at or datetime.min, row.entity_type, getattr(row,'source',''), row.id), reverse=True)
    if terms:
        matched = []
        # Match the displayed descriptions, never raw audit JSON or hidden fields.
        for offset in range(0, len(logs), 200):
            batch = present_change_logs(logs[offset:offset + 200])
            matched.extend(entry for entry in batch if matches_text(entry, terms))
            if count and len(matched) >= count:
                break
        logs = matched
    logs = logs[:count] if terms else present_change_logs(logs[:count])
    authors = User.query.filter(User.id.in_(actors - {None})).all() if actors - {None} else []
    authors.sort(key=lambda user: (user.username.casefold(), user.id))
    types = {key: ENTITY_LABELS.get(key, key.replace('_', ' ').capitalize()) for key in sorted(set(available))}
    return logs, types, limit, authors, None in actors
