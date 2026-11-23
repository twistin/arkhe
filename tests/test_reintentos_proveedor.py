"""Reintentos con espera ante errores transitorios del proveedor (429 y 5xx)."""
import json
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest

from docente_ai.generation.errors import AuthorizationError, NetworkError
from docente_ai.generation.live import LiveExecution
from docente_ai.generation.settings import GenerationSettings
from docente_ai.llm import openai_compatible
from docente_ai.llm.openai_compatible import (
    OpenAICompatibleGenerator, espera_reintento, segundos_retry_after,
)


@pytest.fixture
def pausas(monkeypatch):
    registro = []
    monkeypatch.setattr('docente_ai.llm.openai_compatible.time.sleep', registro.append)
    return registro


def generador(respuestas, provider='gemini', modelo='gemini-3.8-flash'):
    gen = OpenAICompatibleGenerator(GenerationSettings(modelo, provider=provider))
    llamadas = []

    def manejar(request):
        llamadas.append(request)
        return respuestas[min(len(llamadas), len(respuestas)) - 1]()

    gen.client = httpx.Client(base_url='https://proveedor.invalid/', transport=httpx.MockTransport(manejar))
    return gen, llamadas


def ok():
    return httpx.Response(200, json={'choices': [{'message': {'content': '{}'}, 'finish_reason': 'stop'}]})


def estado(codigo, **cabeceras):
    return lambda: httpx.Response(codigo, headers=cabeceras)


def test_503_dos_veces_y_despues_responde(pausas):
    gen, llamadas = generador([estado(503), estado(503), ok])
    assert gen._request('POST', 'chat/completions', body={})['choices']
    assert len(llamadas) == 3
    assert pausas == [2.0, 6.0]
    assert gen.transport_retries == 2


def test_503_persistente_agota_tres_intentos(pausas):
    gen, llamadas = generador([estado(503)])
    with pytest.raises(NetworkError) as error:
        gen._request('POST', 'chat/completions', body={})
    assert len(llamadas) == 3
    mensaje = str(error.value)
    assert 'Gemini' in mensaje and 'HTTP 503' in mensaje and 'tras 3 intentos' in mensaje
    assert 'Ajustes' in mensaje


def test_429_respeta_retry_after_corto(pausas):
    gen, llamadas = generador([estado(429, **{'Retry-After': '10'}), ok])
    gen._request('POST', 'chat/completions', body={})
    assert pausas == [10.0]
    assert len(llamadas) == 2


def test_retry_after_largo_no_bloquea(pausas):
    gen, llamadas = generador([estado(429, **{'Retry-After': '120'}), ok])
    with pytest.raises(NetworkError, match='unos 2 min'):
        gen._request('POST', 'chat/completions', body={})
    assert pausas == [] and len(llamadas) == 1


@pytest.mark.parametrize('codigo', [401, 403])
def test_autorizacion_no_se_reintenta(pausas, codigo):
    gen, llamadas = generador([estado(codigo), ok])
    with pytest.raises(AuthorizationError):
        gen._request('POST', 'chat/completions', body={})
    assert len(llamadas) == 1 and pausas == []


def test_retry_after_en_formato_fecha():
    dentro_de_veinte = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=20), usegmt=True)
    segundos = segundos_retry_after(httpx.Headers({'Retry-After': dentro_de_veinte}))
    assert 15 <= segundos <= 21
    assert segundos_retry_after(httpx.Headers({'Retry-After': 'no-es-una-fecha'})) is None
    assert segundos_retry_after(httpx.Headers({})) is None


def test_espera_reintento():
    assert espera_reintento(0, None) == 2.0
    assert espera_reintento(1, None) == 6.0
    assert espera_reintento(2, None) is None
    assert espera_reintento(0, 4.5) == 4.5
    assert espera_reintento(0, 31) is None


def sse(texto):
    return 'data: ' + json.dumps({'choices': [{'delta': {'content': texto}, 'finish_reason': 'stop'}]}) + '\n\n'


def test_streaming_reintenta_dos_veces_con_espera(pausas):
    respuestas = [estado(503), estado(502), lambda: httpx.Response(200, text=sse('{"status":"abstained","claims":[]}'))]
    gen, llamadas = generador(respuestas, provider='deepseek', modelo='deepseek-chat')
    resultado = gen.generate_stream([], lambda _: None)
    assert len(llamadas) == 3 and pausas == [2.0, 6.0]
    assert resultado['metrics']['transport_retries'] == 2


def test_streaming_saturado_persistente(pausas):
    gen, llamadas = generador([estado(503)], provider='mistral', modelo='mistral-small-latest')
    with pytest.raises(NetworkError, match='Mistral no está disponible o está saturado'):
        gen.generate_stream([], lambda _: None)
    assert len(llamadas) == 3


def test_aviso_de_reintento_en_el_progreso_y_cancelacion(monkeypatch):
    eventos = []
    ejecucion = LiveExecution(lambda evento, **datos: eventos.append((evento, datos)))
    gen, llamadas = generador([estado(503), ok])
    # La espera es cancelable: si el usuario cancela durante la pausa, no hay segundo intento.
    monkeypatch.setattr(ejecucion.cancelled, 'wait', lambda _s: (ejecucion.cancelled.set(), True)[1])
    with ejecucion.activate():
        with pytest.raises(Exception, match='cancelada'):
            gen._request('POST', 'chat/completions', body={})
    assert len(llamadas) == 1
    assert any(e == 'stage' and 'reintento 1 de 2' in d['message'] for e, d in eventos)
