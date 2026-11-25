"""Proveedor de reserva: si el principal sigue saturado tras sus reintentos, la consulta continúa con otro."""
import json
from dataclasses import replace

import httpx
import pytest

from docente_ai.generation.errors import AuthorizationError, NetworkError
from docente_ai.generation.live import LiveExecution
from docente_ai.generation.settings import GenerationSettings
from docente_ai.llm import openai_compatible
from docente_ai.llm.openai_compatible import OpenAICompatibleGenerator


def ajustes(provider='gemini', model='gemini-3.8-flash', reserva='deepseek', modelo_reserva='deepseek-chat',
            confirmar=True):
    base = GenerationSettings(model, provider=provider, fallback_provider=reserva, fallback_model=modelo_reserva)
    if confirmar and reserva:
        base = replace(base, fallback_consent=base.reserva.consent_scope)
    return base


def ok(texto='{}'):
    return httpx.Response(200, json={'choices': [{'message': {'content': texto}, 'finish_reason': 'stop'}],
                                     'usage': {'prompt_tokens': 3, 'completion_tokens': 2}})


@pytest.fixture
def red(monkeypatch):
    """Simula cada proveedor con una lista de respuestas y registra qué destino recibió cada petición."""
    respuestas = {}
    llamadas = []
    pausas = []
    monkeypatch.setattr('docente_ai.llm.openai_compatible.time.sleep', pausas.append)
    monkeypatch.setattr(openai_compatible, 'esperar_cancelable', pausas.append)
    monkeypatch.setattr(openai_compatible, 'get_secret', lambda nombre: 'clave-de-prueba')
    monkeypatch.setattr(openai_compatible, 'secret_configured', lambda nombre: True)

    def abrir(self):
        proveedor = self.settings.provider

        def manejar(request):
            llamadas.append((proveedor, json.loads(request.content or b'{}')))
            cola = respuestas[proveedor]
            return cola.pop(0)() if len(cola) > 1 else cola[0]()

        self.client = httpx.Client(base_url='https://proveedor.invalid/', transport=httpx.MockTransport(manejar))

    monkeypatch.setattr(OpenAICompatibleGenerator, '_abrir_cliente', abrir)
    return respuestas, llamadas, pausas


def mensajes():
    return [{'role': 'system', 'content': 'Sistema'}, {'role': 'user', 'content': 'Pregunta'}]


def test_reserva_hereda_limites_y_declara_su_destino():
    reserva = ajustes().reserva
    assert (reserva.provider, reserva.model, reserva.data_residency) == ('deepseek', 'deepseek-chat', 'fuera-ue')
    assert reserva.remote_confirmed
    assert not ajustes(confirmar=False).reserva.remote_confirmed
    assert ajustes(reserva='', modelo_reserva='').reserva is None


@pytest.mark.parametrize('campos, mensaje', [
    ({'fallback_provider': 'custom', 'fallback_model': 'x'}, 'reserva'),
    ({'fallback_provider': 'deepseek', 'fallback_model': ''}, 'modelo'),
    ({'fallback_model': 'deepseek-chat'}, 'Elige primero'),
])
def test_validacion_de_la_reserva(campos, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        GenerationSettings('gemini-3.8-flash', provider='gemini', **campos)


def test_reserva_no_puede_ser_el_mismo_destino():
    with pytest.raises(ValueError):
        GenerationSettings('deepseek-chat', provider='deepseek', fallback_provider='deepseek',
                           fallback_model='deepseek-chat')


def test_gemini_saturado_pasa_a_deepseek(red):
    respuestas, llamadas, pausas = red
    respuestas['gemini'] = [lambda: httpx.Response(503)]
    respuestas['deepseek'] = [lambda: ok('{"respuesta": "desde la reserva"}')]
    eventos = []
    with LiveExecution(lambda tipo, **datos: eventos.append((tipo, datos))).activate() as ejecucion:
        with OpenAICompatibleGenerator(ajustes()) as gen:
            respuesta = gen.generate(mensajes())
    assert [p for p, _ in llamadas] == ['gemini'] * 3 + ['deepseek']
    assert pausas == [2.0, 6.0]
    assert llamadas[-1][1]['model'] == 'deepseek-chat'
    assert respuesta['metrics']['provider'] == 'deepseek' and respuesta['metrics']['reserva'] is True
    assert respuesta['metrics']['proveedor_principal'] == 'gemini'
    assert ejecucion.usar_reserva is True
    avisos = [d.get('message', '') for t, d in eventos if t == 'stage']
    assert any('DeepSeek' in aviso and 'reserva' in aviso for aviso in avisos)


def test_las_etapas_siguientes_empiezan_por_la_reserva(red):
    respuestas, llamadas, _ = red
    respuestas['gemini'] = [lambda: httpx.Response(503)]
    respuestas['deepseek'] = [ok]
    with LiveExecution(lambda *a, **k: None).activate():
        with OpenAICompatibleGenerator(ajustes()) as gen:
            gen.generate(mensajes())
        llamadas.clear()
        with OpenAICompatibleGenerator(ajustes()) as gen:
            respuesta = gen.generate(mensajes())
    assert [p for p, _ in llamadas] == ['deepseek']
    assert respuesta['metrics']['reserva'] is True


def test_sin_consentimiento_de_la_reserva_no_cambia(red):
    respuestas, llamadas, _ = red
    respuestas['gemini'] = [lambda: httpx.Response(503)]
    respuestas['deepseek'] = [ok]
    gen = OpenAICompatibleGenerator(ajustes(confirmar=False))
    gen._abrir_cliente()
    with pytest.raises(NetworkError, match='Gemini') as error:
        gen.generate(mensajes())
    assert {p for p, _ in llamadas} == {'gemini'}
    assert 'DeepSeek' in str(error.value) and 'Autorizar envío a la reserva' in str(error.value)


def test_sin_reserva_el_error_sugiere_configurarla(red):
    respuestas, _, _ = red
    respuestas['gemini'] = [lambda: httpx.Response(503)]
    gen = OpenAICompatibleGenerator(ajustes(reserva='', modelo_reserva=''))
    gen._abrir_cliente()
    with pytest.raises(NetworkError, match='configura un proveedor de reserva'):
        gen.generate(mensajes())


def test_sin_clave_de_la_reserva_no_cambia(red, monkeypatch):
    respuestas, llamadas, _ = red
    monkeypatch.setattr(openai_compatible, 'secret_configured', lambda nombre: False)
    respuestas['gemini'] = [lambda: httpx.Response(503)]
    respuestas['deepseek'] = [ok]
    gen = OpenAICompatibleGenerator(ajustes())
    gen._abrir_cliente()
    with pytest.raises(NetworkError, match='falta su clave'):
        gen.generate(mensajes())
    assert {p for p, _ in llamadas} == {'gemini'}


def test_error_de_autorizacion_no_activa_la_reserva(red):
    respuestas, llamadas, _ = red
    respuestas['gemini'] = [lambda: httpx.Response(401)]
    respuestas['deepseek'] = [ok]
    gen = OpenAICompatibleGenerator(ajustes())
    gen._abrir_cliente()
    with pytest.raises(AuthorizationError):
        gen.generate(mensajes())
    assert [p for p, _ in llamadas] == ['gemini']


def test_si_la_reserva_tambien_falla_no_vuelve_a_cambiar(red):
    respuestas, llamadas, _ = red
    respuestas['gemini'] = [lambda: httpx.Response(503)]
    respuestas['deepseek'] = [lambda: httpx.Response(503)]
    gen = OpenAICompatibleGenerator(ajustes())
    gen._abrir_cliente()
    with pytest.raises(NetworkError, match='DeepSeek'):
        gen.generate(mensajes())
    assert [p for p, _ in llamadas] == ['gemini'] * 3 + ['deepseek'] * 3


def sse(*textos):
    lineas = [f'data: {json.dumps({"choices": [{"delta": {"content": t}}]})}' for t in textos]
    lineas.append('data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]}))
    lineas.append('data: [DONE]')
    return lambda: httpx.Response(200, text='\n\n'.join(lineas) + '\n\n',
                                  headers={'content-type': 'text/event-stream'})


def test_stream_saturado_sin_texto_pasa_a_la_reserva(red):
    respuestas, llamadas, _ = red
    respuestas['mistral'] = [lambda: httpx.Response(503)]
    respuestas['deepseek'] = [sse('{"a"', ': 1}')]
    trozos = []
    gen = OpenAICompatibleGenerator(ajustes(provider='mistral', model='mistral-small-latest'))
    gen._abrir_cliente()
    respuesta = gen.generate_stream(mensajes(), trozos.append)
    assert [p for p, _ in llamadas] == ['mistral'] * 3 + ['deepseek']
    assert ''.join(trozos) == '{"a": 1}'
    assert respuesta['metrics']['provider'] == 'deepseek'


# --- Configuración desde Ajustes ---

from docente_ai.generation.render import generado_con, nota_reserva  # noqa: E402
from docente_ai.generation.settings import load_settings  # noqa: E402
from docente_ai.secrets import get_secret  # noqa: E402
from test_web import web  # noqa: E402,F401


def test_ajustes_guardan_y_autorizan_la_reserva(web):
    client, ws = web
    respuesta = client.post('/api/models', json={
        'provider': 'gemini', 'generation': 'gemini-3.8-flash', 'fallback_provider': 'deepseek',
        'fallback_model': 'deepseek-chat', 'fallback_api_key': 'sk-' + 'R' * 32})
    assert respuesta.status_code == 200
    estado = client.get('/api/state').json()
    assert estado['proveedores_reserva'] == ['deepseek', 'mistral', 'gemini']
    reserva = estado['provider_info']['reserva']
    assert reserva['provider'] == 'deepseek' and reserva['data_residency'] == 'fuera-ue'
    assert reserva['api_key_configured'] and not reserva['remote_confirmed']
    assert get_secret('deepseek_api_key') == 'sk-' + 'R' * 32
    # El consentimiento del principal no autoriza la reserva: son destinos distintos.
    principal = estado['provider_info']
    assert client.post('/api/provider/confirm', json={'consent_scope': principal['consent_scope'],
                                                      'confirmed': True}).status_code == 200
    assert not client.get('/api/state').json()['provider_info']['reserva']['remote_confirmed']
    for datos in ({'consent_scope': reserva['consent_scope'], 'confirmed': False, 'target': 'reserva'},
                  {'consent_scope': principal['consent_scope'], 'confirmed': True, 'target': 'reserva'}):
        assert client.post('/api/provider/confirm', json=datos).status_code == 400
    assert client.post('/api/provider/confirm', json={'consent_scope': reserva['consent_scope'], 'confirmed': True,
                                                      'target': 'reserva'}).status_code == 200
    for nombre in ('generation', 'pedagogy'):
        ajustes_guardados = load_settings(ws.root / f'config/{nombre}.yaml')
        assert ajustes_guardados.reserva.remote_confirmed and ajustes_guardados.remote_confirmed
    # Guardar el motor sin tocar la reserva la conserva, con su autorización.
    assert client.post('/api/models', json={'provider': 'gemini', 'generation': 'gemini-3.6-flash'}).status_code == 200
    assert client.get('/api/state').json()['provider_info']['reserva']['remote_confirmed']
    # Quitarla deja la configuración sin reserva.
    assert client.post('/api/models', json={'provider': 'gemini', 'generation': 'gemini-3.6-flash',
                                            'fallback_provider': ''}).status_code == 200
    assert client.get('/api/state').json()['provider_info']['reserva'] is None


def test_ajustes_rechazan_reservas_incoherentes(web):
    client, _ = web
    assert client.post('/api/models', json={'provider': 'deepseek', 'generation': 'deepseek-chat',
                                            'fallback_provider': 'deepseek',
                                            'fallback_model': 'deepseek-chat'}).status_code == 400
    assert client.post('/api/models', json={'provider': 'gemini', 'generation': 'gemini-3.8-flash',
                                            'fallback_provider': 'custom', 'fallback_model': 'x'}).status_code == 400
    assert client.post('/api/models', json={'provider': 'gemini', 'generation': 'gemini-3.8-flash',
                                            'fallback_api_key': 'sk-' + 'Q' * 32}).status_code == 400


def test_propuesta_indica_que_se_genero_con_la_reserva():
    metricas = {'provider': 'deepseek', 'model': 'deepseek-chat', 'reserva': True, 'proveedor_principal': 'gemini'}
    info = generado_con(metricas)
    assert info == {'provider': 'deepseek', 'name': 'DeepSeek', 'model': 'deepseek-chat', 'reserva': True,
                    'principal': 'Gemini'}
    assert 'DeepSeek' in nota_reserva({'metrics': metricas}) and 'Gemini' in nota_reserva({'metrics': metricas})
    assert nota_reserva({'metrics': {'provider': 'gemini', 'model': 'gemini-3.8-flash', 'reserva': False}}) == ''
    assert 'reserva' in nota_reserva({'metrics': {'provider': 'gemini', 'reserva_usada': True}})
    assert generado_con({}) is None
