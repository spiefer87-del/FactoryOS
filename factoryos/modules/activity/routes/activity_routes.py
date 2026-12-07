from flask import render_template, request
from flask_login import login_required

from .import bp
from factoryos.core.queries.activity_queries import activity_feed
from factoryos.modules.projects.services.workspace_service import berlin


@bp.route("/")
@login_required
def list():
    actor_value = request.args.get('actor', '')
    actor = None
    if actor_value == 'system':
        actor = actor_value
    elif actor_value.isascii() and actor_value.isdecimal() and len(actor_value) <= 19:
        number = int(actor_value)
        if 0 < number < 2**63:
            actor = number
    search = request.args.get('q', '').strip()[:200]
    entries, activity_types, activity_limit, authors, has_unassigned = activity_feed(
        request.args.get('type'), request.args.get('limit', '50'), actor, search
    )
    return render_template(
        "activity/list.html",
        activity_entries=entries, activity_types=activity_types, activity_limit=activity_limit,
        activity_authors=authors, activity_actor=actor, activity_has_unassigned=has_unassigned,
        activity_search=search, activity_time=berlin
    )
