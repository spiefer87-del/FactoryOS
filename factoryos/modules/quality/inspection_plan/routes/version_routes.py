from flask import render_template, request, redirect, url_for, abort
from flask_login import login_required, current_user
from factoryos.extensions import db
from factoryos.core.access_control import allowed
from ..models import QualityInspectionPlanVersion
from ..definitions import MODULES, STATUS_LABELS
from ..services.section_service import add_section
from ..services.revision_service import create_new_revision
from ..services.builder_service import revision_token, workflow, readiness_errors, PlanValidation
from ..services.instruments import choices, suitable
from . import bp
from ..services import edit_lock
from factoryos.modules.notifications import plan_watch
from ..visual_presets import visual_presets


def render_editor(version, errors=None, form_data=None, form_id=None, status=200):
    latest=max(version.plan.versions,key=lambda v:v.id)
    current = latest.id == version.id
    authorized = current and allowed('quality.inspect')
    watch_view = request.args.get('watch') == '1' and request.method == 'GET'
    if authorized and request.method == 'GET' and not watch_view:
        edit_lock.acquire(version)
    holder = edit_lock.active(version.plan_id) if current else None
    owns = authorized and edit_lock.mine(holder)
    can_watch = bool(authorized and holder and holder.user_id != current_user.id and plan_watch.permitted(current_user))
    waiting = can_watch and plan_watch.watching(version.plan_id, current_user.id)
    editable = owns and version.status == 'draft'
    devices = choices() if editable else {'dimension': [], 'gauge': []}
    targets={}
    for key in errors or {}:
        if form_id: targets[key]=form_id+'-'+key
        elif key.startswith('section-'):targets[key]='-'.join(key.split('-')[:2])
        elif key.startswith('characteristic-'):targets[key]=key.replace('characteristic-','measurement-')
        else:targets[key]=key
    return render_template('quality/inspection_plan/version_editor.html', version=version,
        gauges=devices['gauge'], instruments=devices['dimension'], suitable=suitable,
        modules=MODULES, visual_presets=visual_presets(), status_labels=STATUS_LABELS, editable=editable, is_current=latest.id==version.id,
        revision_token=revision_token(version), readiness=readiness_errors(version),
        errors=errors or {}, error_targets=targets, form_data=form_data or {}, form_id=form_id,
        lock_holder=holder, owns_lock=owns, can_workflow=owns,
        can_watch=can_watch, waiting=waiting, watch_view=watch_view and authorized),status


@bp.route('/<int:plan_id>/version/<int:version_id>/edit', methods=['GET','POST'])
@login_required
def quality_version_edit(plan_id,version_id):
    version=QualityInspectionPlanVersion.query.filter_by(id=version_id,plan_id=plan_id).first_or_404()
    if request.method=='POST':
        try:
            add_type=request.form.get('add_section_type')
            if add_type:
                if version.status!='draft': abort(409,'Diese Revision ist für Änderungen gesperrt.')
                if add_type not in MODULES: raise PlanValidation({'module':'Unbekanntes Prüfmodul.'})
                add_section(version,add_type)
            else:
                workflow(version,request.form.get('workflow_action'))
                db.session.commit()
            return redirect(request.url,code=303)
        except PlanValidation as error:
            db.session.rollback()
            return render_editor(version,error.errors,dict(request.form),status=422)
    return render_editor(version)


@bp.route('/<int:version_id>/new_revision',methods=['POST'])
@login_required
def quality_new_revision(version_id):
    version=QualityInspectionPlanVersion.query.get_or_404(version_id)
    if version.status not in ('released','closed'): abort(409,'Neue Revision erst nach Freigabe erstellen.')
    new_version=create_new_revision(version_id,current_user.id)
    return redirect(url_for('inspection.quality_version_edit',plan_id=new_version.plan_id,version_id=new_version.id),code=303)


@bp.post('/<int:plan_id>/edit-lock')
@login_required
def quality_edit_lock(plan_id):
    if not allowed('quality.inspect'):
        abort(403)
    action = request.form.get('action')
    if action not in ('renew', 'release'):
        abort(400)
    edit_lock.renew(plan_id, release=action == 'release')
    db.session.commit()
    if action == 'release':
        return redirect(url_for('inspection.quality_inspection_plan'), code=303)
    return '', 204


@bp.post('/<int:plan_id>/availability')
@login_required
def quality_plan_watch(plan_id):
    # This personal preference never acquires the editor lock.
    if not plan_watch.permitted(current_user):
        abort(403)
    choice = request.form.get('watch')
    if choice not in ('on', 'off'):
        abort(400)
    latest_id = plan_watch.set_watch(plan_id, current_user.id, choice == 'on')
    db.session.commit()
    return redirect(url_for('inspection.quality_version_edit', plan_id=plan_id,
                            version_id=latest_id, watch='1'), 303)
