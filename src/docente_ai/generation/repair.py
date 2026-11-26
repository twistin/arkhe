"""Reparación acotada; nunca sustituye la validación documental."""

from docente_ai.generation.live import generate_live, emit_live
from copy import deepcopy
import json
import re
import time

from docente_ai.generation.errors import RecoverableGenerationError, GenerationLengthError
from docente_ai.generation.prompt import compact, response_schema
from docente_ai.generation.validation import unique_object, fail, ResponseValidationError, EvidenceCardinalityError, QuoteResolutionError
from docente_ai.generation.validation import ITEM_OPTIONAL_FIELDS, VISUAL_FIELDS


def sanitize(content):
    """Retira solo campos desconocidos de evidencias y esquemas; conserva textos."""
    try:
        data = json.loads(content, object_pairs_hook=unique_object,
                          parse_constant=lambda _: fail('Constante JSON inválida.'))
    except (ValueError, RecursionError):
        from docente_ai.generation.validation import JsonFormatError
        raise JsonFormatError('La respuesta del modelo no es un JSON bien formado; devuelve un objeto JSON válido.') from None
    removed = []

    def clean(obj, allowed, path):
        if isinstance(obj, dict):
            for key in list(obj):
                if key not in allowed:
                    removed.append(path + '.' + key)
                    del obj[key]

    def evidence(owner, path):
        values = owner.get('evidence') if isinstance(owner, dict) else None
        if isinstance(values, list):
            for i, value in enumerate(values):
                clean(value, {'source_id', 'quote'}, f'{path}.evidence[{i}]')

    if isinstance(data, dict):
        if isinstance(data.get('claims'), list):
            for i, claim in enumerate(data['claims']):
                evidence(claim, f'claims[{i}]')
        if isinstance(data.get('visualizations'), list):
            for i, visual in enumerate(data['visualizations']):
                path = f'visualizations[{i}]'
                # columns (cuadro comparativo) y start/end/lane/values (cronología, filas) son
                # parte del contrato: el saneado solo retira lo que el validador no admite.
                clean(visual, VISUAL_FIELDS | {'columns'}, path)
                evidence(visual, path)
                if isinstance(visual, dict) and isinstance(visual.get('items'), list):
                    for j, item in enumerate(visual['items']):
                        clean(item, {'label', 'detail'} | ITEM_OPTIONAL_FIELDS, f'{path}.items[{j}]')
    return (compact(data) if removed else content), removed


def preparar_parche(raw, error, messages):
    """Deriva una única ruta existente y su esquema del contrato original."""
    match = re.search(r'(?:claims|visualizations|(?:plan\.)?activities|plan\.objectives)\[\d+\](?:\.[a-z_]+(?:\[\d+\])?)*', str(error))
    if not match:
        return None
    ruta = match.group(0)
    if ruta.startswith('activities'):
        ruta = 'plan.' + ruta
    if not re.search(r'\.(?:evidence|student_summary|student_task|deliverable|solution|teacher_notes|text|title)$', ruta) and '.evidence' not in ruta:
        return None
    if '.evidence' in ruta:
        ruta = ruta.split('.evidence')[0] + '.evidence'
    partes = re.findall(r'[a-z_]+|\d+', ruta)
    try:
        documento = json.loads(raw, object_pairs_hook=unique_object)
        esquema = response_schema(messages)
        valor = documento
        for parte in partes:
            if parte.isdigit():
                valor = valor[int(parte)]
                esquema = esquema['items']
            else:
                valor = valor[parte]
                esquema = esquema['properties'][parte]
        esquema = deepcopy(esquema)
        if isinstance(error, QuoteResolutionError):
            # No se pueden sustituir las evidencias por citas de otra fuente.
            fuentes = {item['source_id'] for item in valor if isinstance(item, dict) and isinstance(item.get('source_id'), str)}
            opciones = esquema.get('items', {}).get('anyOf', [])
            opciones = [item for item in opciones if item['properties']['source_id'].get('const') in fuentes]
            if not opciones:
                return None
            esquema['items'] = {'anyOf': opciones}
        cerrado = {'type': 'object', 'additionalProperties': False,
                   'properties': {ruta: esquema}, 'required': [ruta]}
        return documento, ruta, partes, cerrado
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def validar_fragmento(valor, esquema):
    """Comprueba los tipos y límites del subconjunto usado por los parches."""
    if 'anyOf' in esquema:
        for opcion in esquema['anyOf']:
            try:
                validar_fragmento(valor, opcion)
                return
            except ResponseValidationError:
                pass
        fail('El fragmento no corresponde a ninguna evidencia autorizada.')
    if 'const' in esquema and valor != esquema['const']:
        fail('El parche cambia una fuente autorizada.')
    if 'enum' in esquema and valor not in esquema['enum']:
        fail('Valor del parche fuera del contrato.')
    tipo = esquema.get('type')
    tipos = {'object': dict, 'array': list, 'string': str, 'integer': int, 'boolean': bool, 'null': type(None)}
    if tipo in tipos and type(valor) is not tipos[tipo]:
        fail('Tipo incorrecto en el parche.')
    if isinstance(valor, dict):
        propiedades = esquema.get('properties', {})
        if not set(esquema.get('required', [])).issubset(valor):
            fail('Faltan campos obligatorios en el parche.')
        if esquema.get('additionalProperties') is False and set(valor) - set(propiedades):
            fail('Campos no permitidos en el parche.')
        for campo, item in valor.items():
            validar_fragmento(item, propiedades.get(campo, {}))
    if isinstance(valor, list):
        if not esquema.get('minItems', 0) <= len(valor) <= esquema.get('maxItems', 100000):
            fail('Longitud de lista inválida en el parche.')
        for item in valor:
            validar_fragmento(item, esquema.get('items', {}))
    if isinstance(valor, str) and not esquema.get('minLength', 0) <= len(valor) <= esquema.get('maxLength', 100000):
        fail('Longitud de texto inválida en el parche.')


def fusionar_parche(raw, pendiente):
    documento, ruta, partes, esquema = pendiente
    parche = json.loads(raw, object_pairs_hook=unique_object,
                         parse_constant=lambda _: fail('Constante JSON inválida.'))
    if not isinstance(parche, dict) or set(parche) != {ruta}:
        fail('El parche debe contener exclusivamente la ruta autorizada.')
    # Validación del esquema cerrado, además de la revalidación documental completa.
    validar_fragmento(parche, esquema)
    fusionado = deepcopy(documento)
    destino = fusionado
    for parte in partes[:-1]:
        destino = destino[int(parte)] if parte.isdigit() else destino[parte]
    ultima = partes[-1]
    destino[int(ultima) if ultima.isdigit() else ultima] = parche[ruta]
    return compact(fusionado)


def generate_validated(generator, messages, validator, metrics, *, check, report, sanitize_response=False, on_dialogue=None):
    dialogue = deepcopy(messages)
    attempts = metrics.setdefault('attempts', [])
    reduced = False
    pendiente = None
    for attempt in range(3):
        raw, response_metrics, removed = '', {}, []
        try:
            check()
            if on_dialogue:
                on_dialogue(dialogue)
            emit_live('attempt', attempt=attempt + 1, total=3)
            inicio = time.monotonic()
            try:
                response = generate_live(generator, dialogue,
                                         lambda text: emit_live('token', text=text, attempt=attempt + 1))
            finally:
                metrics.setdefault('stage_seconds', {}).setdefault('generation', []).append(round(time.monotonic() - inicio, 4))
            emit_live('usage', attempt=attempt + 1, tokens=response['metrics'].get('eval_count'))
            raw, response_metrics = response['content'], response['metrics']
            check()
            if pendiente:
                try:
                    raw = fusionar_parche(raw, pendiente)
                except (ValueError, TypeError, KeyError, IndexError) as error:
                    raise ResponseValidationError('Parche inválido; devuelve el documento completo.') from error
            candidate, removed = sanitize(raw) if sanitize_response else (raw, [])
            report('Comprobando el contrato y las citas exactas')
            try:
                result = validator(candidate, retry=(attempt < 2))
            except TypeError:
                result = validator(candidate)
            if reduced and len(result['claims']) > 5:
                raise ResponseValidationError('La reparación exige un máximo de cinco claims; ajusta también los vínculos del plan.')
            check()
        except RecoverableGenerationError as exc:
            if isinstance(exc, GenerationLengthError):
                raw, response_metrics = exc.content, exc.metrics
                reduced = True
            exc.content, exc.metrics = raw, response_metrics
            attempts.append({'error_type': exc.error_type,
                             'tokens': {'input': response_metrics.get('prompt_eval_count'), 'output': response_metrics.get('eval_count')},
                             'sanitized_fields': removed})
            if attempt == 2:
                raise
            check()
            emit_live('repair', attempt=attempt + 2, total=3, error_type=exc.error_type)
            report(f'Reparando respuesta · intento {attempt + 2} de 3')
            if pendiente:
                pendiente = None
            else:
                # Reservar siempre una llamada para regeneración si el parche falla.
                pendiente = preparar_parche(raw, exc, messages) if attempt == 0 else None
                if pendiente:
                    instruction = {'repair': True, 'error_type': exc.error_type,
                                   'instruction': 'Corrige solo la ruta indicada: ' + str(exc) +
                                   ' Devuelve un objeto {ruta: valor}, sin otros campos. Usa exclusivamente los quote_XXX permitidos de cada fuente.',
                                   'patch_schema': pendiente[3]}
                    dialogue.extend([{'role': 'assistant', 'content': raw},
                                     {'role': 'user', 'content': compact(instruction)}])
                    continue
            instruction = {'repair': True, 'error_type': exc.error_type,
                           'instruction': 'Corrige el error: ' + str(exc) + ' Devuelve de nuevo el objeto JSON completo. Usa solo las fuentes y quote_XXX originales; no inventes citas.'}
            if isinstance(exc, EvidenceCardinalityError):
                instruction['instruction'] += (
                    ' Revisa evidence en todos los claims y esquemas: debe ser una lista de 1 a 30 objetos'
                    ' {"source_id":"S1","quote":"quote_001"} con respaldo real para el texto.'
                    ' Si un bloque no tiene respaldo, elimínalo; no le asignes citas de otro bloque por defecto.'
                    ' Si hay plan, actualiza todos los claim_ids tras eliminar bloques, usando índices desde 1,'
                    ' y conserva la duración solicitada. Las actividades propuestas van en plan.activities;'
                    ' los claims contienen únicamente contenido documental sustentado.'
                    ' Si no queda contenido sustentado, devuelve status="insufficient_sources", claims=[],'
                    ' visualizations=[] y, si hay plan, plan=null.'
                )
            if isinstance(exc, QuoteResolutionError):
                instruction['instruction'] += (
                    ' Revisa los identificadores quote_XXX en la fuente indicada: usa exclusivamente los códigos quote_XXX'
                    ' autorizados para esa fuente. Si un código no existe o el pasaje no respalda la afirmación,'
                    ' elimina ese elemento de evidence.'
                )
            if reduced:
                instruction['max_claims'] = 5
                instruction['instruction'] += ' Máximo cinco claims breves; no aumentes tokens. Conserva el contrato y, si hay plan, la duración solicitada.'
            dialogue.extend([{'role': 'assistant', 'content': raw},
                             {'role': 'user', 'content': compact(instruction)}])
            continue
        except Exception as exc:
            attempts.append({'error_type': getattr(exc, 'error_type', 'internal'),
                             'tokens': {'input': response_metrics.get('prompt_eval_count'), 'output': response_metrics.get('eval_count')}})
            raise
        except KeyboardInterrupt:
            attempts.append({'error_type': 'cancelled',
                             'tokens': {'input': response_metrics.get('prompt_eval_count'), 'output': response_metrics.get('eval_count')}})
            raise
        attempts.append({'error_type': None,
                         'tokens': {'input': response_metrics.get('prompt_eval_count'), 'output': response_metrics.get('eval_count')},
                         'sanitized_fields': removed})
        metrics.update(response_metrics)
        return result, raw


def repair_with_review(generator, dialogue_history, last_raw_response, review_issues, validator, metrics, *, check, report, sanitize_response=False):
    """Ejecuta como máximo una ronda de reparación guiada por las incidencias del revisor."""
    check()
    report('Reparando propuesta según la revisión de rúbrica (ronda única)')
    issues_summary = ' '.join(f"[{item.get('field', 'campo')}]: {item.get('issue', '')} -> {item.get('proposal', '')}" for item in review_issues)
    instruction = {
        'repair': True,
        'reviewer_repair': True,
        'instruction': (
            'La revisión pedagógica detectó los siguientes problemas: ' + issues_summary +
            ' Corrige estos aspectos y devuelve el objeto JSON completo conforme al contrato original. '
            'Usa solo las fuentes y citas quote_XXX autorizadas; no inventes citas ni reescribas hechos ajenos a los pasajes.'
        )
    }
    repair_dialogue = deepcopy(dialogue_history)
    repair_dialogue.extend([
        {'role': 'assistant', 'content': last_raw_response},
        {'role': 'user', 'content': compact(instruction)}
    ])
    emit_live('attempt', attempt=1, total=1)
    response = generate_live(generator, repair_dialogue, lambda text: emit_live('token', text=text, attempt=1))
    raw, response_metrics = response['content'], response['metrics']
    check()
    candidate, removed = sanitize(raw) if sanitize_response else (raw, [])
    report('Comprobando el contrato de la propuesta reparada')
    try:
        result = validator(candidate, retry=False)
    except TypeError:
        result = validator(candidate)
    metrics_attempts = metrics.setdefault('reviewer_repair_attempts', [])
    metrics_attempts.append({
        'tokens': {'input': response_metrics.get('prompt_eval_count'), 'output': response_metrics.get('eval_count')},
        'sanitized_fields': removed
    })
    return result, raw
