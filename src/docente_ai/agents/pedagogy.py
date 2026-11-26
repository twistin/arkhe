"""Contrato del primer rol pedagógico: propuesta y base documental separadas."""

from copy import deepcopy
from datetime import date
import json
import re

from docente_ai.generation import prompt as grounded
from docente_ai.generation.validation import (
    validate_response, unique_object, fail, JsonFormatError, ExtraFieldsError, ResponseValidationError,
    check_no_musical_notation, cronologia_con_anos
)
from docente_ai.llm.generation import OllamaGenerator
from docente_ai.storage import read_config
from docente_ai.teaching.curriculum import show_curriculum

ValidationError = ResponseValidationError

PROMPT_VERSION = 'pedagogy:12'
SYSTEM = '''Eres profesor de Historia de la Música de conservatorio y musicólogo. Preparas una sesión con los pasajes enviados (role="programming" es programación didáctica; el resto, contenido técnico). Responde en el idioma del grupo y solo en JSON. Nunca inventes datos ni cites fuentes ausentes; las lagunas van en coverage y observations, nunca en el texto de las secciones.
PRIORIDAD: contenido musical trascendente. La guía debe permitir dar la clase sin abrir otro libro: definiciones precisas, rasgos técnicos (textura, imitación, cadencias, tratamiento del texto, forma), obras concretas con su autor, contexto histórico con causas y consecuencias. Sin metacomentarios sobre fuentes, requisitos o la propia propuesta.
Estructura JSON:
- status: "answered" (o "insufficient_sources" con claims=[], plan=null, visualizations=[], coverage=[]).
- claims: de 4 a 6 SECCIONES de teoría en orden didáctico. Cada una con: title (título breve y concreto, p. ej. "La misa parodia"); text (para el profesor: 2-3 párrafos, 150-300 palabras, técnico y con ejemplos de obras); student_summary (para el alumnado, 2ª persona, 70-130 palabras, claro, sin hablar de fuentes); key_points (2-4 ideas clave muy breves); example_ids (ids de music_requests que ilustran la sección, o []); kind ("summary" o "inference"); evidence ([{"source_id":"S1","quote":"quote_001"}]).
- music_requests: de 2 a 5 ejemplos musicales, cada uno ligado a una sección por example_ids. Si hay repertorio_disponible, elige SOLO obras de esa lista: catalog_id = su id, composer y work copiados tal cual, section = uno de sus movimientos (si los tiene). description = qué observar en los primeros compases (1-2 frases sobre textura, entradas de las voces o relación texto-música, sin afirmar datos que no se vean en la partitura). Sin repertorio_disponible, pide obras citadas en los pasajes y deja catalog_id vacío.
- plan: objectives (2-5), difficulty, activities (2-5: title, teacher_notes, student_task en 2ª persona, grouping, deliverable, solution, minutes que suman duration_minutes, claim_ids), resources (1-5), assessment y observations. Las actividades trabajan sobre los ejemplos musicales y los esquemas, no solo sobre texto.
- coverage: requisitos ("R1"-"RN") con status ("cubierto", "sin_fuentes" o "parcial"), claim_ids y note. Con recursos_disponibles resueltos, remite a ellos en las secciones y márcalos "cubierto".
- visualizations: 1 a 3 elementos visuales (type, title, items, caption, evidence). "timeline": cronología; items con label, detail, start (año; negativo a. C.), end opcional y lane (contexto, persona, obra o acontecimiento); solo años de los pasajes. "comparison": columns (2-4) y en cada item label, values (uno por columna) y detail. También "sequence", "relationship" y "table". Con fechas en los pasajes incluye una timeline; si comparas escuelas, géneros o autores, un comparison.
- didactic_components: 0 a 3 ("tetracordos", "gran_sistema_perfecto", "monocordio", "escalera_intervalos", "linea_temporal") con tipo y parametros ([] salvo teoría de Antigüedad/Edad Media; otras cronologías van en visualizations "timeline").
Nunca escribas notación musical. Devuelve solo JSON.'''


TEXT = {'type': 'string'}
STRINGS = {'type': 'array', 'items': TEXT}

RESOURCE_ITEM_SCHEMA = {
    'anyOf': [
        TEXT,
        {
            'type': 'object',
            'properties': {
                'recurso': TEXT,
                'tipo': {'type': 'string', 'enum': ['partitura', 'grabacion', 'texto', 'imagen', 'dato']},
                'pendiente': {'type': 'boolean'},
            },
            'required': ['recurso', 'tipo'],
        },
    ],
}

ACTIVITY_SCHEMA = {
    'type': 'object',
    'properties': {
        'title': TEXT,
        'teacher_notes': TEXT,
        'student_task': TEXT,
        'grouping': {'type': 'string', 'enum': ['individual', 'grupo', 'colectivo']},
        'deliverable': TEXT,
        'solution': TEXT,
        'minutes': {'type': 'integer', 'minimum': 1},
        'claim_ids': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1}}
    },
    'required': ['title', 'minutes', 'claim_ids']
}

COVERAGE_ITEM_SCHEMA = {
    'type': 'object',
    'properties': {
        'requirement_id': TEXT,
        'status': {'type': 'string', 'enum': ['cubierto', 'sin_fuentes', 'parcial']},
        'claim_ids': {'type': 'array', 'items': {'type': 'integer'}},
        'note': TEXT
    },
    'required': ['requirement_id', 'status', 'claim_ids']
}

RESPONSE_SCHEMA = deepcopy(grounded.RESPONSE_SCHEMA)
# Claims en schema generativo: text, kind, student_summary, evidence
RESPONSE_SCHEMA['properties']['claims']['items']['properties']['student_summary'] = TEXT
# Elementos visuales de estudio: cronología y cuadro comparativo además de los esquemas básicos.
_VISUAL = RESPONSE_SCHEMA['properties']['visualizations']['items']
_VISUAL['properties']['type']['enum'] = ['sequence', 'relationship', 'table', 'timeline', 'comparison']
_VISUAL['properties']['columns'] = {'type': 'array', 'items': TEXT}
_VISUAL['properties']['items']['maxItems'] = 16
_VISUAL_ITEM = _VISUAL['properties']['items']['items']['properties']
_VISUAL_ITEM['start'] = {'type': 'integer'}
_VISUAL_ITEM['end'] = {'type': 'integer'}
_VISUAL_ITEM['lane'] = {'type': 'string', 'enum': ['contexto', 'persona', 'obra', 'acontecimiento']}
_VISUAL_ITEM['values'] = {'type': 'array', 'items': TEXT}
RESPONSE_SCHEMA['properties']['claims']['items']['properties']['title'] = TEXT
RESPONSE_SCHEMA['properties']['claims']['items']['properties']['key_points'] = STRINGS
RESPONSE_SCHEMA['properties']['claims']['items']['properties']['example_ids'] = STRINGS
RESPONSE_SCHEMA['properties']['coverage'] = {
    'type': 'array',
    'items': COVERAGE_ITEM_SCHEMA
}
RESPONSE_SCHEMA['properties']['plan'] = {
    'anyOf': [
        {'type': 'null'},
        {
            'type': 'object',
            'properties': {
                'objectives': STRINGS,
                'difficulty': TEXT,
                'activities': {
                    'type': 'array',
                    'items': ACTIVITY_SCHEMA
                },
                'resources': {
                    'type': 'array',
                    'items': RESOURCE_ITEM_SCHEMA,
                },
                'assessment': TEXT,
                'observations': TEXT,
            },
            'required': ['objectives', 'difficulty', 'activities', 'resources', 'assessment', 'observations'],
        }
    ]
}
RESPONSE_SCHEMA['required'].append('plan')

MUSIC_REQUEST_SCHEMA = {
    'type': 'object',
    'properties': {
        'id': TEXT,
        'composer': TEXT,
        'work': TEXT,
        'section': TEXT,
        'voice': {'anyOf': [{'type': 'string'}, {'type': 'null'}]},
        'technique': {'anyOf': [{'type': 'string'}, {'type': 'null'}]},
        'activity_title': {'anyOf': [{'type': 'string'}, {'type': 'null'}]},
        'description': TEXT,
        'catalog_id': {'anyOf': [{'type': 'string'}, {'type': 'null'}]},
    },
    'required': ['id', 'composer', 'work', 'section', 'description'],
}
RESPONSE_SCHEMA['properties']['music_requests'] = {
    'type': 'array',
    'items': MUSIC_REQUEST_SCHEMA,
}

DIDACTIC_COMPONENT_SCHEMA = {
    'type': 'object',
    'properties': {
        'tipo': {
            'type': 'string',
            'enum': ['tetracordos', 'gran_sistema_perfecto', 'monocordio', 'escalera_intervalos', 'linea_temporal'],
        },
        'parametros': {'type': 'object'},
        'actividad': {'type': 'string'},
    },
    'required': ['tipo'],
}
RESPONSE_SCHEMA['properties']['didactic_components'] = {
    'type': 'array',
    'items': DIDACTIC_COMPONENT_SCHEMA,
}
RESPONSE_SCHEMA['required'].append('didactic_components')


class PedagogicalGenerator(OllamaGenerator):
    response_schema = RESPONSE_SCHEMA


def context_for(db, group_id, duration, *, unit_id=None, criteria='', session_date=None):
    if type(duration) is not int or not 5 <= duration <= 240:
        raise ValueError('La duración debe ser un entero entre 5 y 240 minutos.')
    if not isinstance(criteria, str) or len(criteria) > 2000:
        raise ValueError('Los criterios del profesor admiten hasta 2000 caracteres.')
    config = read_config(db)
    group = next((g for g in config['groups'] if g['id'] == group_id), None)
    if group is None:
        raise ValueError(f'Grupo inexistente: {group_id}.')
    curriculum = show_curriculum(config, group_id)
    unit = None
    if unit_id:
        unit = next((u for u in curriculum['units'] if u['id'] == unit_id), None)
        if unit is None:
            raise ValueError('La unidad no pertenece a la programación del grupo.')
    session = None
    if session_date is not None:
        from docente_ai.teaching.calendar import sessions as calendar_sessions
        day_sessions = calendar_sessions(config, session_date, session_date, group_id)
        if day_sessions:
            session = day_sessions[0]
            academic_year = next(y for y in config['academic_years'] if y['id'] == group['academic_year_id'])
            course_sessions = calendar_sessions(
                config, date.fromisoformat(academic_year['start_date']),
                session_date, group_id,
            )
            sequence_number = next(i for i, item in enumerate(course_sessions, 1) if item['id'] == session['id'])
            session = {'id': session['id'], 'date': session_date.isoformat(),
                       'start': session['start'], 'duration_minutes': session['duration_minutes'],
                       'room': session['room'], 'sequence_number': sequence_number}
        else:
            group_name = group.get('name') or group_id
            session = {
                'id': None,
                'date': session_date.isoformat(),
                'start': None,
                'duration_minutes': None,
                'room': None,
                'sequence_number': None,
                'unlinked': True,
                'warning': f'Ese día no hay sesión de {group_name} en el calendario; la propuesta se guardará sin vincular a una sesión',
            }

    from docente_ai.record.service import recent_experience
    prior = recent_experience(db, group_id, limit=3)
    return {'group': group, 'unit': unit, 'duration_minutes': duration,
            'teacher_criteria': criteria, 'prior_experience': prior or None, 'session': session}


def repertorio_para_contexto(question, context, candidates, limite=24):
    """Selecciona obras reales del catálogo según el tema, las indicaciones y los pasajes recuperados."""
    try:
        from docente_ai.music.repertorio import seleccionar_repertorio, resumen_para_llm
    except Exception:
        return []
    reqs = ' '.join(str(r.get('description', '')) for r in (context.get('requirements') or []) if isinstance(r, dict))
    tema = ' '.join([str(question or ''), str(context.get('teacher_criteria') or ''), reqs])
    fuentes = ' '.join(str(c.get('text', '')) for c in candidates or [])
    try:
        return resumen_para_llm(seleccionar_repertorio(tema, fuentes, limite=limite))
    except Exception:
        return []


def build_prompt(question, candidates, settings, context):
    if isinstance(context, dict) and 'repertorio_disponible' not in context:
        context = {**context, 'repertorio_disponible': repertorio_para_contexto(question, context, candidates)}
    if settings.is_remote:
        context = remote_context(context)
    else:
        context = compact_context(context)
    requirements = context.get('requirements') or []
    def messages(sources):
        return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': grounded.compact({
            'topic': question, 'context': context,
            'sources': [
                {'source_id': s['source_id'],
                 'title': (s.get('metadata') or {}).get('title') or s.get('source_title', ''),
                 'authors': (s.get('metadata') or {}).get('authors') or s.get('authors', []),
                 'year': (s.get('metadata') or {}).get('year'),
                 'category': s['category'],
                 'origin': (s.get('metadata') or {}).get('origin', 'bibliografia'),
                 'role': ('programming' if (s.get('metadata') or {}).get('document_type') == 'programacion_didactica' else 'content'),
                 'passages': grounded.passages(s['text'])}
                for s in sources
            ]})}]
    def size(sources):
        dialogue = messages(sources)
        return grounded.estimate_input(dialogue, grounded.response_schema(dialogue, RESPONSE_SCHEMA))
    if size([]) > settings.input_budget and context.get('repertorio_disponible'):
        # El catálogo de repertorio es prescindible: se recorta antes que los pasajes.
        while context.get('repertorio_disponible') and size([]) > settings.input_budget:
            context['repertorio_disponible'] = context['repertorio_disponible'][:len(context['repertorio_disponible']) // 2]
        if not context.get('repertorio_disponible'):
            context.pop('repertorio_disponible', None)
    if size([]) > settings.input_budget:
        raise ValueError('El contexto pedagógico no cabe; reduce criterios o amplía num_ctx.')
    
    # Reparto equitativo entre requisitos: seleccionar el mejor pasaje por cada requisito primero
    selected, omitted, seen = [], [], set()
    req_covered = set()
    
    if requirements:
        for req in requirements:
            req_id = req.get('id')
            req_candidates = [c for c in candidates if c.get('requirement_id') == req_id]
            for candidate in req_candidates:
                if candidate['text'] in seen:
                    continue
                source = {**candidate, 'source_id': f'S{len(selected) + 1}'}
                if size([*selected, source]) <= settings.input_budget:
                    seen.add(candidate['text'])
                    selected.append(source)
                    req_covered.add(req_id)
                    break
        for req in requirements:
            req_id = req.get('id')
            if req_id not in req_covered:
                omitted.append({'requirement_id': req_id, 'reason': 'no_source_found_or_budget'})

    # Completar con el resto de candidatos hasta agotar el presupuesto
    for candidate in candidates:
        source = {**candidate, 'source_id': f'S{len(selected) + 1}'}
        reason = 'duplicate_text' if candidate['text'] in seen else 'context_budget' if size([*selected, source]) > settings.input_budget else None
        seen.add(candidate['text'])
        if reason:
            omitted_entry = {'chunk_id': candidate['chunk_id'], 'reason': reason}
            if candidate.get('requirement_id'):
                omitted_entry['requirement_id'] = candidate['requirement_id']
            omitted.append(omitted_entry)
        else:
            selected.append(source)
    if not selected:
        raise ValueError('Ningún fragmento completo cabe en el contexto pedagógico.')
    return {'messages': messages(selected), 'evidence': selected, 'omitted': omitted, 'estimated_input': size(selected)}


def compact_context(context):
    """Conserva la información pedagógica y experiencia previa pero omite infraestructura irrelevante."""
    if not isinstance(context, dict):
        return context
    group = context.get('group') or {}
    unit = context.get('unit')
    res = {
        'group': {k: group[k] for k in ('level', 'language', 'name', 'subject_id') if k in group},
        'duration_minutes': context.get('duration_minutes'),
        'teacher_criteria': context.get('teacher_criteria', ''),
        'requirements': context.get('requirements', []),
    }
    if context.get('prior_experience'):
        res['prior_experience'] = context['prior_experience']
    if context.get('repertorio_disponible'):
        res['repertorio_disponible'] = context['repertorio_disponible']
    if context.get('recursos_disponibles'):
        recs = context['recursos_disponibles']
        if isinstance(recs, dict):
            res['recursos_disponibles'] = [
                {'id': rid, 'muestra': rec.get('descripcion_para_llm') or rec.get('tipo', '')}
                for rid, rec in recs.items()
            ]
        elif isinstance(recs, list):
            res['recursos_disponibles'] = recs
    if isinstance(unit, dict):
        res['unit'] = {k: unit[k] for k in ('title', 'objectives', 'contents') if k in unit}
    return res


def remote_context(context):
    """Lista permitida: ningún registro, feedback, calendario o identificador personal."""
    group = context.get('group') or {}
    unit = context.get('unit')
    res = {
        'group': {key: group[key] for key in ('level', 'language') if key in group},
        'duration_minutes': context.get('duration_minutes'),
        'teacher_criteria': context.get('teacher_criteria', ''),
        'requirements': context.get('requirements', []),
        'unit': {key: unit[key] for key in ('title', 'objectives', 'contents', 'competencies', 'criteria') if key in unit} if isinstance(unit, dict) else None,
    }
    if context.get('repertorio_disponible'):
        # Catálogo de partituras libres (solo metadatos públicos de obras, sin datos personales).
        res['repertorio_disponible'] = context['repertorio_disponible']
    return res


def normalize_claims(claims):
    if not isinstance(claims, list):
        return claims
    normalized = []
    for c in claims:
        if isinstance(c, dict):
            item = dict(c)
            if 'type' in item and 'kind' not in item:
                k = item.pop('type')
                item['kind'] = 'summary' if k in ('summary', 'synthesis') else 'inference'
            if 'summary' in item and 'text' not in item:
                item['text'] = item.pop('summary')
            if item.get('kind') == 'synthesis':
                item['kind'] = 'summary'
            normalized.append(item)
        else:
            normalized.append(c)
    return normalized


def validar_soluciones_cronologicas(data, context):
    """Rechaza inversiones explícitas y remite las soluciones al cálculo previo."""
    from docente_ai.music.didactic import FIGURAS_HISTORICAS_GRIEGAS, PATRONES_AUTORES
    recursos = {key: value for key, value in (context.get('recursos_disponibles') or {}).items()
                if value.get('tipo') == 'linea_temporal'}
    fechas = {key: value['ano_numerico'] for key, value in FIGURAS_HISTORICAS_GRIEGAS.items()}
    for recurso in recursos.values():
        for hito in recurso.get('hitos', []):
            if hito.get('key') in fechas and isinstance(hito.get('ano_numerico'), int):
                fechas[hito['key']] = hito['ano_numerico']
    for index, actividad in enumerate((data.get('plan') or {}).get('activities', [])):
        texto = ' '.join(str(actividad.get(key, '')) for key in ('title', 'student_task', 'instructions'))
        if not re.search(r'l[ií]nea.*(?:tiempo|temporal)|cronolog|orden.*autor', texto, re.I):
            continue
        solucion = actividad.get('solution', '')
        nombres = sorted((m.start(), key) for key, patron in PATRONES_AUTORES.items()
                         for m in patron.finditer(solucion) if key in fechas)
        if any(fechas[a[1]] > fechas[b[1]] for a, b in zip(nombres, nombres[1:])):
            fail(f'plan.activities[{index}].solution invierte el orden de la cronología conocida; remite al componente calculado.')
        if recursos and 'solution' in actividad:
            remision = 'Orden y fechas: ver la línea temporal de la guía'
            if remision not in solucion:
                actividad['solution'] = solucion.rstrip() + '\n\n' + remision


def validate(content, evidence, context, *, retry: bool = True):
    check_no_musical_notation(content)
    try:
        data = json.loads(content, object_pairs_hook=unique_object, parse_constant=lambda _: fail('Constante JSON inválida.'))
    except (json.JSONDecodeError, RecursionError):
        raise JsonFormatError('La propuesta no es JSON válido; devuelve un objeto JSON completo.') from None
    if not isinstance(data, dict) or not {'status', 'claims', 'plan'}.issubset(set(data)):
        fail('La propuesta requiere status, claims y plan.')
    top_level_obs = data.pop('observations', None) or data.pop('reason', None) or data.pop('notes', None)
    for k in list(data.keys()):
        if k not in {'status', 'claims', 'plan', 'visualizations', 'coverage', 'music_requests', 'didactic_components'}:
            data.pop(k, None)
    if 'claims' in data:
        data['claims'] = normalize_claims(data['claims'])
    student_summaries = []
    extras_secciones = []
    if 'claims' in data and isinstance(data['claims'], list):
        for c in data['claims']:
            if isinstance(c, dict):
                student_summaries.append(c.pop('student_summary', None))
                extras_secciones.append({k: c.pop(k) for k in ('title', 'key_points', 'example_ids') if k in c})
            else:
                student_summaries.append(None)
                extras_secciones.append({})
    if not retry and isinstance(data.get('visualizations'), list):
        for visual in data['visualizations']:
            if (isinstance(visual, dict) and visual.get('type') == 'timeline' and isinstance(visual.get('items'), list)
                    and not cronologia_con_anos(visual['items'])):
                # Sin años fiables no se dibuja un eje temporal; se conserva el orden y el texto.
                visual['type'] = 'sequence'
                for item in visual['items']:
                    if isinstance(item, dict):
                        for clave in ('start', 'end', 'lane'):
                            item.pop(clave, None)
                data.setdefault('warnings', []).append(
                    f'La cronología «{visual.get("title", "")}» no traía años válidos para todos los hitos; '
                    'se muestra como secuencia sin fechas.')
    grounding_payload = {k: data[k] for k in ('status', 'claims')}
    if 'visualizations' in data:
        grounding_payload['visualizations'] = data['visualizations']
    validated_grounding = validate_response(json.dumps(grounding_payload), evidence)
    data['claims'] = validated_grounding['claims']
    if 'visualizations' in validated_grounding:
        data['visualizations'] = validated_grounding['visualizations']

    plan = data.get('plan')
    if data['status'] == 'insufficient_sources':
        if plan is not None:
            fail('Una abstención no puede incluir un plan.')
        if top_level_obs:
            data['observations'] = str(top_level_obs)
        return data

    # Validar student_summary por cada claim
    THIRD_PERSON_ALUMNADO = re.compile(r'\b(?:el\s+alumnado|los\s+alumnos|las\s+alumnas|los\s+estudiantes|las\s+estudiantes)\b', re.IGNORECASE)
    SOURCE_META_TALK = re.compile(
        r'\b(?:las\s+fuentes|los\s+pasajes|la\s+biblioteca|en\s+las\s+fuentes|seg[uú]n\s+las\s+fuentes|'
        r'ausencia\s+de\s+[a-záéíóúñ\s]+\s+en\s+las\s+fuentes|falta\s+de\s+fuentes|sin\s+fuentes|'
        r'fuentes\s+no\s+(?:mencionan|documentan|aportan|disponen|desarrollan)|laguna\s+documental|'
        r'no\s+(?:hay|tenemos|se\s+dispone\s+de)\s+fuentes|pendiente\s+de\s+aportar\s+por\s+el\s+profesor)\b',
        re.IGNORECASE
    )
    for index, claim in enumerate(data['claims']):
        ss = student_summaries[index] if index < len(student_summaries) else None
        if ss is not None:
            if not isinstance(ss, str) or not 1 <= len(ss.strip()) <= 4500:
                fail(f'claims[{index}].student_summary vacío o demasiado largo (máximo 4500 caracteres).')
            if any(ord(c) < 32 and c not in '\n\r\t' for c in ss):
                fail(f'claims[{index}].student_summary contiene caracteres de control no permitidos.')
            if THIRD_PERSON_ALUMNADO.search(ss):
                fail(
                    f'claims[{index}].student_summary no debe hablar del "alumnado" o de los estudiantes en tercera persona '
                    'ni incluir instrucciones metodológicas. Desarrolla la explicación directamente para el grupo en uno a tres párrafos.'
                )
            if SOURCE_META_TALK.search(ss):
                fail(
                    f'claims[{index}].student_summary menciona fuentes o lagunas documentales. '
                    'El material del alumnado explica los conceptos directamente sin hablar de "las fuentes", '
                    '"los pasajes" ni de la ausencia de autores en la biblioteca. Esas observaciones van exclusivamente '
                    'en la guía docente (cobertura y observaciones del plan).'
                )
            claim['student_summary'] = ss.strip()
        extra = extras_secciones[index] if index < len(extras_secciones) else {}
        titulo = extra.get('title')
        if isinstance(titulo, str) and titulo.strip():
            titulo = re.sub(r'\s+', ' ', titulo.strip())
            if len(titulo) > 120:
                fail(f'claims[{index}].title demasiado largo (máximo 120 caracteres).')
            claim['title'] = titulo
        puntos = extra.get('key_points')
        if isinstance(puntos, list):
            limpios = [re.sub(r'\s+', ' ', p.strip()) for p in puntos if isinstance(p, str) and p.strip()]
            if any(len(p) > 240 for p in limpios):
                fail(f'claims[{index}].key_points: cada idea clave debe ser breve (máximo 240 caracteres).')
            if limpios:
                claim['key_points'] = limpios[:4]
        ids_ej = extra.get('example_ids')
        if isinstance(ids_ej, list):
            claim['example_ids'] = [str(x).strip() for x in ids_ej if isinstance(x, (str, int)) and str(x).strip()]

    if isinstance(plan, dict):
        if 'difficulty_reason' in plan:
            reason = plan.pop('difficulty_reason')
            if isinstance(reason, str) and reason.strip() and isinstance(plan.get('difficulty'), str):
                if reason not in plan['difficulty']:
                    plan['difficulty'] = f"{plan['difficulty']}: {reason}"[:900]
        data['plan'] = plan

    ALLOWED_PLAN_KEYS = {'objectives', 'difficulty', 'activities', 'resources', 'assessment', 'observations'}
    LEGACY_PLAN_KEYS = {'objectives', 'difficulty', 'activities', 'resources', 'observations'}
    if not isinstance(plan, dict) or set(plan) not in (ALLOWED_PLAN_KEYS, LEGACY_PLAN_KEYS):
        fail('Estructura de plan inválida.')

    def text(value, label='Texto pedagógico', max_len=3500):
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= max_len:
            fail(f'{label} vacío o demasiado largo.')
        if any(ord(c) < 32 and c not in '\n\r\t' for c in value):
            fail('Caracteres de control no permitidos.')
        if re.search(r'https?://|\b10\.\d{4,9}/|\b(?:p|pp|pág|página|páginas)\.?\s*\d+|\[S\d+\]', value, re.I):
            fail('Las referencias se añaden por código, no en el plan.')

    if not isinstance(plan.get('objectives'), list) or not 1 <= len(plan['objectives']) <= 5:
        fail('objectives requiere entre uno y cinco elementos.')
    for item in plan['objectives']:
        text(item, label='Elemento de objectives', max_len=1500)

    if not isinstance(plan.get('resources'), list) or not 1 <= len(plan['resources']) <= 5:
        fail('resources requiere entre uno y cinco elementos.')
    VALID_RESOURCE_TYPES = {'partitura', 'grabacion', 'texto', 'imagen', 'dato'}
    for idx, item in enumerate(plan['resources']):
        if isinstance(item, str):
            text(item, label=f'Elemento de resources[{idx}]', max_len=1500)
        elif isinstance(item, dict):
            if 'recurso' not in item or 'tipo' not in item:
                fail(f'Recurso estructurado en resources[{idx}] requiere "recurso" y "tipo".')
            text(item['recurso'], label=f'resources[{idx}].recurso', max_len=1500)
            if item['tipo'] not in VALID_RESOURCE_TYPES:
                fail(f'Tipo de recurso inválido en resources[{idx}]: {item["tipo"]}. Debe ser uno de {VALID_RESOURCE_TYPES}.')
            if 'pendiente' in item and not isinstance(item['pendiente'], bool):
                fail(f'resources[{idx}].pendiente debe ser booleano.')
        else:
            fail(f'Elemento inválido en resources[{idx}]: debe ser texto u objeto estructurado con recurso y tipo.')

    for obj_idx, obj in enumerate(plan.get('objectives', [])):
        if SOURCE_META_TALK.search(obj):
            fail(
                f'plan.objectives[{obj_idx}] menciona fuentes o lagunas documentales. '
                'Los objetivos corresponden al aprendizaje musical e histórico del alumnado y no deben hablar de "las fuentes", '
                '"la biblioteca" ni de la ausencia de autores en los textos. Esas observaciones van exclusivamente '
                'en la guía docente (cobertura y observaciones del plan).'
            )
    text(plan['difficulty'], label='Dificultad', max_len=1500)
    text(plan['observations'], label='Observaciones', max_len=1500)
    if 'assessment' in plan:
        text(plan['assessment'], label='Evaluación de la sesión', max_len=1500)

    activities = plan['activities']
    if not isinstance(activities, list) or not 2 <= len(activities) <= 5:
        fail('Se necesitan entre dos y cinco actividades.')

    # JSON generado por algunos proveedores numera arrays desde 0 pese a la
    # instrucción. Se corrige solo si todo el plan es inequívocamente 0-based.
    for activity in activities:
        if not isinstance(activity, dict) or not isinstance(activity.get('claim_ids'), list):
            fail('Cada actividad necesita claim_ids como lista de índices enteros desde 1.')
        if isinstance(activity, dict) and isinstance(activity.get('claim_ids'), list):
            clean_ids = []
            for cid in activity['claim_ids']:
                if type(cid) is int:
                    clean_ids.append(cid)
                elif isinstance(cid, str) and re.fullmatch(r'(?:claim[_ -]?)?\d+', cid.strip(), re.I):
                    clean_ids.append(int(re.search(r'\d+', cid).group(0)))
                else:
                    clean_ids.append(cid)
            activity['claim_ids'] = clean_ids
    all_ids = [cid for activity in activities if isinstance(activity, dict)
               for cid in activity.get('claim_ids', [])]
    if any(cid == 0 for cid in all_ids) and all(type(cid) is int and 0 <= cid < len(data['claims']) for cid in all_ids):
        for activity in activities:
            activity['claim_ids'] = [cid + 1 for cid in activity['claim_ids']]

    TIME_RANGE_AT_END = re.compile(
        r'\s*[\(\[]\s*(?:\d+\s*(?:[-–—]|a)\s*)?\d+\s*(?:min(?:utos?)?|m|min\.)\s*[\)\]]\s*$',
        re.IGNORECASE
    )
    TEACHER_ACTION_VERBS = re.compile(
        r'^\s*(?:explicar|explicad|explica|proyectar|proyectad|proyecta|reproducir|reproducid|reproduce|dibujar|dibujad|dibuja|manejar|manejad|maneja|introducir|introducid|introduce|presentar|presentad|presenta|impartir|exponer)\b',
        re.IGNORECASE
    )

    VALID_NEW_KEYS = {'title', 'teacher_notes', 'student_task', 'grouping', 'deliverable', 'solution', 'minutes', 'claim_ids'}
    for index, activity in enumerate(activities):
        if not isinstance(activity, dict):
            fail('Actividad con estructura inválida.')
        keys = set(activity)
        is_legacy = ('instructions' in keys and 'student_task' not in keys)
        if not is_legacy and not keys.issubset(VALID_NEW_KEYS | {'instructions'}):
            fail('Actividad con campos inválidos.')
        if not is_legacy and not {'title', 'teacher_notes', 'student_task', 'grouping', 'deliverable', 'solution', 'minutes', 'claim_ids'}.issubset(keys):
            fail('Actividad incompleta en pedagogy:8: requiere title, teacher_notes, student_task, grouping, deliverable, solution, minutes y claim_ids.')
        if is_legacy:
            if not {'title', 'instructions', 'minutes', 'claim_ids'}.issubset(keys):
                fail('Actividad histórica con campos inválidos.')

        if isinstance(activity.get('title'), str):
            activity['title'] = TIME_RANGE_AT_END.sub('', activity['title']).strip()
        text(activity['title'], label=f'Título de actividad {index + 1}', max_len=200)

        if is_legacy:
            text(activity['instructions'], label=f'Instrucciones de actividad {index + 1}', max_len=2000)
        else:
            text(activity['teacher_notes'], label=f'Notas del profesor en actividad {index + 1}', max_len=2000)
            text(activity['student_task'], label=f'Consigna del estudiante en actividad {index + 1}', max_len=2000)
            text(activity['deliverable'], label=f'Entregable de actividad {index + 1}', max_len=1000)
            text(activity['solution'], label=f'Solución/criterios de actividad {index + 1}', max_len=2500)
            if activity.get('grouping') not in ('individual', 'grupo', 'colectivo'):
                fail(f'Modalidad de agrupación inválida en actividad {index + 1}; usa individual, grupo o colectivo.')
            if TEACHER_ACTION_VERBS.search(activity['student_task']):
                fail(
                    f'student_task en actividad {index + 1} no debe empezar con un verbo de acción del profesor '
                    '(explicar, proyectar, reproducir, dibujar, manejar, introducir, etc.). '
                    'Redáctala en segunda persona dirigida al alumno con una acción práctica (p. ej., "Escucha...", "Analiza...", "Compara...").'
                )
            if SOURCE_META_TALK.search(activity['student_task']):
                fail(
                    f'activities[{index}].student_task menciona fuentes o lagunas documentales. '
                    'La consigna del estudiante no debe hablar de "las fuentes", "los pasajes" ni de la ausencia de autores en la biblioteca. '
                    'Esas observaciones van exclusivamente en la guía docente (cobertura y observaciones del plan).'
                )
            if SOURCE_META_TALK.search(activity['deliverable']):
                fail(
                    f'activities[{index}].deliverable menciona fuentes o lagunas documentales. '
                    'El entregable no debe hablar de "las fuentes", "los pasajes" ni de la ausencia de autores en la biblioteca. '
                    'Esas observaciones van exclusivamente en la guía docente (cobertura y observaciones del plan).'
                )
            if SOURCE_META_TALK.search(activity['title']):
                fail(
                    f'activities[{index}].title menciona fuentes o lagunas documentales. '
                    'El título de la actividad no debe hablar de "las fuentes", "los pasajes" ni de la ausencia de autores en la biblioteca. '
                    'Esas observaciones van exclusivamente en la guía docente (cobertura y observaciones del plan).'
                )

        if type(activity['minutes']) is not int or activity['minutes'] <= 0:
            fail('Cada actividad necesita minutos enteros positivos.')
        ids = activity['claim_ids']
        if not isinstance(ids, list) or not 1 <= len(ids) <= len(data['claims']) or any(type(i) is not int or not 1 <= i <= len(data['claims']) for i in ids):
            fail('Actividad sin vínculo válido al contenido documentado.')
        if len(set(ids)) != len(ids):
            fail('Vínculos de contenido duplicados.')

    validar_soluciones_cronologicas(data, context)

    actual_total = sum(a.get('minutes', 0) for a in activities)
    expected_total = context['duration_minutes']
    if actual_total != expected_total:
        fail(f'La temporización de las actividades suma {actual_total} min y no coincide con la duración solicitada de {expected_total} min. Ajusta los minutos de cada actividad para que sumen exactamente {expected_total}.')

    # Comprobación de modalidad explícita (en pedagogy:8 la da 'grouping'; en legacy los corchetes o términos)
    has_grouping_field = all(a.get('grouping') in ('individual', 'grupo', 'colectivo') for a in activities)
    if not has_grouping_field:
        activity_texts = ' '.join(
            (a.get('title', '') + ' ' + a.get('instructions', '') + ' ' + a.get('student_task', '') + ' ' + a.get('teacher_notes', ''))
            for a in activities
        )
        has_marker = bool(re.search(
            r'\[(?:Individual|En\s+grupo|Colectivo)\]|\b(?:Individual|En\s+grupo|Colectivo)\b',
            activity_texts,
            re.IGNORECASE
        ))
        if not has_marker:
            fail(
                'El plan debe marcar la modalidad de práctica en las actividades usando '
                '[Individual], [En grupo] o [Colectivo]. Indica al menos una modalidad explícita.'
            )

    # Validar campo coverage frente a requirements
    requirements = context.get('requirements') or []
    coverage = data.get('coverage')
    is_legacy_plan = any(isinstance(a, dict) and 'instructions' in a and 'student_task' not in a for a in activities)
    if requirements and not is_legacy_plan:
        if not isinstance(coverage, list):
            fail('La propuesta requiere una lista coverage para evaluar los requisitos solicitados.')
        cov_by_id = {}
        for idx, item in enumerate(coverage):
            if not isinstance(item, dict):
                fail(f'Elemento de coverage[{idx}] inválido.')
            rid = item.get('requirement_id')
            if not isinstance(rid, str) or not rid.strip():
                fail(f'coverage[{idx}] requiere un requirement_id válido.')
            if rid in cov_by_id:
                fail(f'Requisito {rid} duplicado en coverage.')
            cov_by_id[rid] = item
            c_status = item.get('status')
            if c_status not in ('cubierto', 'sin_fuentes', 'parcial'):
                fail(f'Estado de coverage[{idx}] inválido: {c_status}; usa cubierto, sin_fuentes o parcial.')
            c_claims = item.get('claim_ids')
            if not isinstance(c_claims, list) or any(type(cid) is not int or not 1 <= cid <= len(data['claims']) for cid in c_claims):
                fail(f'coverage[{idx}].claim_ids debe ser una lista de índices de claims válidos (1 a {len(data["claims"])}).')

            # Fulfillment previo del requisito
            f_map = {f['requirement_id']: f for f in context.get('fulfillment', [])}
            f_item = f_map.get(rid)
            r_obj = next((r for r in requirements if r.get('id') == rid), {})
            es_cumplido_previo = (
                (f_item and f_item.get('estado') == 'cumplido')
                or (r_obj.get('ejecutor') in ('componente_calculado', 'linea_temporal') and r_obj.get('estado') != 'pendiente_profesor')
            )

            # Un requisito con fulfillment cumplido cuenta como cubierto sin claims:
            # el LLM no puede marcarlo como parcial por falta de cita.
            if es_cumplido_previo:
                if c_status == 'parcial':
                    item['status'] = 'cubierto'
                    c_status = 'cubierto'
                    if not item.get('note'):
                        item['note'] = 'Cubierto mediante recurso didáctico resuelto.'
            else:
                if c_status == 'cubierto' and not c_claims:
                    fail(f'El requisito {rid} está marcado como "cubierto" pero no enlaza ningún claim.')

            if c_status == 'sin_fuentes' and c_claims:
                item['status'] = 'cubierto'
                c_status = 'cubierto'
            if 'note' in item and (not isinstance(item['note'], str) or len(item['note']) > 500):
                fail(f'coverage[{idx}].note debe ser texto de hasta 500 caracteres.')
        
        # Comprobar que no falte ningún requisito
        req_ids = {r['id'] for r in requirements}
        missing_reqs = req_ids - set(cov_by_id.keys())
        if missing_reqs:
            fail(f'Faltan requisitos en coverage: {", ".join(sorted(missing_reqs))}.')

        # Comprobar que no haya claims espurios (que no respondan a ningún requisito, ni a la unidad ni al tema)
        referenced_claims = {cid for item in coverage for cid in item.get('claim_ids', [])}
        unit_text = ''
        if isinstance(context.get('unit'), dict):
            u = context['unit']
            unit_text = ' '.join([str(u.get('title', '')), *u.get('objectives', []), *u.get('contents', []), *u.get('criteria', [])]).lower()
        topic_text = str(context.get('topic') or '').lower()
        context_corpus = f"{unit_text} {topic_text}"
        
        for c_idx, claim in enumerate(data['claims'], 1):
            if c_idx not in referenced_claims:
                # Comprobar si al menos responde a la unidad didáctica o al tema de la clase
                claim_words = re.findall(r'\b[A-Za-zÀ-ÿ]{4,}\b', claim.get('text', '').lower())
                matches_unit = any(w in context_corpus for w in claim_words if len(w) > 4) if context_corpus.strip() else False
                if not matches_unit:
                    fail(
                        f'El claim {c_idx} no responde a ningún requisito del profesor ni a la unidad didáctica de la programación. '
                        'Elimínalo o vincúlalo a un requisito en coverage.'
                    )


    elif coverage is not None:
        if not isinstance(coverage, list):
            fail('coverage debe ser una lista.')

    # Solo el texto literal del profesor puede convertir un autor en obligatorio.
    from docente_ai.teaching.terms import find_canonical_authors_in_text
    texto_profesor = ' '.join([str(context.get('topic', '')), str(context.get('teacher_criteria', '')),
                               *(r.get('cita_profesor', '') for r in (context.get('requirements') or []))])
    solicitados = find_canonical_authors_in_text(texto_profesor)
    corpus = ' '.join(c.get('text', '') for c in data.get('claims', []))
    corpus += ' ' + json.dumps({key: data.get(key) for key in ('plan', 'coverage', 'visualizations')}, ensure_ascii=False)
    for recurso in (context.get('recursos_disponibles') or {}).values():
        if recurso.get('tipo') == 'linea_temporal':
            corpus += ' ' + ' '.join(h.get('autor', '') for h in recurso.get('hitos', []))
    presentes = find_canonical_authors_in_text(corpus)
    omitidos = solicitados - presentes
    if omitidos:
        aviso = 'Autores solicitados por el profesor ausentes de la propuesta: ' + ', '.join(sorted(omitidos))
        if retry:
            fail(aviso)
        data.setdefault('warnings', []).append(aviso)
        observaciones = data['plan'].get('observations') or ''
        data['plan']['observations'] = (observaciones + '\n' + aviso).strip()
        afectados = {r['id'] for r in requirements
                     if find_canonical_authors_in_text(r.get('cita_profesor', '') + ' ' + r.get('description', '')) & omitidos}
        # Si el nombre solo figura en tema o criterios, asociarlo al requisito
        # de autores/cronología; en ausencia de este, reflejarlo en la cobertura.
        if not afectados:
            afectados = {r['id'] for r in requirements if r.get('ejecutor') == 'linea_temporal'
                          or re.search(r'autor|cronolog|l[ií]nea.*(?:tiempo|temporal)', r.get('description', ''), re.I)}
        if not afectados:
            afectados = {r['id'] for r in requirements}
        for item in data.get('coverage') or []:
            if item.get('requirement_id') in afectados:
                item['status'] = 'parcial'
                item['note'] = ((item.get('note') or '') + ' | ' + aviso).strip(' |')
    documentados = find_canonical_authors_in_text(' '.join(s.get('text', '') for s in evidence))
    adicionales = documentados - solicitados - presentes
    if adicionales:
        data.setdefault('warnings', []).append('Autores documentados no solicitados y no incluidos: ' + ', '.join(sorted(adicionales)))

    if 'music_requests' in data:
        m_reqs = data['music_requests']
        if not isinstance(m_reqs, list) or len(m_reqs) > 6:
            fail('music_requests debe ser una lista con un máximo de seis peticiones.')
        valid_requests = []
        for idx, mr in enumerate(m_reqs):
            if not isinstance(mr, dict):
                fail(f'music_requests[{idx}] debe ser un objeto.')
            campos = ('id', 'composer', 'work', 'description') if mr.get('catalog_id') else \
                ('id', 'composer', 'work', 'section', 'description')
            for req_field in campos:
                val = mr.get(req_field)
                if not isinstance(val, str) or not val.strip():
                    fail(f'music_requests[{idx}].{req_field} es obligatorio y debe ser texto no vacío.')
            valid_requests.append({
                'id': str(mr['id']).strip(),
                'composer': str(mr['composer']).strip(),
                'work': str(mr['work']).strip(),
                'section': str(mr.get('section') or '').strip(),
                'voice': str(mr['voice']).strip() if mr.get('voice') else None,
                'technique': str(mr['technique']).strip() if mr.get('technique') else None,
                'activity_title': str(mr['activity_title']).strip() if mr.get('activity_title') else None,
                'description': str(mr['description']).strip(),
                'catalog_id': str(mr['catalog_id']).strip() if mr.get('catalog_id') else None,
            })
        data['music_requests'] = valid_requests
        ids_validos = {r['id'] for r in valid_requests}
        for claim in data.get('claims') or []:
            if isinstance(claim, dict) and 'example_ids' in claim:
                claim['example_ids'] = [i for i in claim['example_ids'] if i in ids_validos]

    VALID_DIDACTIC_TYPES = {'tetracordos', 'gran_sistema_perfecto', 'monocordio', 'escalera_intervalos', 'linea_temporal'}
    if 'didactic_components' in data:
        d_comps = data['didactic_components']
        if not isinstance(d_comps, list) or len(d_comps) > 6:
            fail('didactic_components debe ser una lista con un máximo de seis componentes.')
        valid_comps = []
        for idx, dc in enumerate(d_comps):
            if not isinstance(dc, dict):
                fail(f'didactic_components[{idx}] debe ser un objeto.')
            t = dc.get('tipo')
            if not isinstance(t, str) or t.strip().lower() not in VALID_DIDACTIC_TYPES:
                fail(f"didactic_components[{idx}].tipo inválido: '{t}'. Tipos válidos: {sorted(VALID_DIDACTIC_TYPES)}.")
            params = dc.get('parametros') or {}
            if not isinstance(params, dict):
                fail(f'didactic_components[{idx}].parametros debe ser un objeto.')
            for val in list(params.values()) + [dc.get('actividad')]:
                if isinstance(val, str) and any(tag in val.lower() for tag in ('<svg', '<path', '<polygon', '<rect', '<polyline', '<circle')):
                    fail('Prohibido incluir código SVG en didactic_components; el sistema genera los gráficos deterministamente.')
            valid_comps.append({
                'tipo': t.strip().lower(),
                'parametros': params,
                'actividad': str(dc['actividad']).strip() if dc.get('actividad') else None,
            })
        data['didactic_components'] = valid_comps

    return data
