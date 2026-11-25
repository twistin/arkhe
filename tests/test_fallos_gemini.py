"""Fallos observados con Gemini: turnos vacíos (400), JSON cortado al ordenar pasajes y diagnóstico sin datos."""
import json
import logging

import httpx
import pytest

from docente_ai.generation.errors import ProviderError
from docente_ai.generation.settings import GenerationSettings
from docente_ai.llm.openai_compatible import (
    MARCADOR_RESPUESTA_VACIA, OpenAICompatibleGenerator, forma_peticion, mensajes_sin_vacios,
)
from docente_ai.rag.planning import extract_requirements, puntuaciones_rescatadas, rerank


def test_turnos_vacios_no_llegan_al_proveedor():
    mensajes = [{'role': 'system', 'content': 'S'}, {'role': 'user', 'content': 'Pregunta'},
                {'role': 'assistant', 'content': ''}, {'role': 'user', 'content': '  '},
                {'role': 'user', 'content': 'Corrige'}]
    limpios = mensajes_sin_vacios(mensajes)
    assert [m['role'] for m in limpios] == ['system', 'user', 'assistant', 'user']
    assert limpios[2]['content'] == MARCADOR_RESPUESTA_VACIA
    gen = OpenAICompatibleGenerator(GenerationSettings('gemini-3.8-flash', provider='gemini'))
    cuerpo = gen._payload(mensajes)
    assert all(isinstance(m['content'], str) and m['content'].strip() for m in cuerpo['messages'])


def test_forma_de_la_peticion_no_incluye_texto():
    cuerpo = {'model': 'gemini-3.8-flash', 'max_tokens': 3072, 'response_format': {'type': 'json_object'},
              'messages': [{'role': 'system', 'content': 'Secreto del profesor'}, {'role': 'user', 'content': 'ñ'}]}
    forma = forma_peticion(cuerpo)
    assert forma['papeles'] == ['system', 'user'] and forma['bytes_por_turno'] == [20, 2]
    assert forma['response_format'] == 'json_object'
    assert 'Secreto' not in json.dumps(forma)


def test_400_por_turno_vacio_se_explica_y_registra_la_forma(caplog):
    gen = OpenAICompatibleGenerator(GenerationSettings('gemini-3.8-flash', provider='gemini'))
    error = {'error': {'code': 400, 'status': 'INVALID_ARGUMENT',
                       'message': 'Unable to submit request because it has an empty text parameter.'}}
    gen.client = httpx.Client(base_url='https://proveedor.invalid/',
                              transport=httpx.MockTransport(lambda r: httpx.Response(400, json=error)))
    with caplog.at_level(logging.WARNING), pytest.raises(ProviderError, match='turno sin texto'):
        gen._request('POST', 'chat/completions', body={'model': 'gemini-3.8-flash', 'messages': [
            {'role': 'user', 'content': 'Texto privado'}]})
    registro = caplog.text
    assert "'papeles': ['user']" in registro and 'Texto privado' not in registro


def test_puntuaciones_rescatadas_de_json_cortado():
    texto = '{"scores":[{"id":0,"score":3},{"id":1, "score": 1},{"id":7,"score":2},{"id":2,'
    assert puntuaciones_rescatadas(texto, {0, 1, 2}) == {0: 3, 1: 1}
    assert puntuaciones_rescatadas('no es json', {0}) == {}


class Generador:
    """Proveedor falso: responde según la etapa y registra los mensajes recibidos."""
    respuestas = {}
    recibidos = []

    def __init__(self, settings):
        self.settings = settings

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def generate(self, messages):
        type(self).recibidos.append(messages)
        etapa = 'rerank' if 'Score EVERY' in messages[0]['content'] else 'requisitos'
        respuesta = type(self).respuestas[etapa].pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return {'content': respuesta}


def test_relevancia_aprovecha_un_json_cortado():
    Generador.respuestas = {'rerank': ['{"scores":[{"id":0,"score":3},{"id":1,"score":0},{"id":2,']}
    candidatos = [{'chunk_id': f'c{i}', 'text': f'Pasaje {i}.'} for i in range(3)]
    resultados, audit = rerank('tema', candidatos, GenerationSettings('fake:1'), generator_factory=Generador)
    assert audit['fallback_batches'] == 1
    assert [r['chunk_id'] for r in resultados][0] == 'c0'
    assert 'c1' not in [r['chunk_id'] for r in resultados]


def test_reintento_de_requisitos_sin_texto_previo_repite_la_peticion():
    # Una respuesta cortada sin texto no debe reenviarse como turno vacío del asistente.
    from docente_ai.generation.errors import GenerationLengthError
    valido = json.dumps({'requirements': [{'id': 'R1', 'description': 'Explicar el pulso musical', 'type': 'contenido',
                                           'cita_profesor': 'Explicar el pulso musical'}]})
    Generador.recibidos = []
    Generador.respuestas = {'requisitos': [GenerationLengthError('Límite de tokens.', content='', metrics={}), valido]}
    reqs = extract_requirements('El pulso', 'Explicar el pulso musical con ejemplos claros.',
                                GenerationSettings('fake:1'), generator_factory=Generador)
    assert len(reqs) == 1
    assert Generador.recibidos[1] == Generador.recibidos[0]
    assert all(m.get('role') != 'assistant' for m in Generador.recibidos[1])
