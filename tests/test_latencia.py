"""Latencia y reparaciones acotadas con proveedores falsos, sin acceso a red."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
from threading import Barrier, Lock

import pytest

from docente_ai.generation.live import GenerationCancelled, LiveExecution, current_execution
from docente_ai.generation.prompt import build_prompt, response_schema
from docente_ai.generation.repair import generate_validated
from docente_ai.generation.settings import GenerationSettings
from docente_ai.generation.validation import validate_response
from docente_ai.rag.planning import rerank
from docente_ai.rag.service import EmbeddingsConsultaEnBloque, search
from docente_ai.library.service import authorize_document
from test_generation import corpus, FakeEmbedder, TEXT, run_ask
from test_repair import SequenceGenerator, valid


def candidatos():
    return [{'chunk_id': str(i), 'text': 'Pasaje documental. ' * 150} for i in range(40)]


def test_relevancia_remota_pocos_lotes_concurrentes():
    barrera = Barrier(2, timeout=5)
    bloqueo = Lock()
    evaluados = []
    activos = 0
    maximos = 0

    class Remoto:
        def __init__(self, settings):
            self.settings = settings

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate(self, messages):
            nonlocal activos, maximos
            payload = json.loads(messages[-1]['content'])
            if 'Score EVERY' not in messages[0]['content']:
                return {'content': json.dumps({'ids': [p['id'] for p in payload['passages'][:6]]})}
            assert self.settings.num_ctx == 65536
            with bloqueo:
                activos += 1
                maximos = max(maximos, activos)
            barrera.wait()
            with bloqueo:
                activos -= 1
                evaluados.extend(p['id'] for p in payload['passages'])
            return {'content': json.dumps({'scores': [{'id': p['id'], 'score': 2} for p in payload['passages']]})}

    settings = GenerationSettings('falso', provider='mistral', num_ctx=65536, rerank_parallelism=2)
    resultados, audit = rerank('tema', candidatos(), settings, generator_factory=Remoto)
    assert 1 <= audit['batches'] <= 3
    assert maximos == 2
    assert sorted(evaluados) == list(range(40))
    assert len(resultados) == 6
    assert audit['rerank_calls'] == audit['batches'] + 1


def test_cancelacion_remota_no_arranca_lotes_pendientes():
    llamadas = []
    eventos = []
    execution = LiveExecution(lambda event, **data: eventos.append(event))

    class Cancelador:
        def __init__(self, settings):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate(self, messages):
            assert current_execution() is execution
            llamadas.append(messages)
            execution.cancel()
            return {'content': '{}'}

    with execution.activate(), pytest.raises(GenerationCancelled):
        rerank('tema', candidatos(), GenerationSettings('falso', provider='mistral', num_ctx=16384, rerank_parallelism=1), generator_factory=Cancelador)
    assert len(llamadas) == 1
    assert eventos == ['relevance']


def test_embeddings_compartidos_conservan_autorizacion(corpus):
    db, doc, rag, _ = corpus
    llamadas = []

    class Contador(FakeEmbedder):
        def embed(self, texts, *, query=False):
            llamadas.append(texts)
            return super().embed(texts, query=query)

    bloque = EmbeddingsConsultaEnBloque(Contador(), ['pulso', 'ritmo', 'requisito'])
    primero = search(db, rag, bloque, 'pulso', subject='historia-i', query_variants=['ritmo'])
    esperado = search(db, rag, FakeEmbedder(), 'pulso', subject='historia-i', query_variants=['ritmo'])
    assert primero == esperado
    assert search(db, rag, bloque, 'requisito', subject='historia-i')['results']
    assert llamadas == [['pulso', 'ritmo', 'requisito']]
    authorize_document(db, doc['document_id'], enabled=False)
    assert search(db, rag, bloque, 'pulso', subject='historia-i')['results'] == []


def test_metricas_etapas(corpus):
    run = run_ask(corpus)
    metrics = run['metrics']
    assert set(metrics['stage_seconds']) == {'requirements', 'query_planning', 'retrieval', 'rerank', 'fulfillment', 'generation', 'review'}
    assert len(metrics['stage_seconds']['generation']) == len(metrics['attempts']) == 1
    assert metrics['embedding_calls'] == 1
    assert metrics['rerank_calls'] == 0


@pytest.mark.parametrize('invalido', [False, True])
def test_parche_evidencia_aislada_y_respaldo_completo(invalido):
    documento = valid()
    documento['claims'] = [deepcopy(documento['claims'][0]) for _ in range(5)]
    for claim in documento['claims']:
        claim['evidence'] = [deepcopy(claim['evidence'][0]) for _ in range(5)]
    correcto = deepcopy(documento)
    documento['claims'][4]['evidence'][4]['quote'] = 'quote_999'
    parche = {'claims[4].evidence': correcto['claims'][4]['evidence']}
    if invalido:
        parche['claims[0].text'] = 'Cambio no autorizado'
    generator = SequenceGenerator([documento, parche, correcto])
    evidence = [{'source_id': 'S1', 'text': TEXT, 'category': 'documental'}]
    messages = build_prompt('pulso', [{**evidence[0], 'chunk_id': 'c'}], GenerationSettings('falso', num_ctx=32768))['messages']
    metrics = {}
    dialogos = []
    resultado, raw = generate_validated(generator, messages, lambda content, **kwargs: validate_response(content, evidence), metrics,
                                       check=lambda: None, report=lambda _: None, on_dialogue=lambda d: dialogos.append(deepcopy(d)))
    assert resultado['status'] == 'answered'
    esperado = deepcopy(correcto)
    for claim in esperado['claims']:
        for item in claim['evidence']:
            item['quote'] = TEXT
    assert resultado == esperado
    assert json.loads(raw) == correcto
    assert len(generator.dialogues) == (3 if invalido else 2)
    schema = response_schema(generator.dialogues[1])
    assert list(schema['properties']) == ['claims[4].evidence']
    assert 'quote_999' not in json.dumps(schema)
    if invalido:
        assert 'claims' in response_schema(generator.dialogues[2])['properties']
        assert 'patch_schema' in dialogos[-1][-3]['content']


def test_cronologia_rechaza_boecio_antes_de_agustin():
    from docente_ai.agents.pedagogy import validar_soluciones_cronologicas
    data = {'plan': {'activities': [{'title': 'Línea temporal', 'solution': 'Boecio (480-524), San Agustín (354-430).'}]}}
    with pytest.raises(Exception, match='invierte el orden'):
        validar_soluciones_cronologicas(data, {})
    data['plan']['activities'][0]['solution'] = 'San Agustín, Boecio.'
    validar_soluciones_cronologicas(data, {'recursos_disponibles': {'R1': {'tipo': 'linea_temporal', 'hitos': []}}})
    assert data['plan']['activities'][0]['solution'] == 'San Agustín, Boecio.\n\nOrden y fechas: ver la línea temporal de la guía'
    assert 'R1' not in data['plan']['activities'][0]['solution']


@pytest.mark.parametrize('proveedor,modelo,formato', [
    ('mistral', None, 'json_schema'),
    ('gemini', None, 'json_object'),
    ('deepseek', 'deepseek-reasoner', 'none'),
    ('ollama', 'modelo:local', ''),
])
def test_evaluacion_respeta_preset(proveedor, modelo, formato):
    import importlib.util
    spec = importlib.util.spec_from_file_location('evaluacion_latencia', Path(__file__).resolve().parents[1] / 'scripts/run_eval.py')
    evaluacion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evaluacion)
    configurar_generacion_evaluacion = evaluacion.configurar_generacion_evaluacion
    from docente_ai.llm.presets import PRESETS
    settings = configurar_generacion_evaluacion(GenerationSettings('falso'), proveedor, modelo, False)
    assert settings.provider == proveedor
    assert settings.model == (modelo or next(iter(PRESETS[proveedor]['models']), 'falso'))
    assert settings.response_format == formato
    assert settings.base_url == PRESETS[proveedor]['base_url']
    assert settings.data_residency == PRESETS[proveedor]['data_residency']


def test_planning_reserva_margen_gemini_y_registra_fallback():
    from docente_ai.rag.planning import extract_requirements, plan_queries, rerank

    settings = GenerationSettings('gemini-3.8-flash', provider='gemini', num_ctx=8192, rerank_parallelism=2)
    vistos = {'queries': [], 'requirements': [], 'rerank': []}

    class FakeGeminiPlanning:
        def __init__(self, s):
            self.settings = s

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def generate(self, messages):
            sys_txt = messages[0]['content']
            user_txt = messages[-1]['content']
            if 'multilingual search queries' in sys_txt:
                vistos['queries'].append(self.settings.max_output_tokens)
                return {'content': json.dumps({'queries': ['pulso musical', 'musical pulse']})}
            if 'planificador docente riguroso' in sys_txt:
                vistos['requirements'].append(self.settings.max_output_tokens)
                return {'content': json.dumps({'requirements': [{
                    'id': 'R1', 'description': 'Explicar el pulso musical',
                    'type': 'contenido', 'cita_profesor': 'Explicar el pulso musical',
                }]})}
            vistos['rerank'].append(self.settings.max_output_tokens)
            payload = json.loads(user_txt)
            if any('Pasaje 0.' in p['text'] for p in payload['passages']):
                raise RuntimeError('Fallo simulado en lote 0')
            return {'content': json.dumps({'scores': [{'id': p['id'], 'score': 3} for p in payload['passages']]})}

    queries = plan_queries('El pulso', settings, generator_factory=FakeGeminiPlanning)
    assert queries == ['pulso musical', 'musical pulse']
    assert vistos['queries'] == [2048]

    reqs = extract_requirements('El pulso', 'Explicar el pulso musical con ejemplos claros.', settings, generator_factory=FakeGeminiPlanning)
    assert len(reqs) == 1
    assert vistos['requirements'] == [3072]

    cands = [{'chunk_id': f'c{i}', 'text': f'Pasaje {i}. ' + ('x' * 2500)} for i in range(2)]
    res, audit = rerank('El pulso', cands, settings, limit=6, generator_factory=FakeGeminiPlanning)
    assert len(res) == 2
    assert all(m >= 2048 for m in vistos['rerank'])
    assert audit['batches'] == 2
    assert audit['fallback_batches'] == 1


def test_busqueda_requisitos_comparte_embeddings(corpus):
    from docente_ai.agents.pedagogy import context_for
    from test_pedagogy import proposal
    from test_generation import FakeGenerator
    llamadas = []

    class Contador(FakeEmbedder):
        def embed(self, texts, *, query=False):
            llamadas.append(texts)
            return super().embed(texts, query=query)

    corpus = (*corpus[:3], replace(corpus[3], num_ctx=32768, max_output_tokens=2048))
    context = context_for(corpus[0], 'historia-3gp', 30)
    context['requirements'] = [{'id': 'R1', 'description': 'Explicar el pulso', 'cita_profesor': 'pulso'}]
    run = run_ask(corpus, embedder_factory=Contador, pedagogy_context=context,
                  generator_factory=lambda settings: FakeGenerator(settings, response=proposal()))
    assert run['status'] == 'draft'
    assert llamadas == [['¿Qué es el pulso?', '¿Qué es el pulso? Explicar el pulso']]
    assert run['metrics']['embedding_calls'] == 1


def test_autor_solicitado_omitido_tres_intentos_produce_borrador(corpus):
    from docente_ai.agents.pedagogy import context_for
    from test_pedagogy import proposal
    corpus = (*corpus[:3], replace(corpus[3], num_ctx=32768, max_output_tokens=2048))
    context = context_for(corpus[0], 'historia-3gp', 30, criteria='Incluir a Platón')
    context['requirements'] = [
        {'id': 'R1', 'description': 'Incluir a Platón'},
        {'id': 'R2', 'description': 'Explicar el pulso'},
    ]
    respuesta = proposal()
    respuesta['coverage'].append({'requirement_id': 'R2', 'status': 'cubierto', 'claim_ids': [1]})
    generator = SequenceGenerator([respuesta, respuesta, respuesta])
    run = run_ask(corpus, pedagogy_context=context, generator_factory=lambda _: generator)
    assert run['status'] == 'draft'
    assert len(generator.dialogues) == 3
    result = run['result']
    assert result['coverage'][0]['status'] == 'parcial'
    assert result['coverage'][1]['status'] == 'cubierto'
    assert 'Platón' in result['coverage'][0]['note']
    assert 'Platón' in result['plan']['observations']
    assert any('Platón' in aviso for aviso in result['warnings'])
