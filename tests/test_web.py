"""Interfaz local: autorización, archivos, aislamiento y recorridos reales sin red."""

from pathlib import Path
import re
from threading import Event

import pytest
from starlette.testclient import TestClient

from docente_ai.config import load
from docente_ai.generation.service import ask
from docente_ai.storage import import_config, read_config
from docente_ai.web.app import create_app
from docente_ai.web.workspace import Workspace, daily_agenda
from test_generation import FakeEmbedder, FakeGenerator, TEXT, EXAMPLE


@pytest.fixture
def web(tmp_path):
    import_config(tmp_path/'data/docente.sqlite3', load(EXAMPLE))
    config=tmp_path/'config'
    config.mkdir()
    (config/'rag.yaml').write_text('schema_version: 1\nembeddings:\n  model: embed:1\n')
    for name in ('generation', 'pedagogy'):
        (config/f'{name}.yaml').write_text('schema_version: 1\ngeneration:\n  model: gen:1\n  num_ctx: 6144\n  max_output_tokens: 1536\n')
    def fake_ask(*args, **kwargs):
        return ask(*args, **kwargs, embedder_factory=FakeEmbedder, generator_factory=FakeGenerator)
    ws=Workspace(tmp_path, embedder_factory=FakeEmbedder, ask_function=fake_ask)
    app=create_app(tmp_path, workspace=ws)
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        html=client.get('/').text
        token=re.search(r'name="docente-token" content="([^"]+)"',html).group(1)
        client.headers['X-Docente-Token']=token
        yield client,ws


def test_api_no_devuelve_credenciales_y_permite_borrado(web, monkeypatch):
    from docente_ai.secrets import get_secret
    client, ws = web
    key = 'sk-' + 'B' * 32
    monkeypatch.setattr('docente_ai.web.workspace.httpx.Client', lambda **kwargs: (_ for _ in ()).throw(ValueError('Sin red')))
    response = client.post('/api/models', json={'provider': 'deepseek', 'generation': 'deepseek-chat', 'api_key': key})
    assert response.status_code == 200, response.text
    assert key not in response.text
    for name in ('generation', 'pedagogy'):
        assert key not in (ws.root / f'config/{name}.yaml').read_text()
    state = client.get('/api/state')
    assert state.json()['api_key_configured'] is True
    assert key not in state.text
    status = ws.model_status()
    assert status['api_key_configured'] is True
    assert key not in str(status)
    assert get_secret('deepseek_api_key') == key
    response = client.post('/api/models', json={'provider': 'deepseek', 'api_key': ''})
    assert response.status_code == 200
    assert get_secret('deepseek_api_key') == key
    response = client.delete('/api/secrets/deepseek', headers={'X-Docente-Token': 'invalido'})
    assert response.status_code == 403
    assert get_secret('deepseek_api_key') == key
    response = client.delete('/api/secrets/deepseek')
    assert response.status_code == 200 and response.json()['api_key_configured'] is False
    assert get_secret('deepseek_api_key') is None
    monkeypatch.setenv('DOCENTE_AI_DEEPSEEK_API_KEY', key)
    response = client.delete('/api/secrets/deepseek')
    assert response.json()['api_key_configured'] is True
    assert key not in response.text


def test_stats_api_y_bloque_ajustes(web):
    client, _ = web
    response = client.get('/api/runs/stats?limit=20')
    assert response.status_code == 200 and response.json()['total'] == 0
    assert response.json()['limit'] == 20
    assert client.get('/api/runs/stats?limit=0').status_code == 400
    assert client.get('/api/state').json()['run_stats']['limit'] == 100
    assert 'Calidad de generación' in client.get('/assets/js/vistas/ajustes.js').text


def wait(ws):
    ws.pool.submit(lambda: None).result(timeout=5)
    return ws.job_list()[-1]


def add(web, text=TEXT, name='fuente.txt'):
    client,ws=web
    stored=client.post('/api/upload',params={'name':name},content=text).json()
    response=client.post('/api/import',json={'path':stored['path'],'category':'documental','subject':'historia-i'})
    assert response.status_code==202
    job=wait(ws)
    assert job['status']=='done',job
    doc_id=job['result']['document_id']
    source=client.get('/api/documents/'+doc_id).json()['versions'][-1]['source_path']
    return doc_id,str(Path(source).relative_to(ws.knowledge))


def test_shell_local_assets_and_empty_state(web):
    client,ws=web
    response=client.get('/')
    assert response.status_code==200
    assert "frame-ancestors 'none'" in response.headers['content-security-policy']
    directives = dict(part.strip().split(' ', 1) for part in response.headers['content-security-policy'].split(';'))
    assert directives['script-src'] == "'self'"
    assert client.get('/assets/js/main.js').headers['cache-control'] == 'no-store'
    assert client.get('/assets/js/main.js').status_code==200
    assert client.get('/assets/style.css').status_code==200
    state=client.get('/api/state').json()
    assert state['documents']==[] and state['runs']==[]
    assert state['config']['subjects'][0]['id']=='historia-i'
    assert (ws.knowledge/'01 Fuentes/historia-i').is_dir()
    assert (ws.knowledge/'02 Material docente/historia-i').is_dir()
    assert (ws.knowledge/'_LEEME.md').is_file()
    assert 'agenda' in state
    assert 'dailyAgenda' in client.get('/assets/js/componentes/agenda.js').text
    assert 'Material para el alumnado' in client.get('/assets/js/componentes/material-alumnado.js').text


def test_daily_agenda_and_proposal_keep_scheduled_session(web):
    from datetime import date
    client, ws = web
    agenda = daily_agenda(read_config(ws.db), date(2026, 9, 7))
    assert agenda['date'] == '2026-09-07'
    assert agenda['sessions'][0]['group_id'] == 'historia-3gp'
    assert agenda['sessions'][0]['duration_minutes'] == 60

    captured = {}
    def capture(*args, **kwargs):
        captured.update(kwargs)
        return {'id': 'run-scheduled', 'status': 'draft'}
    ws.ask_function = capture
    result = ws.generate({'mode': 'pedagogy', 'group': 'historia-3gp', 'duration': 60,
                          'session_date': '2026-09-07', 'question': 'El pulso'})
    assert result['run_id'] == 'run-scheduled'
    assert captured['pedagogy_context']['session']['date'] == '2026-09-07'


def test_weekly_planner_endpoint_and_structure(web):
    client, ws = web
    res = client.get('/api/planner?date=2026-09-07')
    assert res.status_code == 200
    data = res.json()
    assert data['selected_date'] == '2026-09-07'
    assert data['week_start'] == '2026-09-07'
    assert len(data['days']) >= 5
    monday = data['days'][0]
    assert monday['weekday'] == 1
    assert monday['weekday_name'] == 'Lunes'
    assert monday['date'] == '2026-09-07'
    assert any(s['group_id'] == 'historia-3gp' for s in monday['sessions'])
    # Comprobar que en state viene también el planner
    state = client.get('/api/state').json()
    assert 'planner' in state
    assert 'days' in state['planner']


def test_upload_review_prepare_ask_and_exclude(web):
    client,ws=web
    doc,path=add(web)
    state=client.get('/api/state').json()
    assert state['documents'][0]['enabled'] is False
    assert client.get('/api/documents/'+doc).json()['segments'][0]['text']==TEXT
    assert client.get('/api/inbox').json()['files'][0]['imported'] is True
    assert client.post('/api/documents/'+doc+'/authorize',json={}).status_code==202
    assert wait(ws)['status']=='done'
    assert client.get('/api/state').json()['documents'][0]['indexed'] is True
    response=client.post('/api/generate',json={'mode':'ask','subject':'historia-i','question':'¿Qué es el pulso?'})
    assert response.status_code==202
    result=wait(ws)
    assert result['status']=='done',result
    run_id=result['result']['run_id']
    run=client.get('/api/runs/'+run_id).json()
    assert run['status']=='draft'
    assert 'messages' not in run and 'raw_response' not in run
    download=client.get('/api/runs/'+run_id+'?download=1')
    assert download.status_code==200 and TEXT in download.text
    assert 'attachment' in download.headers['content-disposition']
    sources=client.get('/api/runs/'+run_id+'?sources=1')
    assert sources.status_code==200 and 'Anexo documental' in sources.text and TEXT in sources.text
    assert 'anexo-fuentes-' in sources.headers['content-disposition']
    assert client.post('/api/documents/'+doc+'/exclude',json={}).status_code==200
    assert client.get('/api/state').json()['documents'][0]['enabled'] is False
    assert client.get('/api/runs/'+run_id).json()['warnings']


@pytest.mark.parametrize('headers', [{'X-Docente-Token':''}, {'X-Docente-Token':'wrong'},
    {'Origin':'https://evil.test'}, {'Host':'evil.test:8765'}, {'Origin':'null'}])
def test_cross_origin_and_missing_token_rejected(web,headers):
    client,_=web
    assert client.post('/api/subjects',json={'name':'No permitido'},headers=headers).status_code==403


@pytest.mark.parametrize('name',['../secret.txt','a/b.md','a\\b.md','program.py','test.exe','', 'a\x00.txt'])
def test_upload_invalid_paths_and_formats(web,name):
    client,_=web
    assert client.post('/api/upload',params={'name':name},content='example').status_code==400


def test_upload_empty_and_no_overwrite(web):
    client,ws=web
    assert client.post('/api/upload',params={'name':'empty.txt'},content=b'').status_code==400
    first=client.post('/api/upload',params={'name':'test.txt'},content='first').json()
    second=client.post('/api/upload',params={'name':'test.txt'},content='second').json()
    assert first['path']!=second['path']
    assert (ws.knowledge/first['path']).read_text()=='first'
    assert not list((ws.knowledge/'00 Entrada').glob('.upload-*'))


def test_folder_scan_path_boundary_and_versions(web,tmp_path):
    client,ws=web
    doc,path=add(web)
    (ws.knowledge/path).write_text(TEXT+' Otro contenido.')
    item=client.get('/api/inbox').json()['files'][0]
    assert item['imported'] is False and item['document_id']==doc
    client.post('/api/import',json={'path':path,'document_id':doc})
    assert wait(ws)['status']=='done'
    assert len(client.get('/api/documents/'+doc).json()['versions'])==2
    outside=tmp_path/'outside.txt';outside.write_text('private')
    (ws.knowledge/'link.txt').symlink_to(outside)
    assert all(f['name']!='link.txt' for f in client.get('/api/inbox').json()['files'])
    for path in ('../outside.txt',str(outside),'link.txt'):
        assert client.post('/api/import',json={'path':path}).status_code==400


def test_import_failure_and_jobs_are_visible(web):
    client,ws=web
    stored=client.post('/api/upload',params={'name':'unknown.txt'},content=TEXT).json()
    client.post('/api/import',json={'path':stored['path'],'subject':'missing','category':'documental'})
    assert wait(ws)['status']=='failed'
    assert client.get('/api/jobs').json()[-1]['error']


def test_settings_subject_and_group_preserve_existing_configuration(web):
    client,ws=web
    before=read_config(ws.db)
    response=client.post('/api/subjects',json={'name':'Acústica musical'})
    assert response.status_code==200
    subject=response.json()['id']
    assert (ws.knowledge/'01 Fuentes'/subject).is_dir()
    assert client.post('/api/subjects',json={'id':subject,'name':'Acústica'}).status_code==200
    assert client.post('/api/groups',json={'name':'Grupo B','level':'2º ESO','subject':subject,'center':'Centro elegido',
        'teacher':'Docente de prueba','year':2026,'language':'gl'}).status_code==200
    after=read_config(ws.db)
    assert after['schedule_rules']==before['schedule_rules']
    assert len(after['groups'])==len(before['groups'])+1
    assert client.post('/api/groups',json={'name':'Grupo','level':'GP','subject':'missing','center':'Centro',
        'teacher':'Docente','year':2026}).status_code==400
    assert read_config(ws.db)==after


def test_metadata_and_subject_isolation(web):
    client,ws=web
    doc,_=add(web)
    assert client.post('/api/documents/'+doc+'/metadata',json={'title':'Pulso','authors':['Autora de prueba'],'year':2026,'subject':'historia-i'}).status_code==200
    item=client.get('/api/documents/'+doc).json()
    assert item['metadata']['authors']==['Autora de prueba']
    assert client.post('/api/documents/'+doc+'/metadata',json={'title':'No cambia','subject':'missing'}).status_code==400
    assert client.get('/api/documents/'+doc).json()['metadata']['title']=='Pulso'


def test_queue_serializes_expensive_operations(web):
    _,ws=web
    entered,release=Event(),Event()
    def task():
        entered.set()
        assert release.wait(5)
        return {'ok':True}
    ws.submit('one',task)
    assert entered.wait(2)
    try:
        ws.submit('two',lambda: {'ok':True})
        assert [j['status'] for j in ws.job_list()]==['running','queued']
    finally:
        release.set()
    assert wait(ws)['status']=='done'


def test_new_workspace_has_no_invented_teaching_data(tmp_path):
    ws=Workspace(tmp_path)
    try:
        assert not read_config(ws.db)['groups']
        assert not read_config(ws.db)['subjects']
    finally:
        ws.close()


def test_run_endpoint_includes_review_field(web):
    """El endpoint GET /api/runs/{id} debe incluir el campo review (null si no hay revisión)."""
    client,ws=web
    doc,_=add(web)
    client.post('/api/documents/'+doc+'/authorize',json={})
    wait(ws)
    client.post('/api/generate',json={'mode':'ask','subject':'historia-i','question':'¿Qué es el pulso?'})
    result=wait(ws)
    run_id=result['result']['run_id']
    run=client.get('/api/runs/'+run_id).json()
    assert 'review' in run
    assert run['review'] is None


def test_approve_run_via_api(web):
    """POST /api/runs/{id}/review con action=approved guarda la revisión."""
    client,ws=web
    doc,_=add(web)
    client.post('/api/documents/'+doc+'/authorize',json={})
    wait(ws)
    client.post('/api/generate',json={'mode':'ask','subject':'historia-i','question':'¿Qué es el pulso?'})
    result=wait(ws)
    run_id=result['result']['run_id']
    response=client.post('/api/runs/'+run_id+'/review',json={'action':'approved','notes':'Revisada'})
    assert response.status_code==200
    data=response.json()
    assert data['review']['action']=='approved'
    assert data['review']['notes']=='Revisada'
    assert data['review']['approved_hash']


def test_reject_run_via_api(web):
    """POST /api/runs/{id}/review con action=rejected guarda el rechazo."""
    client,ws=web
    doc,_=add(web)
    client.post('/api/documents/'+doc+'/authorize',json={})
    wait(ws)
    client.post('/api/generate',json={'mode':'ask','subject':'historia-i','question':'¿Qué es el pulso?'})
    result=wait(ws)
    run_id=result['result']['run_id']
    response=client.post('/api/runs/'+run_id+'/review',json={'action':'rejected','notes':'Insuficiente'})
    assert response.status_code==200
    assert response.json()['review']['action']=='rejected'


def test_review_invalid_action_returns_400(web):
    """Acción desconocida en /review devuelve 400."""
    client,ws=web
    doc,_=add(web)
    client.post('/api/documents/'+doc+'/authorize',json={})
    wait(ws)
    client.post('/api/generate',json={'mode':'ask','subject':'historia-i','question':'¿Qué es el pulso?'})
    result=wait(ws)
    run_id=result['result']['run_id']
    assert client.post('/api/runs/'+run_id+'/review',json={'action':'pending'}).status_code==400


def test_uploaded_file_is_organized_and_original_can_be_downloaded(web):
    client,ws=web
    doc,path=add(web)
    assert path=='01 Fuentes/historia-i/fuente.txt'
    assert not list((ws.knowledge/'00 Entrada').iterdir())
    response=client.get('/api/documents/'+doc+'?download=1')
    assert response.status_code==200 and response.text==TEXT
    assert 'attachment' in response.headers['content-disposition']


def test_clear_year_and_edit_group(web):
    client,ws=web
    doc,_=add(web)
    for year in (2026,None):
        assert client.post('/api/documents/'+doc+'/metadata',json={'title':'Pulso','authors':[],'subject':'historia-i','year':year}).status_code==200
        assert client.get('/api/documents/'+doc).json()['metadata']['year']==year
    before=read_config(ws.db)
    assert client.post('/api/groups',json={'id':'historia-3gp','name':'Grupo revisado','level':'3º GP',
        'subject':'historia-i','center':'Conservatorio de ejemplo','teacher':'Profesor de ejemplo','year':2026,'language':'es'}).status_code==200
    after=read_config(ws.db)
    assert len(before['groups'])==len(after['groups'])
    assert after['groups'][0]['name']=='Grupo revisado'


def test_exclude_while_index_is_queued_cannot_reauthorize(web):
    client,ws=web
    doc,_=add(web)
    entered,release=Event(),Event()
    def hold():
        entered.set()
        assert release.wait(5)
    ws.submit('busy',hold)
    assert entered.wait(2)
    try:
        assert client.post('/api/documents/'+doc+'/authorize',json={}).status_code==202
        assert client.get('/api/documents/'+doc).json()['enabled'] is True
        assert client.post('/api/documents/'+doc+'/exclude',json={}).status_code==200
    finally:
        release.set()
    wait(ws)
    assert client.get('/api/documents/'+doc).json()['enabled'] is False
    assert client.get('/api/state').json()['documents'][0]['indexed'] is False


def test_model_preferences_preserve_other_settings(web,monkeypatch):
    from docente_ai.web import workspace as module
    from docente_ai.generation.settings import load_settings
    client,ws=web
    monkeypatch.setattr(module,'OllamaGenerator',FakeGenerator)
    assert client.post('/api/models',json={'generation':'gen:2','embeddings':'embed:2'}).status_code==200
    settings=load_settings(ws.root/'config/generation.yaml')
    assert settings.model=='gen:2' and settings.num_ctx==6144
    assert client.post('/api/models',json={'generation':'bad:cloud','embeddings':'embed:2'}).status_code==400
    assert load_settings(ws.root/'config/generation.yaml').model=='gen:2'


def test_tampered_original_is_not_downloaded(web):
    client,ws=web
    doc,_=add(web)
    data=client.get('/api/documents/'+doc).json()
    from docente_ai.library.service import original_file
    original=original_file(ws.db,data['versions'][0]['original_path'])
    original.chmod(0o600)
    original.write_text('changed')
    assert client.get('/api/documents/'+doc+'?download=1').status_code==400


@pytest.mark.parametrize("name", ["Un título bibliográfico extenso " * 7 + ".txt", "Á" * 180 + ".txt", "a" * 190 + ".txt"])
def test_upload_long_names_and_duplicates(web, name):
    client, ws = web
    paths = []
    for _ in range(2):
        response = client.post('/api/upload', params={'name': name}, content=TEXT)
        assert response.status_code == 200, response.text
        path = ws.knowledge / response.json()['path']
        assert path.read_text() == TEXT
        assert len(path.name.encode('utf-8')) <= 255
        paths.append(path)
    assert paths[0] != paths[1]


def test_duplicate_preparation_uses_same_job(web):
    _, ws = web
    release = Event()
    try:
        first = ws.submit('Preparar', lambda: release.wait(5), key='prepare:one')
        second = ws.submit('Preparar', lambda: None, key='prepare:one')
        assert first == second
        assert len(ws.job_list()) == 1
    finally:
        release.set()
        wait(ws)


# ── Fase 8: rutas de registro de impartición ──────────────────────────────────

def test_create_record_via_api(web):
    """POST /api/records crea un registro de sesión."""
    client,ws=web
    response=client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-19','duration_minutes':50,'topic':'Pulso y acento'})
    assert response.status_code==200
    data=response.json()
    assert data['id'].startswith('sr-')
    assert data['topic']=='Pulso y acento'
    assert data['feedback'] is None


def test_get_record_via_api(web):
    """GET /api/records/{id} devuelve el registro completo."""
    client,ws=web
    rec=client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-19','duration_minutes':50,'topic':'El ritmo'}).json()
    fetched=client.get('/api/records/'+rec['id']).json()
    assert fetched['id']==rec['id']
    assert fetched['topic']=='El ritmo'


def test_add_progress_via_api(web):
    """POST /api/records/{id}/progress añade progreso de unidad."""
    client,ws=web
    rec=client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-19','duration_minutes':50,'topic':'Pulso'}).json()
    response=client.post('/api/records/'+rec['id']+'/progress',json={'unit_id':'unidad-1','note':'Introducción completada'})
    assert response.status_code==200
    assert any(p['unit_id']=='unidad-1' for p in response.json()['progress'])


def test_add_feedback_via_api(web):
    """POST /api/records/{id}/feedback guarda feedback del profesor."""
    client,ws=web
    rec=client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-19','duration_minutes':50,'topic':'Pulso'}).json()
    response=client.post('/api/records/'+rec['id']+'/feedback',json={'what_worked':'Participación activa','what_failed':'Poco tiempo','next_session_note':'Continuar con acento'})
    assert response.status_code==200
    fb=response.json()['feedback']
    assert fb['what_worked']=='Participación activa'
    assert fb['next_session_note']=='Continuar con acento'


def test_list_group_records_via_api(web):
    """GET /api/groups/{id}/records devuelve historial del grupo."""
    client,ws=web
    client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-19','duration_minutes':50,'topic':'Sesión A'})
    client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-26','duration_minutes':50,'topic':'Sesión B'})
    response=client.get('/api/groups/historia-3gp/records')
    assert response.status_code==200
    items=response.json()
    assert len(items)==2


def test_create_record_missing_topic_returns_400(web):
    """Crear registro sin tema devuelve 400."""
    client,ws=web
    response=client.post('/api/records',json={'group_id':'historia-3gp','session_date':'2026-09-19','duration_minutes':50,'topic':''})
    assert response.status_code==400


def test_export_calendar_ics_via_api(web):
    """GET /api/calendar.ics descarga el archivo iCalendar con avisos."""
    client,ws=web
    response=client.get('/api/calendar.ics')
    assert response.status_code==200
    assert response.headers['content-type'].startswith('text/calendar')
    assert 'attachment; filename="horario-docente.ics"' in response.headers['content-disposition']
    text=response.text
    assert 'BEGIN:VCALENDAR' in text
    assert 'BEGIN:VALARM' in text
    assert 'TRIGGER:-PT15M' in text


def test_estado_expone_grupos_horarios_y_excepciones_importados(web):
    client, ws = web
    expected = read_config(ws.db)
    config = client.get('/api/state').json()['config']
    for field in ('groups', 'schedule_rules', 'calendar_exceptions'):
        assert config[field] == expected[field]
        assert config[field]
    assert config['schedule_rules'][0]['room'] == 'Aula 1'
    assert any(item.get('cancelled') for item in config['calendar_exceptions'])


def test_materia_configurable_color_periodos_y_carpetas(web):
    client, ws = web
    response = client.post('/api/subjects', json={'name': 'Materia nueva', 'color': '#123ABC',
        'periods': [{'id': 'primero', 'nombre': 'Primer período'}, {'id': 'segundo', 'nombre': 'Segundo'}]})
    assert response.status_code == 200, response.text
    key = response.json()['id']
    config = read_config(ws.db)
    subject = next(s for s in config['subjects'] if s['id'] == key)
    assert subject['color'] == '#123ABC'
    assert [p['id'] for p in subject['periods']] == ['primero', 'segundo']
    for category in ['01 Fuentes', '02 Material docente']:
        assert (ws.knowledge / category / key / 'primero').is_dir()
        assert (ws.knowledge / category / key / 'segundo').is_dir()
    assert client.get('/api/state').json()['subject_periods'][key] == ['primero', 'segundo']
    response = client.post('/api/subjects', json={'name': 'Sin períodos'})
    assert response.status_code == 200
    assert list((ws.knowledge / '01 Fuentes' / response.json()['id']).iterdir()) == []


@pytest.mark.parametrize('changes', [
    {'color': 'red'}, {'color': '#123'}, {'color': '#123456;display:none'},
    {'periods': 'foo'}, {'periods': [{'id': '../escape', 'nombre': 'Escape'}]},
    {'periods': [{'id': 'a', 'nombre': 'A'}, {'id': 'A', 'nombre': 'B'}]},
    {'periods': [{'id': 'a', 'nombre': ''}]},
])
def test_materia_rechaza_color_y_periodos_invalidos(web, changes):
    client, ws = web
    before = read_config(ws.db)
    assert client.post('/api/subjects', json={'name': 'Inválida', **changes}).status_code == 400
    assert read_config(ws.db) == before


def test_migracion_conserva_carpetas_de_historia(web):
    from docente_ai.config import LEGACY_PERIODS, validate
    from docente_ai.storage import connect, migrate
    import json
    client, ws = web
    config = read_config(ws.db)
    config['subjects'][0].pop('periods')
    assert validate(config)['subjects'][0]['periods'] == [
        {'id': key, 'nombre': name} for key, name in LEGACY_PERIODS['historia-i']]
    with connect(ws.db) as connection:
        connection.execute('UPDATE subjects SET payload=?', (json.dumps(config['subjects'][0]),))
        connection.execute('PRAGMA user_version=7')
        connection.commit()
        migrate(connection)
        payload = json.loads(connection.execute('SELECT payload FROM subjects').fetchone()[0])
        assert payload['periods'] == validate(config)['subjects'][0]['periods']
    ws.ensure_folders()
    for key, _ in LEGACY_PERIODS['historia-i']:
        assert (ws.knowledge / '01 Fuentes' / 'historia-i' / key).is_dir()
    config['subjects'][0]['id'] = 'historia-ii'
    config['subjects'][0].pop('periods', None)
    config['groups'] = config['schedule_rules'] = config['calendar_exceptions'] = []
    config['curricula'] = config['curriculum_units'] = config['group_curricula'] = []
    assert [p['id'] for p in validate(config)['subjects'][0]['periods']] == [
        key for key, _ in LEGACY_PERIODS['historia-ii']]
    config['subjects'][0]['periods'] = []
    assert validate(config)['subjects'][0]['periods'] == []


def test_editar_materia_conserva_archivos_y_exporta_periodos(web, tmp_path):
    import yaml
    client, ws = web
    period = ws.knowledge / '01 Fuentes' / 'historia-i' / '01 Antiguedade'
    note = period / 'fixture.txt'
    note.write_text('Documento sintético')
    response = client.post('/api/subjects', json={'id': 'historia-i', 'name': 'Materia editada',
        'color': '', 'periods': [{'id': 'nuevo', 'nombre': 'Nuevo período'}]})
    assert response.status_code == 200, response.text
    subject = read_config(ws.db)['subjects'][0]
    assert 'color' not in subject
    assert subject['periods'] == [{'id': 'nuevo', 'nombre': 'Nuevo período'}]
    assert note.read_text() == 'Documento sintético'
    assert (period.parent / 'nuevo').is_dir()
    target = tmp_path / 'export.yaml'
    target.write_text(yaml.safe_dump(read_config(ws.db), allow_unicode=True, sort_keys=False))
    assert load(target) == read_config(ws.db)


def test_cabeceras_workspace_marca_nueva_y_compatibilidad(web):
    import hashlib
    client, ws = web
    response = client.get('/')
    expected = hashlib.sha256(str(ws.root).encode()).hexdigest()
    assert response.headers['X-Arkhe-Workspace'] == expected
    assert response.headers['X-Enjambre-Workspace'] == expected
    assert '<title>Arkhé' in response.text
    calendar = client.get('/api/calendar.ics').text
    assert 'PRODID:-//Docente AI//Arkhé Docente//ES' in calendar
    assert '@enjambre.local' in calendar  # UID estable: no duplicar clases importadas.


def test_endpoints_ejemplos_musicales(web):
    client, ws = web
    res = client.get('/api/ejemplos')
    assert res.status_code == 200
    ejemplos = res.json()
    assert isinstance(ejemplos, list)


def test_asignar_materia_propuesta(web):
    """Comprueba que se puede asignar o cambiar la materia de una propuesta existente."""
    import json
    import uuid

    import sqlite3

    client, ws = web
    run_id = f"run-{uuid.uuid4().hex}"
    req = {'topic': 'La Escuela de Notre dame', 'subject': 'historia-i'}
    with sqlite3.connect(ws.db) as con:
        con.execute(
            'INSERT INTO generation_runs(id, created_at, status, request_json, prompt_version, display_title, original_topic) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (run_id, '2026-10-11T12:00:00', 'draft', json.dumps(req), '1.0', 'La Escuela de Notre Dame', 'La Escuela de Notre dame'),
        )

    # Cambiar materia mediante POST /api/runs/{id}/subject a 'historia-ii'
    res = client.post(f"/api/runs/{run_id}/subject", json={'subject': 'historia-ii'})
    assert res.status_code == 200, res.text
    data = res.json()
    assert (data.get('request') or {}).get('subject') == 'historia-ii'

    # Consultar de nuevo la propuesta
    res_get = client.get(f"/api/runs/{run_id}")
    assert res_get.status_code == 200
    assert (res_get.json().get('request') or {}).get('subject') == 'historia-ii'

    # También se puede desasignar (dejar 'Sin materia')
    res_clear = client.post(f"/api/runs/{run_id}/subject", json={'subject': ''})
    assert res_clear.status_code == 200
    assert (res_clear.json().get('request') or {}).get('subject') is None


def test_app_lifespan_cleans_stale_runs(tmp_path):
    """Comprueba que al arrancar la app ASGI cualquier run en running de más de 30m pasa a failed."""
    from datetime import datetime, timezone, timedelta
    from starlette.testclient import TestClient
    from docente_ai.config import load
    from docente_ai.storage import import_config
    from docente_ai.web.app import create_app
    from test_generation import EXAMPLE
    import sqlite3
    import json

    db = tmp_path / 'data/docente.sqlite3'
    import_config(db, load(EXAMPLE))

    now_dt = datetime.now(timezone.utc)
    old_time = (now_dt - timedelta(minutes=40)).isoformat()
    run_id = 'run-lifespan-stale'
    req = {'topic': 'Prueba lifespan', 'question': 'Prueba lifespan'}

    with sqlite3.connect(db) as conn:
        conn.execute(
            'INSERT INTO generation_runs(id, created_at, status, request_json, prompt_version) VALUES (?, ?, ?, ?, ?)',
            (run_id, old_time, 'running', json.dumps(req), '1.0')
        )

    # Iniciar la app con TestClient ejecuta el lifespan (startup)
    app = create_app(tmp_path, port=8765)
    with TestClient(app, base_url='http://127.0.0.1:8765'):
        pass

    with sqlite3.connect(db) as conn:
        row = conn.execute('SELECT status, error FROM generation_runs WHERE id = ?', (run_id,)).fetchone()
        assert row[0] == 'failed'
        assert row[1] == 'interrumpido'


def test_batch_origin_update_and_server_decision(web, tmp_path):
    """Comprueba que 'archivo local' no cuenta como bibliografía y que batch-origin actualiza en bloque."""
    client, ws = web
    from docente_ai.library.service import import_document
    from docente_ai.generation.render import is_bibliographic_origin, enriquecer_run_respaldo_bibliografico

    # Verificar función central de decisión del servidor
    assert is_bibliographic_origin('bibliografia') is True
    assert is_bibliographic_origin('fuente_primaria') is True
    assert is_bibliographic_origin('material académico de la carrera') is True
    assert is_bibliographic_origin('archivo local') is False
    assert is_bibliographic_origin('sin_clasificar') is False
    assert is_bibliographic_origin('notas_profesor') is False
    assert is_bibliographic_origin(None) is False

    # Crear dos documentos locales en la base de datos de test
    doc1 = tmp_path / 'doc1.md'
    doc1.write_text('# Documento 1\nContenido de prueba.', encoding='utf-8')
    res1 = import_document(
        ws.db, doc1, category='documental', subjects=['historia-i'], values={'origin': 'sin_clasificar'}
    )

    doc2 = tmp_path / 'doc2.md'
    doc2.write_text('# Documento 2\nContenido de prueba.', encoding='utf-8')
    res2 = import_document(
        ws.db, doc2, category='documental', subjects=['historia-i'], values={'origin': 'sin_clasificar'}
    )

    id1, id2 = res1['document_id'], res2['document_id']

    # Probar endpoint batch-origin
    res = client.post('/api/documents/batch-origin', json={
        'document_ids': [id1, id2],
        'origin': 'bibliografia'
    })
    assert res.status_code == 200, res.text
    data = res.json()
    assert data['updated'] == 2
    assert data['origin'] == 'bibliografia'

    # Verificar que ahora ambos tienen origen bibliografia
    docs = ws.documents()
    map_docs = {d['id']: d for d in docs}
    assert map_docs[id1]['metadata'].get('origin') == 'bibliografia'
    assert map_docs[id2]['metadata'].get('origin') == 'bibliografia'

    # Verificar enriquecimiento en run con y sin bibliografía
    run_con_local = {
        'result': {
            'claims': [
                {'title': 'Afirmación 1', 'evidence': [{'source_id': 's1'}]}
            ]
        },
        'evidence': [
            {'source_id': 's1', 'metadata': {'origin': 'archivo local'}},
        ]
    }
    enriq1 = enriquecer_run_respaldo_bibliografico(run_con_local)
    assert enriq1['aviso_fundamentacion'] is True
    assert enriq1['evidence'][0]['es_bibliografico'] is False
    assert enriq1['evidence'][0]['etiqueta_origen'] == ' [Sin clasificar]'

    run_con_biblio = {
        'result': {
            'claims': [
                {'title': 'Afirmación 1', 'evidence': [{'source_id': 's2'}]}
            ]
        },
        'evidence': [
            {'source_id': 's2', 'metadata': {'origin': 'bibliografia'}},
        ]
    }
    enriq2 = enriquecer_run_respaldo_bibliografico(run_con_biblio)
    assert enriq2['aviso_fundamentacion'] is False
    assert enriq2['evidence'][0]['es_bibliografico'] is True
    assert enriq2['evidence'][0]['etiqueta_origen'] == ' [Bibliografía]'


def test_get_run_re_resuelve_linea_temporal_con_contexto_y_descarta_aristoteles_en_barroco(web):
    """GET /api/runs/{id} y sus exportaciones deben re-resolver didactic_components con contexto completo
    y excluir los descartados en propuestas barrocas ya persistidas, manteniendo Grecia Antigua intacta."""
    import json
    import sqlite3
    import uuid
    from docente_ai.music.didactic import resolver_componente_didactico

    client, ws = web

    # 1. Propuesta barroca persistida con línea temporal obsoleta de Aristóteles (Bukofzer)
    run_barroco = f'run-{uuid.uuid4().hex}'
    req_barroco = {
        'subject': 'historia-ii',
        'category': 'documental',
        'document_ids': None,
        'question': 'Barroco musical en la Francia de Luis XIV y Luis XV',
        'original_topic': 'Barroco musical en la Francia de Luis XIV y Luis XV',
        'display_title': 'Barroco musical en la Francia de Luis XIV y Luis XV',
        'pedagogy': {
            'topic': 'Barroco musical en la Francia de Luis XIV y Luis XV',
            'duration_minutes': 60,
            'group': {'id': 'historia-5', 'name': 'Historia 5 (5º GP)', 'level': '5º GP', 'subject_id': 'historia-ii'},
            'teacher_criteria': 'Tragedia lírica de Lully y estilo rococó',
        },
    }
    ev_barroco = [{
        'source_id': 'S1',
        'document_id': 'doc-bukofzer',
        'version_id': 'ver-bukofzer',
        'metadata': {'title': 'The music in baroque era', 'authors': ['Manfred M. Bukofzer'], 'origin': 'bibliografia'},
        'text': 'Aristóteles citado brevemente junto a Jean-Baptiste Lully y la tragédie lyrique.',
    }]
    obsoleto_lt = resolver_componente_didactico('linea_temporal', {}, evidence=[{
        'metadata': {'title': 'Política', 'authors': ['Aristóteles']},
        'text': 'Aristóteles en Manfred M. Bukofzer, The music in baroque era.',
    }])
    assert obsoleto_lt['estado'] == 'cumplido'

    result_barroco = {
        'status': 'answered',
        'claims': [
            {
                'title': 'El absolutismo y la estética musical francesa',
                'text': 'Lully consolidó la tragedia lírica en la corte de Luis XIV.',
                'student_summary': 'En la corte de Luis XIV, Lully dio forma a la tragedia lírica.',
                'key_points': ['Tragedia lírica', 'Grande Bande de violons'],
                'kind': 'summary',
                'evidence': [{'source_id': 'S1', 'quote': 'quote_001'}],
            }
        ],
        'visualizations': [],
        'coverage': [],
        'music_requests': [],
        'didactic_components': [{'tipo': 'linea_temporal', 'parametros': {}, 'origen': 'llm'}],
        'resolved_didactic_components': [obsoleto_lt],
        'plan': {
            'objectives': ['Comprender el Barroco francés'],
            'difficulty': 'Intermedia',
            'activities': [{
                'title': 'Análisis estilístico',
                'teacher_notes': 'Comentar el modelo lullyano',
                'student_task': 'Resume los rasgos del Barroco francés.',
                'grouping': 'individual',
                'deliverable': 'Síntesis',
                'solution': 'Rasgos de la tragedia lírica.',
                'minutes': 60,
                'claim_ids': [1],
            }],
            'resources': ['Bibliografía de clase'],
            'assessment': 'Rúbrica',
            'observations': 'Sin observaciones.',
        },
    }

    # 2. Propuesta de Grecia Antigua persistida con línea temporal válida que incluye a Aristóteles
    run_grecia = f'run-{uuid.uuid4().hex}'
    req_grecia = {
        'subject': 'historia-i',
        'category': 'documental',
        'document_ids': None,
        'question': 'La música en la Grecia Antigua',
        'original_topic': 'La música en la Grecia Antigua',
        'display_title': 'La música en la Grecia Antigua',
        'pedagogy': {
            'topic': 'La música en la Grecia Antigua',
            'duration_minutes': 60,
            'group': {'id': 'historia-1', 'name': 'Historia 1', 'level': '1º GP', 'subject_id': 'historia-i'},
        },
    }
    ev_grecia = [{
        'source_id': 'S1',
        'document_id': 'doc-aristoteles',
        'version_id': 'ver-aristoteles',
        'metadata': {'title': 'Política', 'authors': ['Aristóteles'], 'origin': 'bibliografia'},
        'text': 'Aristóteles reflexiona sobre la mímesis, la catarsis y los modos griegos.',
    }]
    result_grecia = {
        **result_barroco,
        'claims': [{
            'title': 'Pensamiento musical en Grecia Antigua',
            'text': 'Aristóteles expone la doctrina del ethos en la Política.',
            'student_summary': 'Aristóteles estudió el efecto ético de la música griega.',
            'key_points': ['Ethos', 'Catarsis'],
            'kind': 'summary',
            'evidence': [{'source_id': 'S1', 'quote': 'quote_001'}],
        }],
        'resolved_didactic_components': [],
    }

    with sqlite3.connect(ws.db) as con:
        con.execute(
            'INSERT INTO generation_runs(id, created_at, status, request_json, evidence_json, result_json, prompt_version, display_title, original_topic) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (
                run_barroco, '2026-11-22T10:00:00', 'draft',
                json.dumps(req_barroco), json.dumps(ev_barroco), json.dumps(result_barroco),
                'pedagogy:11', req_barroco['display_title'], req_barroco['original_topic'],
            ),
        )
        con.execute(
            'INSERT INTO generation_runs(id, created_at, status, request_json, evidence_json, result_json, prompt_version, display_title, original_topic) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (
                run_grecia, '2026-11-22T10:05:00', 'draft',
                json.dumps(req_grecia), json.dumps(ev_grecia), json.dumps(result_grecia),
                'pedagogy:11', req_grecia['display_title'], req_grecia['original_topic'],
            ),
        )

    res_json = client.get(f'/api/runs/{run_barroco}')
    assert res_json.status_code == 200, res_json.text
    datos = res_json.json()
    assert datos['result']['resolved_didactic_components'] == []
    descartados = datos['result'].get('discarded_didactic_components') or []
    assert any(d.get('tipo') == 'linea_temporal' and d.get('estado') == 'descartado' for d in descartados)

    res_student = client.get(f'/api/runs/{run_barroco}?student=1')
    assert res_student.status_code == 200
    assert 'Línea Temporal de Tratadistas' not in res_student.text
    assert 'Aristóteles' not in res_student.text

    res_download = client.get(f'/api/runs/{run_barroco}?download=1')
    assert res_download.status_code == 200
    assert 'Componentes didácticos y análisis teórico' not in res_download.text
    assert 'Componentes didácticos deterministas incorporados' not in res_download.text

    res_pres = client.get(f'/api/runs/{run_barroco}?presentation=1')
    assert res_pres.status_code == 200
    assert 'Línea Temporal de Tratadistas' not in res_pres.text
    assert 'Aristóteles' not in res_pres.text

    res_grecia = client.get(f'/api/runs/{run_grecia}')
    assert res_grecia.status_code == 200, res_grecia.text
    comps_grecia = res_grecia.json()['result']['resolved_didactic_components']
    assert len(comps_grecia) == 1
    assert comps_grecia[0]['tipo'] == 'linea_temporal'
    assert comps_grecia[0]['estado'] == 'cumplido'
    assert any('Aristóteles' in h['autor'] for h in comps_grecia[0]['hitos'])






