"""Consentimiento remoto y eliminación: rechazo por defecto sin red real."""
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from test_ui_smoke import synthetic_ui, ORIGIN


@pytest.fixture
def pagina(synthetic_ui):
    playwright = pytest.importorskip('playwright.sync_api')
    cliente, *_ = synthetic_ui
    with playwright.sync_playwright() as motor:
        if not Path(motor.chromium.executable_path).exists():
            pytest.skip('Chromium opcional no instalado.')
        navegador = motor.chromium.launch()
        contexto = navegador.new_context()
        def interceptar(ruta):
            peticion = ruta.request
            url = urlsplit(peticion.url)
            if url.scheme + '://' + url.netloc != ORIGIN:
                ruta.abort()
                return
            respuesta = cliente.request(peticion.method, url.path, content=peticion.post_data_buffer,
                                        headers=peticion.headers)
            ruta.fulfill(status=respuesta.status_code, body=respuesta.content,
                         headers={k: v for k, v in respuesta.headers.items() if k != 'content-length'})
        contexto.route('**/*', interceptar)
        pagina = contexto.new_page()
        pagina.goto(ORIGIN + '/#propuestas')
        pagina.wait_for_selector('#main h1')
        yield pagina
        navegador.close()


@pytest.mark.parametrize('salida', ['cancelar', 'escape', 'fuera', 'cierre', 'error', 'error_api', 'aceptar'])
def test_consentimiento_explicito_antes_de_enviar(pagina, salida):
    pagina.evaluate('''async salida => {
        const {store} = await import('/assets/js/state.js');
        store.state.provider_info = {is_remote:true, remote_confirmed:false,
          name:'Proveedor sintético', base_url:'https://proveedor.invalid', data_residency:'UE', consent_scope:'prueba'};
        window.envios = [];
        const original = window.fetch;
        window.fetch = (url, opciones) => {
            if (url === '/api/state') return Promise.resolve(Response.json(store.state));
            if (url === '/api/provider/confirm') {
                window.envios.push('consentimiento');
                if (salida === 'error_api') return Promise.reject(new Error('Fallo simulado'));
                return Promise.resolve(new Response('{}', {headers:{'Content-Type':'application/json'}}));
            }
            return original(url, opciones);
        };
        if (salida === 'error') document.querySelector('#dialog').showModal = () => { throw new Error('Fallo simulado'); };
        window.respuesta = null;
        const {ensureRemoteConsent} = await import('/assets/js/componentes/consentimiento.js');
        window.consentimiento = ensureRemoteConsent().then(aceptado => {
            window.respuesta = aceptado;
            if (aceptado) window.envios.push('fragmentos');
        });
    }''', salida)
    assert pagina.evaluate('window.envios') == []
    if salida != 'error':
        pagina.locator('[data-confirmar]').wait_for()
        if salida == 'cancelar':
            pagina.locator('.dialog-actions [data-action="close-dialog"]').click()
        elif salida == 'escape':
            pagina.keyboard.press('Escape')
        elif salida == 'fuera':
            pagina.locator('#dialog').dispatch_event('click')
        elif salida == 'cierre':
            pagina.evaluate("document.querySelector('#dialog').close()")
        else:
            pagina.locator('[data-confirmar]').click()
    pagina.wait_for_function('() => window.respuesta !== null')
    assert pagina.evaluate('window.respuesta') is (salida == 'aceptar')
    assert pagina.evaluate('window.envios') == (
        ['consentimiento', 'fragmentos'] if salida == 'aceptar' else
        ['consentimiento'] if salida == 'error_api' else []
    )


def test_cancelar_eliminacion_no_llama_api(pagina):
    pagina.locator('[data-run]').first.click()
    pagina.locator('.acciones-mas summary').click()
    solicitudes = []
    pagina.on('request', lambda peticion: solicitudes.append(peticion.url) if '/delete' in peticion.url else None)
    pagina.locator('[data-delete-run]').click()
    pagina.locator('.dialog-actions [data-action="close-dialog"]').click()
    assert not solicitudes
    assert pagina.locator('.result').is_visible()


@pytest.mark.parametrize('salida', ['escape', 'fuera', 'error'])
def test_consulta_real_no_se_encola_sin_consentimiento(pagina, salida):
    pagina.evaluate('''async salida => {
        const {store} = await import('/assets/js/state.js');
        const {forms} = await import('/assets/js/vistas/asistente.js');
        store.state.provider_info = {is_remote:true, name:'Proveedor sintético'};
        window.solicitudesRemotas = [];
        const original = window.fetch;
        window.fetch = (url, opciones) => {
            if (url === '/api/state') return Promise.resolve(Response.json(store.state));
            if (['/api/generate', '/api/provider/confirm'].includes(url)) {
                window.solicitudesRemotas.push(url);
                throw new Error('No se permite enviar antes de confirmar');
            }
            return original(url, opciones);
        };
        if (salida === 'error') document.querySelector('#dialog').showModal = () => { throw new Error('Fallo simulado'); };
        window.consultaTerminada = false;
        forms.ask({data:{question:'Pregunta sintética'}}).then(() => { window.consultaTerminada = true; });
    }''', salida)
    assert pagina.evaluate('window.solicitudesRemotas') == []
    if salida != 'error':
        pagina.locator('[data-confirmar]').wait_for()
    if salida == 'escape':
        pagina.keyboard.press('Escape')
    elif salida == 'fuera':
        pagina.locator('#dialog').dispatch_event('click')
    pagina.wait_for_function('() => window.consultaTerminada')
    assert pagina.evaluate('window.solicitudesRemotas') == []


def test_marco_egipto_estructurado_y_escapado(pagina):
    resultado = pagina.evaluate('''async () => {
        const {renderEgyptInfographic} = await import('/assets/js/infografias/egipto.js');
        const nodo = document.createElement('div');
        nodo.innerHTML = renderEgyptInfographic({ficha:{infografia:{marco_historico:{
            periodo:'Imperio Antiguo', eje_geografico:'<img src=x onerror=alert(1)>',
            etapas:['Primera etapa', {nombre:'Segunda etapa'}]
        }}}});
        return {texto:nodo.textContent, imagenes:nodo.querySelectorAll('img,[onerror]').length};
    }''')
    assert '[object Object]' not in resultado['texto']
    assert 'Imperio Antiguo' in resultado['texto']
    assert 'Primera etapa' in resultado['texto'] and 'Segunda etapa' in resultado['texto']
    assert '<img src=x onerror=alert(1)>' in resultado['texto']
    assert resultado['imagenes'] == 0


def test_cambio_gemini_a_deepseek_y_autorizacion_desde_vista_previa(pagina):
    # Simula un cambio guardado mientras la revisión de requisitos sigue abierta.
    pagina.evaluate("""async () => {
        const {api} = await import('/assets/js/api.js');
        const {modalHeEntendidoEsto} = await import('/assets/js/vistas/propuestas.js');
        await api('/models', {provider:'gemini', generation:'gemini-3.8-flash',
            fallback_provider:'deepseek', fallback_model:'deepseek-chat', fallback_api_key:'clave-simulada'});
        modalHeEntendidoEsto({mode:'pedagogy', group:'historia-3gp', duration:30, question:'Pulso'}, {requirements:[]});
        await api('/models', {provider:'deepseek', generation:'deepseek-flash', fallback_provider:''});
    }""")
    envios = []
    pagina.route('**/api/generate', lambda ruta: (
        envios.append(ruta.request.post_data_json),
        ruta.fulfill(status=202, json={'job_id': 'simulado'})
    ))
    pagina.locator('#req-confirm-btn').click()
    pagina.locator('[data-confirmar]').wait_for()
    assert 'deepseek-flash' in pagina.locator('#dialog').inner_text()
    assert not envios
    pagina.locator('[data-confirmar]').click()
    pagina.wait_for_function("() => !document.querySelector('#dialog').open")
    assert len(envios) == 1 and envios[0]['mode'] == 'pedagogy'
