"""Validar estructura y procedencia; no demuestra suficiencia factual."""

import json
import re
from docente_ai.generation.quotations import passages
from docente_ai.generation.errors import RecoverableGenerationError


class ResponseValidationError(RecoverableGenerationError):
    pass


class JsonFormatError(ResponseValidationError):
    error_type = 'json_format'


class ExtraFieldsError(ResponseValidationError):
    error_type = 'extra_fields'


class InvalidEnumError(ResponseValidationError):
    error_type = 'invalid_enum'


class QuoteResolutionError(ResponseValidationError):
    error_type = 'quote_unresolved'


class EvidenceCardinalityError(ResponseValidationError):
    error_type = 'evidence_count'


MUSICAL_NOTATION_REGEX = re.compile(
    r'(?:'
    r'<\?xml[^>]*\?>\s*<score-(?:partwise|timewise)'
    r'|<score-(?:partwise|timewise)'
    r'|<measure\b[^>]*>[\s\S]*?</measure>'
    r'|<note\b[^>]*>[\s\S]*?</note>'
    r'|\*\*kern\b'
    r'|\*\*mens\b'
    r'|<mei\b'
    r'|<staffDef\b'
    r'|\\score\s*\{'
    r'|\\relative\s*[a-g]'
    r'|(?:\n|^)\s*[XTMKLV]:\s*[^\n]+(?:\n\s*[XTMKLV]:\s*[^\n]+){2,}'
    r')',
    re.IGNORECASE
)


def check_no_musical_notation(content: str):
    """Rechaza cualquier notación musical generada directamente por el modelo."""
    if isinstance(content, str) and MUSICAL_NOTATION_REGEX.search(content):
        fail(
            'El modelo no puede escribir notación musical en la respuesta. '
            'Usa music_requests para describir la obra y técnica requeridas.'
        )


def fail(message):
    raise ResponseValidationError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail('La respuesta contiene claves JSON duplicadas.')
        result[key] = value
    return result


def whitespace(text):
    return ' '.join(text.split())


def normalize_evidence(value, known=None):
    """Accept deterministic shorthand or raw matched quotes used by JSON providers."""
    if not isinstance(value, list):
        return value
    normalized = []
    for item in value:
        if isinstance(item, str):
            match = re.fullmatch(r'\s*(S\d+)\s*:\s*(quote_\d{3}(?:\s*,\s*quote_\d{3})*)\s*', item)
            if match:
                normalized.extend({'source_id': match.group(1), 'quote': quote.strip()}
                                  for quote in match.group(2).split(','))
            elif known:
                matched_src = None
                for s_id, s_info in known.items():
                    if quote_matches(item, s_info.get('text', '')):
                        matched_src = s_id
                        break
                if matched_src:
                    normalized.append({'source_id': matched_src, 'quote': item.strip()})
                else:
                    normalized.append(item)
            else:
                normalized.append(item)
        elif isinstance(item, dict):
            obj = dict(item)
            if 'text' in obj and 'quote' not in obj:
                obj['quote'] = obj.pop('text')
            if 'quote' in obj and 'source_id' not in obj and known:
                matched_src = next((s_id for s_id, s_info in known.items() if quote_matches(obj['quote'], s_info.get('text', ''))), None)
                if matched_src:
                    obj['source_id'] = matched_src
            normalized.append(obj)
        else:
            normalized.append(item)
    return normalized


def quote_matches(excerpt, source_text):
    """Solo espacios: nunca reconstruir, traducir o aproximar una cita."""
    return isinstance(excerpt, str) and bool(excerpt.strip()) and whitespace(excerpt) in whitespace(source_text)


def validate_evidence(value, known, *, owner):
    quotes = normalize_evidence(value, known)
    if not isinstance(quotes, list) or not 1 <= len(quotes) <= 30:
        raise EvidenceCardinalityError(
            f'No se pudo verificar el respaldo documental de {owner}: '
            'cada bloque necesita entre una y treinta evidencias.'
        )
    for index, quote in enumerate(quotes):
        if not isinstance(quote, dict):
            fail('Evidencia con estructura inválida.')
        if 'quote_id' in quote and 'quote' not in quote:
            quote['quote'] = quote.pop('quote_id')
        elif 'quote_id' in quote:
            quote.pop('quote_id', None)
        if set(quote) != {'source_id', 'quote'}:
            extra = sorted(set(quote) - {'source_id', 'quote'})
            raise ExtraFieldsError(f'{owner}.evidence[{index}] contiene campos no permitidos {extra}; usa solo source_id y quote.')
        source_id, excerpt = quote['source_id'], quote['quote']
        if not isinstance(source_id, str) or source_id not in known:
            raise QuoteResolutionError(f'{owner}.evidence[{index}].source_id no identifica una fuente enviada al modelo.')
        if isinstance(excerpt, str):
            choices = {p['id']: p['text'] for p in passages(known[source_id]['text'])}
            if excerpt in choices:
                excerpt = quote['quote'] = choices[excerpt]
        if not isinstance(excerpt, str) or not 8 <= len(excerpt.strip()) <= 500:
            fail('La cita debe tener entre 8 y 500 caracteres.')
        if not quote_matches(excerpt, known[source_id]['text']):
            avail = sorted(choices.keys()) if isinstance(excerpt, str) and 'choices' in locals() else []
            raise QuoteResolutionError(
                f'{owner}.evidence[{index}]: La cita textual no coincide con el fragmento autorizado de {source_id}. '
                f'Usa un quote_XXX permitido para esa fuente (disponibles en {source_id}: {avail}) '
                f'o elimina esta evidencia si no está respaldada.'
            )
    return quotes


def validate_generated_text(value, *, label, maximum):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
        fail(f'{label} vacío o demasiado largo.')
    if any(ord(char) < 32 and char not in '\n\r\t' for char in value):
        fail('La respuesta contiene caracteres de control no permitidos.')
    if re.search(r'https?://|\b10\.\d{4,9}/|\b(?:p|pp|pág|página|páginas)\.?\s*\d+|\[S\d+\]', value, re.I):
        fail('El modelo incluyó referencias libres; debe usar solo evidence/source_id.')


def validate_response(content: str, evidence: list[dict]) -> dict:
    check_no_musical_notation(content)
    try:
        data = json.loads(content, object_pairs_hook=unique_object,
                          parse_constant=lambda value: fail('Constante JSON inválida.'))
    except (json.JSONDecodeError, RecursionError) as exc:
        raise JsonFormatError('La respuesta del modelo no es JSON válido; devuelve solo un objeto JSON completo.') from exc
    if not isinstance(data, dict):
        fail('La respuesta debe ser un objeto JSON.')
    # Compatibilidad con registros y modelos anteriores a grounded-answer:5.
    data.setdefault('visualizations', [])
    if not {'status', 'claims'}.issubset(data):
        fail('La respuesta no cumple el contrato: faltan status y/o claims.')
    for k in list(data.keys()):
        if k not in {'status', 'claims', 'visualizations'}:
            if k in ('observations', 'reason', 'notes', 'explanation', 'message', 'thinking', 'warnings'):
                data.pop(k, None)
            else:
                raise ExtraFieldsError(f'Campo de respuesta no permitido: {k!r}; usa status, claims y visualizations.')
    if data['status'] not in ('answered', 'insufficient_sources'):
        raise InvalidEnumError('Estado de respuesta no válido; status debe ser answered o insufficient_sources.')
    claims = data['claims']
    if not isinstance(claims, list) or len(claims) > 12:
        fail('claims debe ser una lista con un máximo de doce afirmaciones o secciones.')
    if data['status'] == 'insufficient_sources':
        if claims or data['visualizations']:
            fail('Una abstención no puede incluir afirmaciones ni esquemas.')
        return data
    if not claims:
        fail('Una respuesta debe aportar al menos una afirmación sustentada.')
    known = {item['source_id']: item for item in evidence}
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict) or set(claim) != {'kind', 'text', 'evidence'}:
            raise ExtraFieldsError(f'claims[{index}] tiene campos no permitidos o incompletos; usa kind, text y evidence.')
        if claim['kind'] not in ('summary', 'inference'):
            raise InvalidEnumError(f'claims[{index}].kind no válido; usa summary o inference.')
        text = claim.get('text')
        validate_generated_text(text, label='Texto de afirmación', maximum=4000)
        # La bibliografía y los localizadores se añaden exclusivamente por código.
        claim['evidence'] = validate_evidence(claim['evidence'], known, owner=f'claims[{index}]')
    visuals = data['visualizations']
    if not isinstance(visuals, list) or len(visuals) > 3:
        fail('visualizations debe ser una lista con un máximo de tres esquemas.')
    DATE_PREFIX_RX = re.compile(
        r'^(?:c\.?\s*)?(?:\d{1,4}\s*(?:a\.?\s*C\.?|d\.?\s*C\.?|a\.?\s*n\.?\s*e\.?|n\.?\s*e\.?|B\.?C\.?|A\.?D\.?)|\d{3,4}(?:[-–/]\d{2,4})?|siglo\s+[ivxlcdm]+|hacia\s+\d{1,4}|ca\.?\s*\d{1,4})',
        re.IGNORECASE
    )
    for visual in visuals:
        if not isinstance(visual, dict):
            fail('Esquema con campos no permitidos.')
        if visual.get('columns') is None:
            visual.pop('columns', None)
        if set(visual) - {'columns'} != VISUAL_FIELDS:
            fail('Esquema con campos no permitidos.')
        if visual.get('type') == 'relationship' and isinstance(visual.get('items'), list):
            labels = [str(it.get('label', '')).strip() for it in visual['items'] if isinstance(it, dict)]
            if labels and any(DATE_PREFIX_RX.match(lbl) for lbl in labels):
                visual['type'] = 'sequence'
        if visual['type'] not in VISUAL_TYPES:
            raise InvalidEnumError('Tipo de esquema no permitido; usa ' + ', '.join(VISUAL_TYPES) + '.')
        validate_generated_text(visual['title'], label='Título de esquema', maximum=140)
        validate_generated_text(visual['caption'], label='Descripción de esquema', maximum=700)
        items = visual['items']
        maximo = 16 if visual['type'] == 'timeline' else 12
        if not isinstance(items, list) or not 2 <= len(items) <= maximo:
            fail(f'Cada esquema necesita entre dos y {maximo} elementos.')
        for item in items:
            if not isinstance(item, dict):
                fail('Elemento de esquema con campos no permitidos.')
            for clave in ITEM_OPTIONAL_FIELDS:
                if item.get(clave) is None:
                    item.pop(clave, None)
            if not {'label', 'detail'} <= set(item) or set(item) - {'label', 'detail'} - ITEM_OPTIONAL_FIELDS:
                fail('Elemento de esquema con campos no permitidos.')
            validate_generated_text(item['label'], label='Etiqueta de esquema', maximum=100)
            validate_generated_text(item['detail'], label='Detalle de esquema', maximum=360)
        if visual['type'] == 'timeline':
            _validar_cronologia(items)
        elif visual['type'] == 'comparison':
            _validar_comparacion(visual)
        else:
            visual.pop('columns', None)
            for item in items:
                for clave in ITEM_OPTIONAL_FIELDS:
                    item.pop(clave, None)
        visual['evidence'] = validate_evidence(visual['evidence'], known, owner='Cada esquema')
    return data


VISUAL_FIELDS = {'type', 'title', 'items', 'caption', 'evidence'}
VISUAL_TYPES = ('sequence', 'relationship', 'table', 'timeline', 'comparison')
ITEM_OPTIONAL_FIELDS = {'start', 'end', 'lane', 'values'}
TIMELINE_LANES = ('contexto', 'persona', 'obra', 'acontecimiento')


def ano_entero(valor):
    """Año como entero; admite cadenas numéricas ('1636', '-500') y flotantes sin decimales."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    if isinstance(valor, str) and re.fullmatch(r'\s*-?\d{1,4}\s*', valor):
        return int(valor)
    return None


def cronologia_con_anos(items) -> bool:
    """Indica si todos los hitos traen un año inicial utilizable."""
    return all(isinstance(item, dict) and ano_entero(item.get('start')) is not None
               and -3500 <= ano_entero(item.get('start')) <= 2100 for item in items)


def _validar_cronologia(items):
    """Cada hito necesita un año inicial entero; el final, si existe, no puede ser anterior."""
    for item in items:
        inicio, fin = ano_entero(item.get('start')), item.get('end')
        if inicio is None or not -3500 <= inicio <= 2100:
            fail(f'El hito «{item["label"]}» necesita start: un año entero entre -3500 y 2100 (negativo para a. C.).')
        item['start'] = inicio
        if fin is not None:
            fin = ano_entero(fin)
            if fin is None or not inicio <= fin <= 2100:
                fail(f'El hito «{item["label"]}» tiene un end inválido: debe ser un año entero igual o posterior a start.')
            item['end'] = fin
        carril = item.get('lane', 'acontecimiento')
        if carril not in TIMELINE_LANES:
            raise InvalidEnumError('lane debe ser contexto, persona, obra o acontecimiento.')
        item['lane'] = carril
        item.pop('values', None)


def _validar_comparacion(visual):
    """Cuadro comparativo: de dos a cuatro columnas y un valor por columna en cada fila."""
    columnas = visual.get('columns')
    if not isinstance(columnas, list) or not 2 <= len(columnas) <= 4:
        fail('Un cuadro comparativo necesita columns con entre dos y cuatro elementos que comparar.')
    for columna in columnas:
        validate_generated_text(columna, label='Columna de cuadro comparativo', maximum=60)
    for item in visual['items']:
        valores = item.get('values')
        if not isinstance(valores, list) or len(valores) != len(columnas):
            fail(f'La fila «{item["label"]}» del cuadro comparativo necesita un valor por columna ({len(columnas)}).')
        for valor in valores:
            validate_generated_text(valor, label='Celda de cuadro comparativo', maximum=240)
        for clave in ('start', 'end', 'lane'):
            item.pop(clave, None)
