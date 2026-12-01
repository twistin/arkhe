"""Navegador opcional: aplicación ASGI sintética, sin sockets ni datos personales."""

from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

import pytest
from starlette.testclient import TestClient

from docente_ai.agents.pedagogy import context_for
from docente_ai.config import load
from docente_ai.generation.service import ask
from docente_ai.generation.settings import GenerationSettings
from docente_ai.library.service import import_document, authorize_document
from docente_ai.rag.service import index_library
from docente_ai.rag.settings import RagSettings
from docente_ai.storage import import_config
from docente_ai.web.app import create_app
from docente_ai.web.workspace import Workspace, daily_agenda, weekly_planner
from test_generation import FakeEmbedder, FakeGenerator, TEXT, EXAMPLE
from test_pedagogy import proposal
from test_ui_actions import registro, ROOT as JS_ROOT

BASELINE = Path(__file__).parent / 'ui_baseline'
VIEWS = ('hoy', 'clases', 'propuestas', 'historial', 'biblioteca', 'asistente', 'ajustes')
# Subvistas que iluminan otra entrada del carril.
SECCION = {'propuestas': 'clases', 'historial': 'clases', 'asistente': 'biblioteca'}
ORIGIN = 'http://127.0.0.1:8765'
FIXED_TIME = datetime(2026, 9, 7, 10, 15, tzinfo=timezone.utc)


@pytest.fixture
def synthetic_ui(tmp_path, monkeypatch):
    """Cada API usa el servidor real en memoria, con modelos de prueba."""
    db = tmp_path / 'data/docente.sqlite3'
    import_config(db, load(EXAMPLE))
    fichas_dir = tmp_path / 'data/fichas'
    fichas_dir.mkdir(parents=True, exist_ok=True)
    template = Path(__file__).parent / 'fixtures/ficha-egipto.yaml'
    (fichas_dir / 'egipto.yaml').write_text(template.read_text(encoding='utf-8'), encoding='utf-8')
    # Lectura y verificación de fichas limitadas a la copia temporal del test.
    monkeypatch.setattr('docente_ai.teaching.fichas.FICHAS_DEFAULT_DIR', fichas_dir)
    monkeypatch.setattr('docente_ai.teaching.fichas.FICHAS_CONFIG_DIR', tmp_path / 'sin-fichas')
    config = tmp_path / 'config'
    config.mkdir()
    (config / 'rag.yaml').write_text('schema_version: 1\nembeddings:\n  model: embed:1\n')
    for name in ('generation', 'pedagogy'):
        (config / f'{name}.yaml').write_text('schema_version: 1\ngeneration:\n  model: gen:1\n  num_ctx: 10240\n  max_output_tokens: 1536\n')
    path = tmp_path / 'fuente-sintetica.txt'
    path.write_text(TEXT)
    doc = import_document(db, path, category='documental', subjects=['historia-i'],
                          values={'title': 'El pulso musical · Fuente sintética', 'authors': ['Autora de prueba']})
    authorize_document(db, doc['document_id'], enabled=True)
    rag, generation = RagSettings(model='embed:1'), GenerationSettings(model="gen:1", num_ctx=10240, max_output_tokens=1536)
    index_library(db, rag, FakeEmbedder())
    run = ask(db, rag, generation, 'La música en el Antiguo Egipto', subject='historia-i',
              pedagogy_context=context_for(db, 'historia-3gp', 30), embedder_factory=FakeEmbedder,
              generator_factory=lambda settings: FakeGenerator(settings, response=proposal()))
    answer = ask(db, rag, generation, '¿Qué es el pulso?', subject='historia-i',
                 embedder_factory=FakeEmbedder, generator_factory=FakeGenerator)
    # Solo normalizar fechas en esta base temporal para las capturas repetibles.
    from docente_ai.storage import connect
    with connect(db) as connection, connection:
        connection.execute('UPDATE generation_runs SET created_at=?', (FIXED_TIME.isoformat(),))
    monkeypatch.setattr('docente_ai.web.workspace.daily_agenda', lambda raw: daily_agenda(raw, date(2026, 9, 7)))
    monkeypatch.setattr('docente_ai.web.workspace.weekly_planner',
                        lambda config, day=None, **kwargs: weekly_planner(config, day or date(2026, 9, 7), **kwargs))
    ws = Workspace(tmp_path, embedder_factory=FakeEmbedder)
    ws.model_status = lambda: {'connected': True, 'models': ['gen:1'], 'ollama_models': ['gen:1'],
                              'embedding_models': ['embed:1'], 'generation': 'gen:1', 'embeddings': 'embed:1',
                              'provider': 'ollama', 'message': '', 'api_key_configured': False}
    original_state = ws.state
    def state():
        value = original_state()
        value['knowledge_path'] = '/espacio-sintetico/Conocimiento'
        value['records'] = [{'id': 'sesion-sintetica', 'group_id': 'historia-3gp', 'session_date': '2026-09-07',
                             'duration_minutes': 30, 'topic': 'El pulso musical',
                             'feedback': {'what_worked': 'Las palmas mantuvieron el pulso.',
                                          'next_session_note': 'Practicar los silencios.'}}]
        return value
    ws.state = state
    with TestClient(create_app(tmp_path, workspace=ws), base_url=ORIGIN) as client:
        yield client, run['id'], answer['id'], doc['document_id']


def compare_capture(image_path, baseline_path, *, strict=False):
    from PIL import Image, ImageChops
    current, baseline = Image.open(image_path).convert('RGB'), Image.open(baseline_path).convert('RGB')
    if current.size != baseline.size:
        return {'size': list(current.size), 'baseline_size': list(baseline.size), 'changed_pixels': None, 'accepted': False, 'reason': 'Dimensiones distintas'}
    difference = ImageChops.difference(current, baseline)
    channels = difference.split()
    mask = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    changed = sum(mask.histogram()[1:])
    if changed:
        difference.save(image_path.with_name(image_path.stem + '-diff.png'))
    percent = changed * 100 / (current.width * current.height)
    maximum = max(channel.getextrema()[1] for channel in channels)
    accepted = changed == 0 if strict else percent <= 0.01 and maximum <= 2
    return {'size': list(current.size), 'changed_pixels': changed,
            'changed_percent': round(percent, 6), 'max_channel_delta': maximum,
            'strict': strict, 'accepted': accepted}


@pytest.mark.ui
@pytest.mark.parametrize(('profile', 'viewport'), [('escritorio', {'width': 1440, 'height': 1000}),
                                                  ('movil', {'width': 390, 'height': 844})])
def test_ui_smoke(synthetic_ui, tmp_path, profile, viewport):
    playwright = pytest.importorskip('playwright.sync_api', reason='Instala el grupo opcional ui.')
    pytest.importorskip('PIL', reason='Pillow es opcional para comparar capturas.')
    client, proposal_id, answer_id, document_id = synthetic_ui
    update = os.environ.get('DOCENTE_UI_UPDATE_BASELINE') == '1'
    strict = os.environ.get('DOCENTE_UI_STRICT') == '1'
    update_views = set(os.environ.get('DOCENTE_UI_UPDATE_VIEWS', '').split(',')) - {''}
    capture_dir = Path(os.environ.get('DOCENTE_UI_CAPTURE_DIR', str(tmp_path / 'capturas')))
    capture_dir.mkdir(parents=True, exist_ok=True)
    report = {'profile': profile, 'console_errors': [], 'page_errors': [], 'external_requests': [], 'captures': {}}
    print_html = None
    with playwright.sync_playwright() as driver:
        if not Path(driver.chromium.executable_path).exists():
            pytest.skip('Chromium opcional no instalado: playwright install chromium.')
        browser = driver.chromium.launch(args=['--disable-gpu', '--disable-skia-runtime-opts'])
        report['browser'] = browser.version
        environment = {'platform': sys.platform, 'browser': browser.version, 'viewport': viewport}
        metadata = BASELINE / (profile + '.json')
        comparable = update or (metadata.exists() and json.loads(metadata.read_text()) == environment)
        context = browser.new_context(viewport=viewport, device_scale_factor=1, locale='es-ES', timezone_id='Europe/Madrid',
                                      color_scheme='light', service_workers='block')
        def route(request_route):
            request = request_route.request
            url = urlsplit(request.url)
            if url.scheme + '://' + url.netloc != ORIGIN:
                report['external_requests'].append(request.url)
                request_route.abort()
                return
            if url.path == '/__impresion__':
                request_route.fulfill(status=200, body=print_html, content_type='text/html',
                                      headers={'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'"})
                return
            # Intercepción completa: ni Python ni Chromium abren conexiones HTTP.
            response = client.request(request.method, url.path + ('?' + url.query if url.query else ''),
                                      content=request.post_data_buffer, headers=request.headers)
            request_route.fulfill(status=response.status_code, body=response.content,
                                  headers={k: v for k, v in response.headers.items() if k != 'content-length'})
        context.route('**/*', route)
        page = context.new_page()
        def observe(page):
            page.on('console', lambda message: report['console_errors'].append(message.text) if message.type == 'error' else None)
            page.on('pageerror', lambda error: report['page_errors'].append(str(error)))
        observe(page)
        page.clock.set_fixed_time(FIXED_TIME)
        registered = registro(JS_ROOT)
        def check_handlers(target):
            for attribute, key in [('data-action', 'actions'), ('data-form', 'forms')]:
                references = target.locator('[' + attribute + ']').evaluate_all(
                    '(nodes, attr) => nodes.map(node => node.getAttribute(attr))', attribute)
                assert set(references) <= registered[key].keys(), references

        def capture(target, name, completa=True):
            check_handlers(target)
            target.evaluate('() => document.fonts.ready')
            path = capture_dir / f'{profile}-{name}.png'
            target.screenshot(path=str(path), full_page=completa, animations='disabled', caret='hide')
            baseline_path = BASELINE / path.name
            if update and (not update_views or name in update_views):
                BASELINE.mkdir(exist_ok=True)
                baseline_path.write_bytes(path.read_bytes())
                report['captures'][name] = {'changed_pixels': 0, 'baseline_created': True}
            elif comparable:
                report['captures'][name] = (compare_capture(path, baseline_path, strict=strict)
                    if baseline_path.exists() else {'accepted': False, 'reason': 'Referencia nueva pendiente de revisión'})
            else:
                report['captures'][name] = {'comparison_skipped': 'Entorno distinto al de referencia.'}
        for view in VIEWS:
            page.goto(ORIGIN + '/#' + view)
            try:
                page.wait_for_function("() => document.querySelector('#main h1') && document.querySelector('#connection').textContent.includes('conectado')", timeout=10000)
            except playwright.TimeoutError:
                pytest.fail('Arranque fallido: ' + repr(report) + ' · ' + page.locator('#main').inner_text())
            assert page.locator(f'[data-nav="{SECCION.get(view, view)}"]').get_attribute('aria-current') == 'page'
            if view == 'ajustes':
                assert page.locator('[data-action="download-calendar"]').evaluate("""n => {
                    const boton = n.getBoundingClientRect(), tarjeta = n.closest('.panel').getBoundingClientRect();
                    return boton.left >= tarjeta.left && boton.right <= tarjeta.right;
                }""")
                if profile == 'escritorio':
                    posiciones = page.locator('.settings-grid > .panel').evaluate_all(
                        '(nodos) => nodos.map(n => Math.round(n.getBoundingClientRect().x))')
                    assert len(set(posiciones)) <= 2
                assert page.locator('.setting-row small').first.evaluate('(n) => getComputedStyle(n).display') == 'block'
            if view == 'biblioteca' and profile == 'movil':
                assert page.locator('.source-title').bounding_box()['width'] > 180
                assert page.locator('.source-title').is_visible()
                assert page.get_by_role('tab', name='Todas las fuentes').is_visible()
            if view == 'hoy':
                # La capacidad central: la próxima clase y su acción principal a un toque.
                assert page.locator('.hoy-destacada').count() == 1
                primaria = page.locator('.hoy-destacada .hoy-boton-primario')
                assert primaria.is_visible()
                caja = primaria.bounding_box()
                assert caja['y'] + caja['height'] <= viewport['height']
                if profile == 'movil':
                    assert caja['y'] > viewport['height'] / 2
            if view == 'historial':
                # Un registro sintético: la fila abre el feedback y la carpeta de la sesión.
                page.evaluate('''async () => {
                  const {store} = await import('/assets/js/state.js');
                  const {render} = await import('/assets/js/ui.js');
                  store.state.records = [{id: 'r1', session_date: '2026-09-07', group_id: 'historia-3gp',
                    duration_minutes: 55, topic: 'Tetracordos griegos',
                    feedback: {next_session_note: 'Retomar el epitafio de Seikilos.'}}];
                  render();
                }''')
                assert page.locator('.historial-fila').count() == 1
                assert page.locator('.historial-fila [data-session-record="r1"]').is_visible()
                assert page.locator('.historial-fila [data-reveal-record="r1"]').is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                page.screenshot(path=str(capture_dir / f'{profile}-historial-con-registro.png'), full_page=True)
            if view == 'clases':
                assert page.locator('.planner-date-input').input_value() == '2026-09-07'
                # La sesión de la semana se abre en el inspector con su acción principal.
                tarjeta = page.locator('.clases-tarjeta').first
                tarjeta.click()
                assert tarjeta.get_attribute('aria-pressed') == 'true'
                assert page.locator('.clases-inspector [data-prepare-session]').is_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            capture(page, view)
        page.goto(ORIGIN + '/#diario')
        page.wait_for_function("() => location.hash === '#clases'")
        assert page.locator('[data-nav="clases"]').get_attribute('aria-current') == 'page'
        page.goto(ORIGIN + '/#ajustes')
        assert page.get_by_text('Lunes · 17:00–18:00 · Aula 1', exact=True).is_visible()
        assert page.get_by_text('2026-10-12 · Clase cancelada', exact=True).is_visible()
        assert page.get_by_text('2026-10-19 · 18:00–19:00 · Aula 2', exact=True).is_visible()
        empty_html = page.evaluate("""async () => {
            const {store} = await import('/assets/js/state.js');
            const {schedulePanel} = await import('/assets/js/vistas/ajustes.js');
            const previous = store.state.config;
            try {
                store.state.config = {groups: [], schedule_rules: [], calendar_exceptions: []};
                return schedulePanel();
            } finally { store.state.config = previous; }
        }""")
        assert 'Crea grupos y horarios' in empty_html
        assert 'Historia 5' not in empty_html
        # Probar texto hostil en nombres/atributos y en los metadatos de propuestas.
        escaped = page.evaluate("""async () => {
            const {store} = await import('/assets/js/state.js');
            const {proposals, proposalModal} = await import('/assets/js/vistas/propuestas.js');
            const {modal, formatMarkdown} = await import('/assets/js/ui.js');
            const saved = {runs:store.state.runs, groups:store.state.config.groups, current:store.currentRun};
            const payload = '<img src=x onerror="alert(1)">&Grupo';
            try {
                store.currentRun = null;
                store.state.runs = [{kind:'proposal', id:'prueba', subject:'historia-i', title:payload,
                    created_at:'2026-09-07T10:15:00Z', request:{pedagogy:{group:{name:payload}}}}];
                const node = document.createElement('div');
                node.innerHTML = proposals();
                const unsafe = node.querySelectorAll('img,script,[onerror]').length;
                store.state.config.groups = [{...saved.groups[0], name:payload}];
                proposalModal();
                const text = document.querySelector('#proposal-group option').textContent;
                document.querySelector('#dialog').close();
                modal(payload, formatMarkdown(payload));
                const dialogUnsafe = document.querySelector('#dialog').querySelectorAll('img,script,[onerror]').length;
                const title = document.querySelector('#dialog-title').textContent;
                document.querySelector('#dialog').close();
                return {unsafe, dialogUnsafe, title, text, payload};
            } finally {
                store.state.runs=saved.runs; store.state.config.groups=saved.groups; store.currentRun=saved.current;
            }
        }""")
        assert escaped['unsafe'] == 0 and escaped['dialogUnsafe'] == 0
        assert escaped['title'] == escaped['payload']
        assert escaped['text'].startswith(escaped['payload'])
        # Abrir respuesta y fuente real del espacio temporal: acciones cruzadas.
        if profile == 'escritorio':  # El contexto lateral se oculta en móvil por diseño.
            page.goto(ORIGIN + '/#asistente')
            page.locator(f'[data-run="{answer_id}"]').click()
            page.locator('.result').wait_for()
        page.goto(ORIGIN + '/#biblioteca')
        page.locator(f'[data-document="{document_id}"]').click()
        page.locator('dialog .text-preview').wait_for()
        check_handlers(page)
        page.locator('[data-action="close-dialog"]').click()
        page.goto(ORIGIN + '/#propuestas')
        page.locator(f'[data-run="{proposal_id}"]').click()
        page.locator('.result').wait_for()
        propuesta_fixture = json.loads((Path(__file__).parent / 'fixtures/propuesta-secuencia.json').read_text())
        esquema = propuesta_fixture['visualizations'][0]
        page.evaluate("""async propuesta => {
            const {store} = await import('/assets/js/state.js');
            const {render} = await import('/assets/js/ui.js');
            store.currentRun = structuredClone(store.currentRun);
            store.currentRun.prompt_version = propuesta.prompt_version;
            store.currentRun.request.question = propuesta.title;
            store.currentRun.display_title = 'Del pulso a la frase';
            store.currentRun.original_topic = 'Del pulso a la frase';
            store.currentRun.request.pedagogy.teacher_criteria = '';
            store.currentRun.request.pedagogy.requirements = [];
            store.currentRun.request.requirements = [];
            store.currentRun.result.requirements = [];
            store.currentRun.ficha = null;
            store.currentRun.result.claims.forEach((seccion, i) => Object.assign(seccion, propuesta.sections[i]));
            store.currentRun.result.visualizations = propuesta.visualizations;
            render();
        }""", propuesta_fixture)
        assert page.locator('.theory-block h3').inner_text() == 'Contenidos y ejemplos'
        numeros = page.locator('.pedagogy-block > .block-header > .block-num').all_text_contents()
        assert numeros[:4] == ['01', '02', '03', '04']
        assert len(numeros) == len(set(numeros)), numeros
        nodos = page.locator('.source-visual-sequence .visual-node')
        assert nodos.count() == len(esquema['items'])
        assert nodos.first.locator('strong').evaluate('(n) => getComputedStyle(n).display') == 'block'
        assert nodos.first.locator('span').evaluate('(n) => getComputedStyle(n).display') == 'block'
        assert page.locator('.quality-block').count() == 0
        # Una cobertura residual no crea indicaciones que el profesor no ha escrito.
        assert page.evaluate("""async () => {
            const {store} = await import('/assets/js/state.js');
            const {resultHTML} = await import('/assets/js/componentes/documentos.js');
            const run = structuredClone(store.currentRun);
            run.request.pedagogy.requirements = [{id:'R1', description:'Indicación sintética'}];
            const nodo = document.createElement('div');
            nodo.innerHTML = resultHTML(run);
            return nodo.querySelectorAll('.quality-block').length;
        }""") == 1
        capture(page, 'propuesta-abierta')
        if profile == 'movil':
            # Barra inferior fija: cuatro destinos al alcance del pulgar, también tras desplazar.
            barra = page.locator('.carril').bounding_box()
            assert barra['height'] <= 72 and barra['y'] + barra['height'] == viewport['height']
            assert page.locator('.carril-enlace').count() == 4
            assert all(caja['height'] >= 44 for caja in
                       [enlace.bounding_box() for enlace in page.locator('.carril-enlace').all()])
            page.evaluate('window.scrollTo(0, 500)')
            barra = page.locator('.carril').bounding_box()
            assert barra['y'] + barra['height'] == viewport['height']
            capture(page, 'propuesta-desplazada', completa=False)
            page.evaluate('window.scrollTo(0, 0)')
        # Recuperar la propuesta original de Egipto; la sintética solo sirve para la guía abierta.
        page.locator('[data-action="close-run"]').click()
        page.locator(f'[data-run="{proposal_id}"]').click()
        assert '[object Object]' not in page.locator('.egypt-hist-body').inner_text()
        numeros = page.locator('.pedagogy-block > .block-header > .block-num').all_text_contents()
        assert len(numeros) == len(set(numeros)), numeros
        # Simular la acción explícita del profesor solo en el espacio temporal del test.
        page.locator('[data-action="verificar-ficha"]').click()
        page.wait_for_function("() => !document.querySelector('[data-action=\"verificar-ficha\"]')")
        page.locator('[data-student-run]').click()
        page.locator('.student-handout').wait_for()
        check_handlers(page)
        # Cubrir ambos controles delegados de las láminas.
        tabs = page.locator('.student-dialog .egypt-tab-btn')
        assert tabs.count() == 2
        tabs.nth(1).click()
        assert page.locator('.student-dialog #egypt-page-2').is_visible()
        tabs.nth(0).click()
        assert page.locator('.student-dialog .listening-card').count() == 5
        page.locator('[data-action="print-student"]').click()
        frame = page.frame_locator('#student-print-frame')
        frame.locator('.student-handout').wait_for(state='attached')
        print_html = frame.locator('html').evaluate('(element) => element.outerHTML')
        printed = context.new_page()
        observe(printed)
        printed.emulate_media(media='print')
        printed.goto(ORIGIN + '/__impresion__')
        printed.locator('.student-handout').wait_for()
        assert printed.locator('.egypt-infographic-poster').count() == 1
        assert printed.locator('.listening-card').count() == 5
        assert '[object Object]' not in printed.locator('.egypt-hist-body').inner_text()
        capture(printed, 'impresion')
        # Formularios y eventos delegados: configuración de materias sin tocar referencias.
        page.locator('[data-action="close-dialog"]').click()
        page.goto(ORIGIN + '/#biblioteca')
        page.locator('#connection').click()
        page.wait_for_url(ORIGIN + '/#ajustes')
        page.locator('[data-action="new-subject"]').click()
        check_handlers(page)
        page.locator('#subject-name').fill('Materia sintética extra')
        page.locator('#subject-color').fill('#123ABC')
        page.locator('#subject-periods').fill('primero | Primer período\nsegundo | Segundo período')
        page.locator('[data-form="subject"] button[type="submit"]').click()
        page.locator('#dialog').wait_for(state='hidden')
        subject = page.evaluate("""async () => {
            const {api} = await import('/assets/js/api.js');
            return (await api('/state')).config.subjects.find(s => s.name === 'Materia sintética extra');
        }""")
        assert subject['color'] == '#123ABC'
        assert subject['periods'] == [{'id': 'primero', 'nombre': 'Primer período'},
                                      {'id': 'segundo', 'nombre': 'Segundo período'}]
        style = page.evaluate("""async id => {
            const {subjectStyle} = await import('/assets/js/ui.js');
            return [subjectStyle(id), subjectStyle('identificador-nuevo'), subjectStyle('identificador-nuevo')];
        }""", subject['id'])
        assert '--subject-color:#123abc' in style[0] and style[1] == style[2]
        page.goto(ORIGIN + '/#biblioteca')
        page.locator('button[data-subject="' + subject['id'] + '"]').click()
        assert page.get_by_text('Primer período', exact=True).is_visible()
        page.get_by_text('Primer período', exact=True).click()
        assert 'active' in page.locator('[data-period="primero"]').get_attribute('class')
        if update:
            metadata.write_text(json.dumps(environment, ensure_ascii=False, indent=2) + '\n')
        browser.close()
    (capture_dir / f'{profile}-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    assert not report['external_requests'], report
    assert not report['console_errors'] and not report['page_errors'], report
    assert all(item.get('accepted', True) for item in report['captures'].values()), report
