"""Presets, consentimiento y límites de datos con proveedores simulados."""

from copy import deepcopy
from dataclasses import replace
from datetime import date
import json

import httpx
import pytest

from docente_ai.agents import pedagogy
from docente_ai.agents.pedagogy import context_for, build_prompt
from docente_ai.generation.settings import GenerationSettings, ConsentRequiredError, load_settings
from docente_ai.generation.service import ask
from docente_ai.llm.openai_compatible import OpenAICompatibleGenerator
from docente_ai.llm.presets import PRESETS
from docente_ai.record.service import add_record, add_feedback
from docente_ai.secrets import set_secret
from test_generation import corpus, FakeEmbedder, FakeGenerator, candidate
from test_repair import SequenceGenerator, valid
from test_pedagogy import proposal
from test_web import web


@pytest.mark.parametrize('provider,residence,mode', [('deepseek','fuera-ue','json_object'),('mistral','ue','json_schema'),('gemini','desconocida','json_object'),('custom','desconocida','none')])
def test_presets(provider, residence, mode):
    settings = GenerationSettings('modelo', provider=provider, base_url='https://privado.example/v1' if provider == 'custom' else '')
    assert settings.data_residency == residence
    assert settings.response_format == mode
    assert not settings.remote_confirmed
    assert PRESETS[provider]['name'] in settings.indicator
    assert GenerationSettings('local:1').indicator == 'Generación local'
    assert GenerationSettings('deepseek-reasoner', provider='deepseek').response_format == 'none'


def test_residencia_no_puede_disfrazar_otro_endpoint():
    with pytest.raises(ValueError):
        GenerationSettings('modelo', provider='mistral', base_url='https://otro.example/v1')
    with pytest.raises(ValueError):
        GenerationSettings('modelo', provider='custom', base_url='https://otro.example/v1', data_residency='ue')
    for endpoint in ('http://otro.example', 'https://clave@otro.example', 'https://otro.example?api_key=x'):
        with pytest.raises(ValueError):
            GenerationSettings('modelo', provider='custom', base_url=endpoint)


def test_variable_portable_por_proveedor(monkeypatch):
    from docente_ai import secrets
    monkeypatch.setattr(secrets.shutil,'which',lambda _:None)
    with pytest.raises(ValueError,match='DOCENTE_AI_MISTRAL_API_KEY'):
        secrets.get_secret('mistral_api_key')
    monkeypatch.setenv('DOCENTE_AI_MISTRAL_API_KEY','clave-simulada')
    assert secrets.get_secret('mistral_api_key') == 'clave-simulada'


@pytest.mark.parametrize('provider', ['deepseek', 'gemini'])
def test_sin_consentimiento_no_abrir_modelos_ni_cliente(corpus, monkeypatch, provider):
    settings = GenerationSettings(next(iter(PRESETS[provider]['models'])), provider=provider)
    def forbidden(*args, **kwargs):
        pytest.fail('No se debe enviar nada sin confirmación.')
    monkeypatch.setattr(httpx, 'Client', forbidden)
    with pytest.raises(ConsentRequiredError):
        OpenAICompatibleGenerator(settings).__enter__()
    with pytest.raises(ConsentRequiredError):
        ask(corpus[0], corpus[2], settings, 'Pulso', subject='historia-i', embedder_factory=forbidden, generator_factory=forbidden)


@pytest.mark.parametrize('provider,model,residence', [
    ('mistral', 'mistral-small-latest', 'ue'),
    ('gemini', 'gemini-3.8-flash', 'desconocida'),
])
def test_confirmacion_persistida_y_reconfirmacion_por_cambio(web, provider, model, residence):
    client, ws = web
    assert client.post('/api/models', json={'provider':provider,'generation':model}).status_code == 200
    state = client.get('/api/state').json()
    info = state['provider_info']
    assert info['data_residency'] == residence and not info['remote_confirmed']
    assert client.post('/api/generate', json={'mode':'ask','question':'Pulso','subject':'historia-i'}).status_code == 400
    assert client.post('/api/provider/confirm', json={'consent_scope':info['consent_scope'], 'confirmed':False}).status_code == 400
    assert client.post('/api/provider/confirm', json={'consent_scope':'obsoleto', 'confirmed':True}).status_code == 400
    assert client.post('/api/provider/confirm', json={'consent_scope':info['consent_scope'], 'confirmed':True}).status_code == 200
    for name in ('generation','pedagogy'):
        assert load_settings(ws.root / f'config/{name}.yaml').remote_confirmed
    assert client.post('/api/models', json={'provider':'custom','generation':'modelo','base_url':'https://privado.example/v1'}).status_code == 200
    assert not client.get('/api/state').json()['provider_info']['remote_confirmed']
    assert 'generation-indicator' in client.get('/').text
    script = client.get('/assets/js/componentes/consentimiento.js').text
    import re
    fragments = ''.join(re.findall(r'`([^`]+)`', script))
    assert 'Nunca se envían documentos completos, registros del diario ni feedback de sesiones' in fragments
    assert 'ensureRemoteConsent' in script


@pytest.mark.parametrize('provider,format', [('deepseek','json_object'),('mistral','json_schema'),('gemini','json_object'),('custom','none')])
def test_adaptador_destinos_y_capacidades(monkeypatch, provider, format):
    settings = GenerationSettings('modelo', provider=provider, base_url='https://privado.example/v1' if provider == 'custom' else '')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'sk-' + 'Z' * 32)
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(valid())}}]})
    original = httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **kw: original(**kw,transport=httpx.MockTransport(handler)))
    with OpenAICompatibleGenerator(settings) as generator:
        generator.generate([{'role':'user','content':'Pregunta'}])
    assert str(calls[0].url) == settings.base_url + '/chat/completions'
    payload = json.loads(calls[0].content)
    assert 'JSON' in payload['messages'][0]['content']
    if format == 'none':
        assert 'response_format' not in payload
    else:
        assert payload['response_format']['type'] == format
    if format == 'json_schema':
        assert payload['response_format']['json_schema']['strict'] is True


@pytest.mark.parametrize('provider',['deepseek','mistral','gemini','custom'])
def test_diario_no_entra_en_prompts_remotos(corpus, provider):
    db, _, rag, _ = corpus
    record = add_record(db,'historia-3gp',date(2026,10,2),30,'TEMA PRIVADO DEL DIARIO',notes='NOTAS PRIVADAS DEL DIARIO')
    add_feedback(db,record['id'],what_worked='FEEDBACK PRIVADO DEL DIARIO')
    context = context_for(db,'historia-3gp',30,criteria='Criterio explícito para esta consulta')
    assert context['prior_experience']
    settings = GenerationSettings('modelo',provider=provider,base_url='https://privado.example/v1' if provider == 'custom' else '',num_ctx=16384,max_output_tokens=1536)
    settings = replace(settings,remote_consent=settings.consent_scope)
    generator = SequenceGenerator([proposal()])
    result = ask(db,rag,settings,'Pulso',subject='historia-i',pedagogy_context=context,
                 embedder_factory=FakeEmbedder,generator_factory=lambda _:generator)
    assert result['status'] == 'draft'
    messages = json.dumps(generator.dialogues,ensure_ascii=False)
    for marker in ('TEMA PRIVADO DEL DIARIO','NOTAS PRIVADAS DEL DIARIO','FEEDBACK PRIVADO DEL DIARIO','prior_experience','session_records','session_feedback'):
        assert marker not in messages
    payload = json.loads(generator.dialogues[0][1]['content'])
    assert set(payload['context']).issubset({'group','duration_minutes','teacher_criteria','unit','requirements','repertorio_disponible'})
    assert {'group','duration_minutes','teacher_criteria','unit'}.issubset(set(payload['context']))
    assert 'Criterio explícito' in messages
    local = build_prompt('Pulso',[candidate(corpus)],replace(corpus[3],num_ctx=16384),context)
    assert 'FEEDBACK PRIVADO DEL DIARIO' in json.dumps(local['messages'])


@pytest.mark.parametrize('streaming', [False, True])
@pytest.mark.parametrize('error,expected', [
    ({'message': 'API key not valid. DATO PRIVADO', 'details': [{'reason': 'API_KEY_INVALID'}]}, 'rechaza la clave'),
    ({'message': 'DATO PRIVADO', 'status': 'FAILED_PRECONDITION'}, 'condiciones de acceso'),
    ({'message': 'Invalid reasoning_effort: DATO PRIVADO'}, 'parámetro de razonamiento'),
    ({'message': 'Invalid response_schema: DATO PRIVADO'}, 'esquema de salida'),
    ({'message': 'Model not supported: DATO PRIVADO'}, 'modelo seleccionado'),
    ({'message': 'DATO PRIVADO'}, 'parámetros de la petición'),
    (['DATO PRIVADO'], 'Error de API'),
])
def test_gemini_diagnostico_400_sin_exponer_respuesta(monkeypatch, streaming, error, expected):
    settings = GenerationSettings('gemini-3.8-flash', provider='gemini')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(400, json={'error': error})
    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))
    from docente_ai.generation.errors import ProviderError
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(ProviderError, match=expected) as captured:
            if streaming:
                generator.generate_stream([], lambda _: pytest.fail('No debe emitir texto.'))
            else:
                generator.generate([])
    assert 'DATO PRIVADO' not in str(captured.value)
    assert len(calls) == 1


@pytest.mark.parametrize('streaming', [False, True])
def test_gemini_diagnostico_400_en_array_json_sin_exponer_respuesta(monkeypatch, streaming):
    settings = GenerationSettings('gemini-3.8-flash', provider='gemini')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(400, json=[{
            'error': {'message': 'Invalid reasoning_effort: minimal. DATO PRIVADO', 'status': 'INVALID_ARGUMENT'}
        }])

    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))
    from docente_ai.generation.errors import ProviderError
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(ProviderError, match='parámetro de razonamiento') as captured:
            if streaming:
                generator.generate_stream([], lambda _: pytest.fail('No debe emitir texto.'))
            else:
                generator.generate([])
    assert 'DATO PRIVADO' not in str(captured.value)
    assert len(calls) == 1


@pytest.mark.parametrize('streaming', [False, True])
def test_gemini_diagnostico_404_sin_exponer_respuesta(monkeypatch, streaming):
    settings = GenerationSettings('gemini-3.8-flash', provider='gemini')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404, json={'error': {'message': 'Model not found: DATO PRIVADO'}})

    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))
    from docente_ai.generation.errors import ProviderError
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(ProviderError, match=r'no encuentra el modelo seleccionado \(404\)') as captured:
            if streaming:
                generator.generate_stream([], lambda _: pytest.fail('No debe emitir texto.'))
            else:
                generator.generate([])
    assert 'DATO PRIVADO' not in str(captured.value)
    assert len(calls) == 1


def test_gemini_payload_razonamiento_y_temperatura(monkeypatch):
    set_secret('gemini_api_key', 'clave-simulada')
    payloads = []

    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(valid())}}]})

    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))

    casos = [
        ('gemini-3.8-flash', False, 0.0),
        ('gemini-3.8-flash', True, 0.0),
        ('gemini-3.8-flash', False, 0.4),
        ('gemini-2.5-flash', False, 0.0),
        ('gemini-2.0-flash', False, 0.0),
    ]
    for modelo, think, temp in casos:
        settings = GenerationSettings(modelo, provider='gemini', think=think, temperature=temp)
        settings = replace(settings, remote_consent=settings.consent_scope)
        with OpenAICompatibleGenerator(settings) as generator:
            generator.generate([{'role': 'user', 'content': 'Pregunta'}])

    assert payloads[0]['response_format'] == {'type': 'json_object'}
    assert payloads[0]['reasoning_effort'] == 'low'
    assert 'temperature' not in payloads[0]
    assert payloads[1]['reasoning_effort'] == 'high'
    assert 'temperature' not in payloads[1]
    assert payloads[2]['reasoning_effort'] == 'low'
    assert payloads[2]['temperature'] == 0.4
    assert payloads[3]['reasoning_effort'] == 'low'
    assert payloads[3]['temperature'] == 0.0
    assert 'reasoning_effort' not in payloads[4]
    assert payloads[4]['temperature'] == 0.0


def test_gemini_json_schema_sanea_const_y_objeto_vacio(corpus, monkeypatch):
    db, _, _, _ = corpus
    context = context_for(db, 'historia-3gp', 30, criteria='Criterio explícito')
    settings = GenerationSettings(
        'gemini-3.8-flash', provider='gemini', response_format='json_schema',
        num_ctx=16384, max_output_tokens=4096,
    )
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'sk-' + 'G' * 32)
    esquema_original = deepcopy(pedagogy.RESPONSE_SCHEMA)
    bundle = build_prompt('El pulso', [candidate(corpus)], settings, context)

    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(proposal())}}]})

    original = httpx.Client
    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))

    with OpenAICompatibleGenerator(settings) as generator:
        generator.generate(bundle['messages'])

    assert pedagogy.RESPONSE_SCHEMA == esquema_original
    payload = calls[0]
    assert payload['response_format']['type'] == 'json_schema'
    assert 'strict' not in payload['response_format']['json_schema']
    enviado = payload['response_format']['json_schema']['schema']

    def recorrer(nodo):
        if isinstance(nodo, list):
            for elem in nodo:
                recorrer(elem)
            return
        if not isinstance(nodo, dict):
            return
        assert 'const' not in nodo
        assert 'additionalProperties' not in nodo
        for cota in ('minLength', 'maxLength', 'minItems', 'maxItems'):
            assert cota not in nodo
        if 'enum' in nodo:
            assert nodo.get('type') == 'string'
            assert all(isinstance(v, str) for v in nodo['enum'])
        if nodo.get('type') == 'object':
            assert isinstance(nodo.get('properties'), dict) and nodo['properties']
        for valor in nodo.values():
            recorrer(valor)

    recorrer(enviado)
    comp_props = enviado['properties']['didactic_components']['items']['properties']
    assert 'parametros' not in comp_props
    assert {'tipo', 'actividad'}.issubset(comp_props)
    evidencia_items = enviado['properties']['claims']['items']['properties']['evidence']['items']['anyOf']
    assert evidencia_items[0]['properties']['source_id'] == {'type': 'string', 'enum': ['S1']}
    system_prompt = payload['messages'][0]['content']
    assert 'parametros' in system_prompt
    assert 'additionalProperties' in system_prompt


def test_save_models_ajusta_max_output_tokens_y_conserva_response_format(web, monkeypatch):
    client, ws = web
    res = client.post('/api/models', json={
        'provider': 'gemini',
        'generation': 'gemini-3.8-flash',
        'api_key': 'clave-simulada-gemini',
    })
    assert res.status_code == 200, res.text
    gen_cfg = load_settings(ws.root / 'config/generation.yaml')
    ped_cfg = load_settings(ws.root / 'config/pedagogy.yaml')
    assert gen_cfg.provider == 'gemini'
    assert gen_cfg.model == 'gemini-3.8-flash'
    assert gen_cfg.response_format == 'json_object'
    assert gen_cfg.max_output_tokens >= 4096
    assert ped_cfg.max_output_tokens >= 8192

    res_override = client.post('/api/models', json={
        'provider': 'gemini',
        'generation': 'gemini-3.8-flash',
        'response_format': 'json_schema',
    })
    assert res_override.status_code == 200, res_override.text
    assert client.get('/api/state').json()['provider_info']['response_format'] == 'json_schema'
    assert load_settings(ws.root / 'config/generation.yaml').response_format == 'json_schema'

    ajustes_js = client.get('/assets/js/vistas/ajustes.js').text
    assert 'selectedFmt' in ajustes_js
    assert "option(key, label, '')" not in ajustes_js

    monkeypatch.setattr('docente_ai.web.workspace.OllamaGenerator', FakeGenerator)
    res_local = client.post('/api/models', json={'provider': 'ollama', 'generation': 'gen:1'})
    assert res_local.status_code == 200, res_local.text
    for name in ('generation', 'pedagogy'):
        cfg = load_settings(ws.root / f'config/{name}.yaml')
        assert cfg.provider == 'ollama'
        assert cfg.num_ctx == 6144
        assert cfg.max_output_tokens <= 1536


def test_gemini_json_schema_sanea_enums_cotas_y_multiples_fuentes():
    from docente_ai.generation.prompt import response_schema
    from docente_ai.llm.openai_compatible import _adaptar_esquema_gemini

    assert pedagogy.RESOURCE_ITEM_SCHEMA['anyOf'][1]['properties']['tipo'].get('type') == 'string'

    sources = [
        {'source_id': f'S{i}', 'passages': [{'id': f'quote_{j:03d}', 'text': 'texto'} for j in range(1, 13)]}
        for i in range(1, 17)
    ]
    msgs = [{'role': 'user', 'content': json.dumps({'topic': 'Barroco', 'context': {}, 'sources': sources})}]
    adaptado = _adaptar_esquema_gemini(response_schema(msgs, pedagogy.RESPONSE_SCHEMA))

    def verificar(nodo):
        if isinstance(nodo, list):
            for elem in nodo:
                verificar(elem)
            return
        if not isinstance(nodo, dict):
            return
        for clave in ('additionalProperties', 'minLength', 'maxLength', 'minItems', 'maxItems', 'const'):
            assert clave not in nodo
        if 'enum' in nodo:
            assert nodo.get('type') == 'string'
            assert nodo['enum'] and all(isinstance(v, str) for v in nodo['enum'])
        for val in nodo.values():
            verificar(val)

    verificar(adaptado)
    esperado_ev = {
        'type': 'object',
        'properties': {
            'source_id': {'type': 'string', 'enum': [f'S{i}' for i in range(1, 17)]},
            'quote': {'type': 'string'},
        },
        'required': ['source_id', 'quote'],
    }
    assert adaptado['properties']['claims']['items']['properties']['evidence']['items'] == esperado_ev
    assert adaptado['properties']['visualizations']['items']['properties']['evidence']['items'] == esperado_ev

    selector_adaptado = _adaptar_esquema_gemini({
        'type': 'object',
        'additionalProperties': False,
        'properties': {
            'ids': {'type': 'array', 'maxItems': 6, 'items': {'type': 'integer', 'enum': [0, 1, 2]}},
            'flag': {'const': True},
            'count': {'const': 3},
        },
        'required': ['ids'],
    })
    verificar(selector_adaptado)
    assert selector_adaptado['properties']['ids']['items'] == {'type': 'integer'}
    assert selector_adaptado['properties']['flag'] == {'type': 'boolean'}
    assert selector_adaptado['properties']['count'] == {'type': 'integer'}


@pytest.mark.parametrize('streaming', [False, True])
def test_gemini_json_schema_400_degrada_a_json_object(monkeypatch, streaming):
    from docente_ai.generation.errors import AuthorizationError, ProviderError

    settings = GenerationSettings('gemini-3.8-flash', provider='gemini', response_format='json_schema')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    original = httpx.Client

    # 1) Rechazo de esquema en json_schema degrada una vez a json_object y devuelve resultado válido.
    calls = []

    def handler_fallback(request):
        calls.append(json.loads(request.content))
        if len(calls) == 1:
            return httpx.Response(400, json={'error': {'message': 'Invalid response_schema: DATO PRIVADO'}})
        if streaming:
            evento = json.dumps({'choices': [{'delta': {'content': json.dumps(valid())}, 'finish_reason': 'stop'}]})
            return httpx.Response(200, text=f'data: {evento}\n\ndata: [DONE]\n\n',
                                  headers={'Content-Type': 'text/event-stream'})
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(valid())}}]})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_fallback)))
    chunks = []
    with OpenAICompatibleGenerator(settings) as generator:
        if streaming:
            res = generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], chunks.append)
        else:
            res = generator.generate([{'role': 'user', 'content': 'Pregunta'}])
    assert len(calls) == 2
    assert calls[0]['response_format']['type'] == 'json_schema'
    assert calls[1]['response_format'] == {'type': 'json_object'}
    assert json.loads(res['content'])['status'] == 'answered'
    if streaming:
        assert ''.join(chunks) == res['content']

    # 2) Si también falla tras degradar a json_object, no entra en bucle y oculta el mensaje privado.
    calls_doble_400 = []

    def handler_doble_400(request):
        calls_doble_400.append(json.loads(request.content))
        return httpx.Response(400, json={'error': {'message': 'Invalid response_schema: DATO PRIVADO'}})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_doble_400)))
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(ProviderError, match='esquema de salida') as captured:
            if streaming:
                generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _: pytest.fail('No debe emitir texto.'))
            else:
                generator.generate([{'role': 'user', 'content': 'Pregunta'}])
    assert len(calls_doble_400) == 2
    assert 'DATO PRIVADO' not in str(captured.value)

    # 3) Un 400 distinto de esquema (p. ej. API_KEY_INVALID) no degrada ni reintenta.
    calls_auth = []

    def handler_auth(request):
        calls_auth.append(json.loads(request.content))
        return httpx.Response(400, json={'error': {'message': 'API key not valid. DATO PRIVADO', 'details': [{'reason': 'API_KEY_INVALID'}]}})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_auth)))
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(AuthorizationError, match='rechaza la clave') as captured_auth:
            if streaming:
                generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _: pytest.fail('No debe emitir texto.'))
            else:
                generator.generate([{'role': 'user', 'content': 'Pregunta'}])
    assert len(calls_auth) == 1
    assert 'DATO PRIVADO' not in str(captured_auth.value)


def _sse_body(eventos, *, con_done=True):
    cuerpo = '\n\n'.join('data: ' + json.dumps(ev) for ev in eventos) + '\n\n'
    if con_done:
        cuerpo += 'data: [DONE]\n\n'
    return cuerpo


def test_gemini_stream_sin_finish_reason_acepta_json_completo(monkeypatch):
    settings = GenerationSettings('gemini-3.8-flash', provider='gemini')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    original = httpx.Client
    texto_valido = json.dumps(valid())
    mitad = len(texto_valido) // 2

    # 1) SSE con finish_reason=None en todos los fragmentos y data: [DONE]
    eventos_none = [
        {'choices': [{'delta': {'content': texto_valido[:mitad]}, 'finish_reason': None}]},
        {'choices': [{'delta': {'content': texto_valido[mitad:]}, 'finish_reason': None}],
         'usage': {'prompt_tokens': 100, 'completion_tokens': 40}},
    ]
    for con_done in (True, False):
        monkeypatch.setattr(
            httpx, 'Client',
            lambda **kw: original(**kw, transport=httpx.MockTransport(
                lambda _req: httpx.Response(200, text=_sse_body(eventos_none, con_done=con_done),
                                            headers={'Content-Type': 'text/event-stream'})
            )),
        )
        chunks = []
        with OpenAICompatibleGenerator(settings) as generator:
            res = generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], chunks.append)
        assert res['content'] == texto_valido
        assert ''.join(chunks) == texto_valido
        assert res['metrics']['eval_count'] == 40

    # 2) SSE con delta=None en el evento final con finish_reason='stop'
    eventos_delta_null = [
        {'choices': [{'delta': {'content': texto_valido}, 'finish_reason': None}]},
        {'choices': [{'delta': None, 'finish_reason': 'stop'}]},
    ]
    monkeypatch.setattr(
        httpx, 'Client',
        lambda **kw: original(**kw, transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, text=_sse_body(eventos_delta_null),
                                        headers={'Content-Type': 'text/event-stream'})
        )),
    )
    chunks = []
    with OpenAICompatibleGenerator(settings) as generator:
        res_delta_null = generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], chunks.append)
    assert res_delta_null['content'] == texto_valido

    # 3) Respuesta no streaming de Gemini con finish_reason=None y JSON completo
    monkeypatch.setattr(
        httpx, 'Client',
        lambda **kw: original(**kw, transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={'choices': [{'finish_reason': None, 'message': {'content': texto_valido}}]})
        )),
    )
    with OpenAICompatibleGenerator(settings) as generator:
        res_sync = generator.generate([{'role': 'user', 'content': 'Pregunta'}])
    assert res_sync['content'] == texto_valido


def test_gemini_stream_sin_finish_reason_maneja_truncado_cierre_y_error_en_stream(monkeypatch):
    from docente_ai.generation.errors import GenerationLengthError, NetworkError, ProviderError

    settings = GenerationSettings('gemini-3.8-flash', provider='gemini')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    original = httpx.Client
    monkeypatch.setattr('docente_ai.llm.openai_compatible.time.sleep', lambda _s: None)
    texto_valido = json.dumps(valid())
    parcial = texto_valido[:len(texto_valido) // 2]

    # 1) JSON incompleto + [DONE] sin finish_reason -> GenerationLengthError recuperable
    eventos_trunc = [{'choices': [{'delta': {'content': parcial}, 'finish_reason': None}]}]
    monkeypatch.setattr(
        httpx, 'Client',
        lambda **kw: original(**kw, transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, text=_sse_body(eventos_trunc, con_done=True),
                                        headers={'Content-Type': 'text/event-stream'})
        )),
    )
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(GenerationLengthError) as exc_len:
            generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _c: None)
    assert exc_len.value.content == parcial

    # 2) JSON incompleto + EOF sin [DONE] -> NetworkError sin reintentar avisando texto parcial
    calls_eof_parcial = []

    def handler_eof_parcial(req):
        calls_eof_parcial.append(req)
        return httpx.Response(200, text=_sse_body(eventos_trunc, con_done=False),
                              headers={'Content-Type': 'text/event-stream'})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_eof_parcial)))
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(NetworkError, match='texto parcial'):
            generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _c: None)
    assert len(calls_eof_parcial) == 1

    # 3) Cierre vacío sin finish_reason ni [DONE] -> reintenta una vez y triunfa si la segunda es válida
    calls_vacio = []

    def handler_vacio(req):
        calls_vacio.append(req)
        if len(calls_vacio) == 1:
            return httpx.Response(200, text=_sse_body([{'choices': [{'delta': {}, 'finish_reason': None}]}], con_done=False),
                                  headers={'Content-Type': 'text/event-stream'})
        return httpx.Response(200, text=_sse_body([{'choices': [{'delta': {'content': texto_valido}, 'finish_reason': 'stop'}]}]),
                              headers={'Content-Type': 'text/event-stream'})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_vacio)))
    with OpenAICompatibleGenerator(settings) as generator:
        res_ok = generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _c: None)
    assert len(calls_vacio) == 2
    assert res_ok['content'] == texto_valido
    assert res_ok['metrics']['transport_retries'] == 1

    # 4) Error transitorio en evento SSE antes de emitir texto -> reintenta una vez sin exponer DATO PRIVADO
    calls_err_sse = []

    def handler_err_sse(req):
        calls_err_sse.append(req)
        if len(calls_err_sse) == 1:
            return httpx.Response(200, text=_sse_body([{'error': {'code': 503, 'status': 'UNAVAILABLE', 'message': 'DATO PRIVADO'}}]),
                                  headers={'Content-Type': 'text/event-stream'})
        return httpx.Response(200, text=_sse_body([{'choices': [{'delta': {'content': texto_valido}, 'finish_reason': 'stop'}]}]),
                              headers={'Content-Type': 'text/event-stream'})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_err_sse)))
    with OpenAICompatibleGenerator(settings) as generator:
        res_err_ok = generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _c: None)
    assert len(calls_err_sse) == 2
    assert res_err_ok['content'] == texto_valido

    # Error permanente en evento SSE -> ProviderError sin reintentar ni exponer DATO PRIVADO
    calls_perm_sse = []

    def handler_perm_sse(req):
        calls_perm_sse.append(req)
        return httpx.Response(200, text=_sse_body([{'error': {'code': 400, 'status': 'INVALID_ARGUMENT', 'message': 'DATO PRIVADO'}}]),
                              headers={'Content-Type': 'text/event-stream'})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_perm_sse)))
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(ProviderError) as exc_perm:
            generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _c: None)
    assert len(calls_perm_sse) == 1
    assert 'DATO PRIVADO' not in str(exc_perm.value)

    # 5) [DONE] sin contenido ni finish_reason -> ProviderError explicativo sin bucle
    calls_done_vacio = []

    def handler_done_vacio(req):
        calls_done_vacio.append(req)
        return httpx.Response(200, text=_sse_body([{'choices': [{'delta': {}, 'finish_reason': None}]}], con_done=True),
                              headers={'Content-Type': 'text/event-stream'})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler_done_vacio)))
    with OpenAICompatibleGenerator(settings) as generator:
        with pytest.raises(ProviderError, match='sin contenido ni motivo de cierre'):
            generator.generate_stream([{'role': 'user', 'content': 'Pregunta'}], lambda _c: None)
    assert len(calls_done_vacio) == 1


def test_gemini_usa_peticion_completa_sin_streaming(monkeypatch):
    from docente_ai.generation.live import LiveExecution, generate_live

    assert PRESETS['gemini']['streaming'] is False
    settings = GenerationSettings('gemini-3.8-flash', provider='gemini')
    settings = replace(settings, remote_consent=settings.consent_scope)
    set_secret(settings.secret_name, 'clave-simulada')
    original = httpx.Client
    texto_valido = json.dumps(valid())
    calls = []

    def handler(req):
        calls.append((str(req.url), json.loads(req.content)))
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop', 'message': {'content': texto_valido}}]})

    monkeypatch.setattr(httpx, 'Client', lambda **kw: original(**kw, transport=httpx.MockTransport(handler)))
    eventos = []
    execution = LiveExecution(lambda event, **data: eventos.append((event, data)))

    with OpenAICompatibleGenerator(settings) as generator:
        assert generator.supports_streaming is False
        monkeypatch.setattr(generator, 'generate_stream', lambda *_a: pytest.fail('No debe llamar a generate_stream.'))
        with execution.activate():
            res = generate_live(
                generator,
                [{'role': 'user', 'content': 'Pregunta'}],
                lambda _c: pytest.fail('No debe emitir deltas sin streaming.'),
            )

    assert ('streaming', {'enabled': False}) in eventos
    assert len(calls) == 1
    assert calls[0][0] == settings.base_url + '/chat/completions'
    assert calls[0][1]['stream'] is False
    assert res['content'] == texto_valido


def test_modelo_deepseek_actualizado_requiere_consentimiento_propio(web):
    cliente, espacio = web
    anterior = GenerationSettings('deepseek-chat', provider='deepseek')
    ruta = espacio.root / 'config' / 'generation.yaml'
    import yaml
    ruta.write_text(yaml.safe_dump({'schema_version': 1, 'generation': {
        'provider': 'deepseek', 'model': anterior.model, 'remote_consent': anterior.consent_scope
    }}))
    actual = cliente.get('/api/state').json()['provider_info']
    assert actual['model'] == 'deepseek-flash'
    assert not actual['remote_confirmed']
    assert cliente.post('/api/provider/confirm', json={
        'confirmed': True, 'consent_scope': actual['consent_scope']
    }).status_code == 200
    assert load_settings(ruta).remote_confirmed
