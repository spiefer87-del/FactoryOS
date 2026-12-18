"""Drawing snippet editor: isolated memory database and generated test image."""
import runpy
import tempfile
from pathlib import Path
from PIL import Image
from flask import g
from sqlalchemy import text
fixture = runpy.run_path(str(Path(__file__).with_name('test_sampling_orders.py')))
app = fixture['app']
from factoryos.extensions import db
from factoryos.modules.quality.inspection_plan.models import *
from factoryos.modules.quality.inspection_plan.services.builder_service import revision_token
from factoryos.modules.quality.inspection_plan.services.snippet_editor import illustrated
from factoryos.modules.quality.inspection_plan.services.revision_service import create_new_revision
from factoryos.modules.quality.inspection_plan.services.pdf_service import generate_inspection_plan_pdf
from scripts.upgrade_quality_plan import run_upgrade

with tempfile.TemporaryDirectory() as media, app.app_context():
    app.static_folder=media
    Image.new('RGB',(800,600),'white').save(Path(media)/'test.png')
    user=db.session.merge(fixture['user'])
    article=db.session.merge(fixture['article'])
    tool=db.session.merge(fixture['tool'])
    # Exercise additive migration on an existing snippet table.
    db.session.execute(text('ALTER TABLE qm_dimension_snippets DROP COLUMN annotations'))
    db.session.commit()
    run_upgrade(True)
    run_upgrade()
    run_upgrade()
    plan=QualityInspectionPlan(article_id=article.id,tool_id=tool.id,created_by_id=user.id)
    version=QualityInspectionPlanVersion(plan=plan,revision='1.0',status='draft')
    section=QualityInspectionSection(version=version,section_type='dimension',title='Maßprüfung',sort_order=1)
    snippet=QualityInspectionDimensionSnippet(section=section,image_path='test.png',description='Alt',sort_order=1)
    db.session.add_all([plan,version,section,snippet]);db.session.commit()
    client=app.test_client()
    with client.session_transaction() as s:s.update(_user_id=str(user.id),_fresh=True,access_csrf='snippet-test')
    url=f'/quality/inspection-plans/{plan.id}/version/{version.id}/edit'
    edit=f'/quality/inspection-plans/snippet/{snippet.id}/edit'
    response=client.get(url)
    assert response.status_code==200 and 'Ausschnitt bearbeiten' in response.text
    def save(data, expected=200, token=None):
        response=client.post(edit,json=data,headers={'X-Access-CSRF':'snippet-test','X-QM-Revision':token or revision_token(version)})
        assert response.status_code==expected,(response.status_code,response.text[:400])
        db.session.expire_all()
        return response
    items=[dict(kind='circle',color='#1458cf',p=[.2,.25,.5,.5]),dict(kind='arrow',color='#137849',p=[.2,.25,.7,.5]),dict(kind='marker',color='#c51928',p=[.6,.6,.6,.6],angle=90,id='new',fields=dict(target_value='12',tolerance_minus='0,2',tolerance_plus='0,2',unit='mm',name=''))]
    payload=dict(crop=[.1,.1,.9,.9],description='Neu',items=items)
    token=revision_token(version)
    save(dict(payload,crop=[0,0,0,0]),422)
    save(dict(payload,items=items+[dict(kind='invalid')]),422)
    assert not section.characteristics and snippet.annotations is None
    save(payload)
    assert len(section.characteristics)==1 and snippet.description=='Neu'
    saved=snippet.annotations
    assert saved['items'][2]['id']==section.characteristics[0].id
    assert saved['items'][2]['angle']==90
    save(payload,409,token)
    assert len(section.characteristics)==1
    img=Image.open(illustrated(Path(media)/'test.png',snippet)).convert('RGB')
    colors=img.getcolors(img.width*img.height)
    assert {(20,88,207),(19,120,73),(197,25,40)}.issubset({c for _,c in colors})
    with app.test_request_context():
        pdf=generate_inspection_plan_pdf(version.id)
        assert pdf.getvalue().startswith(b'%PDF')
    save(dict(saved,description='Korrigiert'))
    assert len(section.characteristics)==1
    version.status='released';db.session.commit()
    save(payload,409)
    newer=create_new_revision(version.id,user.id)
    copied=newer.sections[0]
    assert copied.snippets[0].annotations['items'][2]['id']==copied.characteristics[0].id
    assert copied.characteristics[0].id!=section.characteristics[0].id
    from factoryos.modules.quality.inspection_plan.services.snippet_editor import unlink_marker
    unlink_marker(copied.characteristics[0])
    assert len(copied.snippets[0].annotations['items'])==2 and len(snippet.annotations['items'])==3
print('PASS: snippet migration, validation, marker numbering, crop, colors, stale edits, frozen revision, revision copy')
