"""Adaptador genérico de chat para APIs compatibles con OpenAI."""

import json
import logging
import re
from docente_ai.generation.live import (
    GenerationCancelled, live_transport, current_execution, emit_live, transport_extensions,
)
import httpx
import time
from copy import deepcopy
from docente_ai.secrets import get_secret, secret_configured
from docente_ai.llm.presets import PRESETS
from docente_ai.generation.errors import ProviderError, NetworkError, AuthorizationError, GenerationLengthError
from docente_ai.generation.prompt import response_schema, compact

# Errores transitorios (429 y 5xx) antes de recibir texto: reintentos con espera creciente.
# Gemini devuelve 503 cuando su modelo está saturado y suele recuperarse en unos segundos.
ESPERAS_REINTENTO = (2.0, 6.0)
# Si el proveedor pide esperar más que esto (Retry-After), no se bloquea la generación.
ESPERA_MAXIMA = 30.0


class ProveedorSaturado(NetworkError):
    """Respuesta transitoria del proveedor (429/5xx) que admite reintento con espera."""

    def __init__(self, mensaje, status=None, retry_after=None):
        super().__init__(mensaje)
        self.status = status
        self.retry_after = retry_after


class _CambioAReserva(Exception):
    """Señal interna: el generador ya ha pasado al proveedor de reserva y hay que rehacer la petición."""


def segundos_retry_after(headers) -> float | None:
    """Interpreta Retry-After en segundos o como fecha HTTP."""
    valor = (headers.get('retry-after') or '').strip() if headers is not None else ''
    if not valor:
        return None
    try:
        return max(0.0, float(valor))
    except ValueError:
        pass
    try:
        from datetime import datetime, timezone
        from email.utils import parsedate_to_datetime
        fecha = parsedate_to_datetime(valor)
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        return max(0.0, (fecha - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def espera_reintento(intentos_previos: int, retry_after: float | None) -> float | None:
    """Segundos que esperar antes del siguiente intento, o None si no hay que reintentar."""
    if intentos_previos >= len(ESPERAS_REINTENTO):
        return None
    espera = ESPERAS_REINTENTO[intentos_previos]
    if retry_after is not None:
        if retry_after > ESPERA_MAXIMA:
            return None
        espera = max(espera, retry_after)
    return espera


def esperar_cancelable(segundos: float) -> None:
    execution = current_execution()
    if execution:
        if execution.cancelled.wait(segundos):
            execution.check()
    else:
        time.sleep(segundos)


def mensaje_saturado(proveedor: str, status, intentos: int, retry_after: float | None) -> str:
    if status == 429:
        causa = f'{proveedor} ha limitado las peticiones (HTTP 429)'
    elif status:
        causa = f'{proveedor} no está disponible o está saturado (HTTP {status})'
    else:
        causa = f'{proveedor} interrumpió la generación temporalmente'
    texto = f'{causa} y no respondió tras {intentos} intento{"s" if intentos != 1 else ""}.'
    if retry_after is not None and retry_after > ESPERA_MAXIMA:
        minutos = max(1, round(retry_after / 60))
        texto += f' Indica que esperes unos {minutos} min.'
    return texto + ' Prueba de nuevo en unos minutos o cambia de modelo o de proveedor en Ajustes.'

logger = logging.getLogger(__name__)


def _gemini_admite_razonamiento(modelo: str) -> bool:
    """Indica si el identificador corresponde a Gemini 2.5 o superior."""
    nombre = (modelo or '').strip().lower()
    return re.match(r'^(?:models/)?gemini-(?:2\.5|[3-9](?:\b|\.))', nombre) is not None


def _gemini_sin_temperatura_cero(modelo: str) -> bool:
    """Indica si el identificador corresponde a Gemini 3 o superior."""
    nombre = (modelo or '').strip().lower()
    return re.match(r'^(?:models/)?gemini-[3-9](?:\b|\.)', nombre) is not None


def _es_objeto_vacio(nodo) -> bool:
    return (
        isinstance(nodo, dict)
        and nodo.get('type') == 'object'
        and not (isinstance(nodo.get('properties'), dict) and nodo['properties'])
    )


# Gemini rechaza con 400 INVALID_ARGUMENT cualquier turno sin texto; ocurre al reparar
# tras una respuesta vacía o cortada. El turno del asistente se conserva con un marcador
# para no romper la alternancia de papeles.
MARCADOR_RESPUESTA_VACIA = '(La respuesta anterior llegó vacía o incompleta.)'


def mensajes_sin_vacios(messages: list) -> list:
    """Sustituye los turnos del asistente sin texto y elimina los demás turnos vacíos."""
    limpios = []
    for mensaje in messages:
        contenido = mensaje.get('content')
        if isinstance(contenido, str) and contenido.strip():
            limpios.append(mensaje)
        elif mensaje.get('role') == 'assistant':
            limpios.append({**mensaje, 'content': MARCADOR_RESPUESTA_VACIA})
        elif not isinstance(contenido, str):
            limpios.append(mensaje)
    return limpios


def forma_peticion(body) -> dict:
    """Describe la petición sin su contenido, para registrar por qué la rechaza un proveedor."""
    if not isinstance(body, dict):
        return {}
    mensajes = body.get('messages') if isinstance(body.get('messages'), list) else []
    formato = body.get('response_format')
    return {
        'modelo': body.get('model'),
        'papeles': [m.get('role') for m in mensajes if isinstance(m, dict)],
        'bytes_por_turno': [len(str(m.get('content', '')).encode('utf-8')) for m in mensajes if isinstance(m, dict)],
        'max_tokens': body.get('max_tokens'),
        'temperature': body.get('temperature'),
        'reasoning_effort': body.get('reasoning_effort'),
        'response_format': formato.get('type') if isinstance(formato, dict) else formato,
        'stream': body.get('stream'),
    }


def _es_json_objeto_completo(texto: str) -> bool:
    """Indica si el texto recibido forma un objeto JSON sintácticamente completo."""
    if not isinstance(texto, str) or not texto.strip():
        return False
    try:
        return isinstance(json.loads(texto), dict)
    except (ValueError, RecursionError):
        return False


def _es_union_evidencias(ramas) -> bool:
    """Detecta uniones por fuente de pares {source_id, quote} en esquemas de evidencia."""
    if not isinstance(ramas, list) or not ramas:
        return False
    return all(
        isinstance(rama, dict)
        and rama.get('type') == 'object'
        and isinstance(rama.get('properties'), dict)
        and set(rama['properties']) == {'source_id', 'quote'}
        for rama in ramas
    )


def _sanear_nodo_gemini(nodo):
    if isinstance(nodo, list):
        for item in nodo:
            _sanear_nodo_gemini(item)
        return
    if not isinstance(nodo, dict):
        return
    for clave_omitida in ('additionalProperties', 'minLength', 'maxLength', 'minItems', 'maxItems'):
        nodo.pop(clave_omitida, None)
    if 'const' in nodo:
        valor = nodo.pop('const')
        if isinstance(valor, bool):
            nodo['type'] = 'boolean'
        elif isinstance(valor, int):
            nodo['type'] = 'integer'
        elif isinstance(valor, float):
            nodo['type'] = 'number'
        elif isinstance(valor, str):
            nodo['type'] = 'string'
            nodo['enum'] = [valor]
        elif valor is None:
            nodo['type'] = 'null'
    if 'enum' in nodo:
        valores_enum = nodo['enum']
        if isinstance(valores_enum, list) and valores_enum and all(isinstance(v, str) for v in valores_enum):
            nodo.setdefault('type', 'string')
        else:
            nodo.pop('enum', None)
    if 'items' in nodo:
        _sanear_nodo_gemini(nodo['items'])
    if 'anyOf' in nodo:
        _sanear_nodo_gemini(nodo['anyOf'])
        if _es_union_evidencias(nodo['anyOf']):
            total_citas = sum(
                len(r.get('properties', {}).get('quote', {}).get('enum') or [])
                for r in nodo['anyOf']
            )
            if len(nodo['anyOf']) > 1 or total_citas > 16:
                fuentes = list(dict.fromkeys(
                    sid
                    for r in nodo['anyOf']
                    for sid in (r.get('properties', {}).get('source_id', {}).get('enum') or [])
                    if isinstance(sid, str)
                ))
                nodo.clear()
                nodo.update({
                    'type': 'object',
                    'properties': {
                        'source_id': {'type': 'string', 'enum': fuentes} if fuentes else {'type': 'string'},
                        'quote': {'type': 'string'},
                    },
                    'required': ['source_id', 'quote'],
                })
                return
    propiedades = nodo.get('properties')
    if isinstance(propiedades, dict):
        requeridos = set(nodo.get('required') or []) if isinstance(nodo.get('required'), list) else set()
        for clave in list(propiedades):
            sub = propiedades[clave]
            _sanear_nodo_gemini(sub)
            if _es_objeto_vacio(sub):
                if clave in requeridos:
                    propiedades[clave] = {'type': 'string'}
                else:
                    del propiedades[clave]


def _adaptar_esquema_gemini(esquema):
    """Devuelve una copia del esquema compatible con la capa OpenAI de Gemini."""
    copia = deepcopy(esquema)
    _sanear_nodo_gemini(copia)
    return copia

class OpenAICompatibleGenerator:
    """Generador con destino, modelo y capacidades declarados en los ajustes.

    El embedder siempre es local (bge-m3); solo la generación va a la nube.
    Los documentos nunca se envían — solo los fragmentos relevantes recuperados.
    """

    def __init__(self, settings):
        self.settings = settings
        self.principal = settings
        self.reserva_usada = False
        self.client = None
        self.transport_retries = 0
        self.supports_streaming = PRESETS[settings.provider]['streaming']

    def __enter__(self):
        # Si en esta misma consulta ya se pasó a la reserva, las etapas siguientes empiezan por ella.
        if getattr(current_execution(), 'usar_reserva', False) and self._reserva_lista():
            self._fijar_reserva(avisar=False)
        else:
            self._abrir_cliente()
        return self

    def _reserva_lista(self) -> bool:
        reserva = getattr(self.principal, 'reserva', None)
        return (reserva is not None and not self.reserva_usada and reserva.remote_confirmed
                and secret_configured(reserva.secret_name))

    def _motivo_sin_reserva(self) -> str:
        """Explica, al agotar los intentos, por qué no se ha pasado a la reserva."""
        if self.reserva_usada:
            return ''
        reserva = getattr(self.principal, 'reserva', None)
        if reserva is None:
            return (' Para que Arkhé continúe solo en estos casos, configura un proveedor de reserva '
                    'en Ajustes → Motor de IA.')
        nombre = PRESETS[reserva.provider]['name']
        if not reserva.remote_confirmed:
            return (f' La reserva ({nombre}) no se ha usado porque falta autorizar su envío: '
                    'Ajustes → Motor de IA → «Autorizar envío a la reserva».')
        if not secret_configured(reserva.secret_name):
            return f' La reserva ({nombre}) no se ha usado porque falta su clave en Ajustes → Motor de IA.'
        return ''

    def _fijar_reserva(self, avisar: bool = True) -> None:
        nombre_principal = self._nombre_proveedor()
        if self.client is not None:
            self.client.close()
            self.client = None
        self.settings = self.principal.reserva
        self.reserva_usada = True
        self.supports_streaming = PRESETS[self.settings.provider]['streaming']
        self._abrir_cliente()
        execution = current_execution()
        if execution is not None:
            execution.usar_reserva = True
        if avisar:
            mensaje = (f'{nombre_principal} sigue sin responder; continúo con {self._nombre_proveedor()} '
                       f'({self.settings.model}), el proveedor de reserva.')
            logger.warning(mensaje)
            emit_live('stage', message=mensaje)

    def _abrir_cliente(self):
        self.settings.require_consent()
        api_key = get_secret(self.settings.secret_name)
        if not api_key:
            raise ProviderError('Falta la clave de API del proveedor. Configúrala en Ajustes.')
        self.client = httpx.Client(
            base_url=self.settings.base_url + '/',
            trust_env=False, follow_redirects=False,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
            timeout=float(self.settings.timeout_seconds),
        )

    def __exit__(self, *_):
        if self.client is not None:
            self.client.close()
            self.client = None

    def _clasificar_http_error(self, response, body=None) -> tuple[str | None, Exception]:
        """Clasifica rechazos de Gemini sin exponer su mensaje ni datos reenviados."""
        generic = f'Error de API del proveedor ({response.status_code}).'
        if response.status_code == 400:
            logger.warning('Petición rechazada con 400 por %s; forma: %s', self._nombre_proveedor(), forma_peticion(body))
        if self.settings.provider != 'gemini' or response.status_code not in (400, 404):
            return None, ProviderError(generic)
        if response.status_code == 404:
            return None, ProviderError('Gemini no encuentra el modelo seleccionado (404). Elige un modelo disponible para tu proyecto en Google AI Studio.')
        try:
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                if len(raw) > 16384:
                    return None, ProviderError(generic)
            data = json.loads(raw)
            if isinstance(data, list) and data and isinstance(data[0], dict):
                data = data[0]
            if not isinstance(data, dict):
                return None, ProviderError(generic)
            error = data.get('error', {})
            if not isinstance(error, dict):
                return None, ProviderError(generic)
            details = error.get('details', [])
            reasons = {item.get('reason') for item in details
                       if isinstance(item, dict) and isinstance(item.get('reason'), str)} if isinstance(details, list) else set()
            message = str(error.get('message', '')).lower()
            logger.warning('Rechazo HTTP %s de Gemini (status=%s, reasons=%s)', response.status_code, error.get('status'), sorted(reasons))
        except (ValueError, TypeError, httpx.HTTPError):
            return None, ProviderError(generic)
        if 'API_KEY_INVALID' in reasons or 'api key not valid' in message:
            return None, AuthorizationError('Gemini rechaza la clave API (400). Comprueba que has guardado una clave de Google AI Studio en Ajustes → Gemini.')
        if 'FAILED_PRECONDITION' == error.get('status'):
            return None, ProviderError('Gemini rechaza las condiciones de acceso del proyecto (400). Comprueba en Google AI Studio la disponibilidad regional y los requisitos de facturación del modelo.')
        if 'empty' in message and any(term in message for term in ('text', 'content', 'parts', 'parameter')):
            return None, ProviderError('Gemini rechaza un turno sin texto en la conversación (400). Vuelve a intentarlo; '
                                       'si se repite, avisa: es un fallo de Arkhé, no de tu configuración.')
        if any(term in message for term in ('reasoning_effort', 'thinking')):
            return None, ProviderError('Gemini rechaza el parámetro de razonamiento para este modelo (400). Comprueba el modelo seleccionado en Ajustes.')
        if any(term in message for term in ('response_schema', 'response_format', 'json_schema', 'schema', 'anyof')):
            return 'schema', ProviderError('Gemini rechaza el esquema de salida (400). En Ajustes, prueba la capacidad JSON objeto; las citas seguirán validándose en Arkhe.')
        if 'model' in message and any(term in message for term in ('not found', 'not supported', 'not available', 'unsupported')):
            return None, ProviderError('Gemini rechaza el modelo seleccionado (400). Elige un modelo disponible para tu proyecto en Google AI Studio.')
        return None, ProviderError('Gemini ha rechazado los parámetros de la petición (400). Revisa en Ajustes la clave, el modelo y la capacidad de salida; no se ha obtenido una respuesta válida.')

    def _http_error(self, response, body=None):
        """Devuelve la excepción clasificada para un error HTTP del proveedor."""
        return self._clasificar_http_error(response, body)[1]

    def _puede_degradar_esquema_gemini(self, body) -> bool:
        """Indica si el cuerpo usó json_schema con Gemini y puede degradar a json_object."""
        return (
            self.settings.provider == 'gemini'
            and isinstance(body, dict)
            and isinstance(body.get('response_format'), dict)
            and body['response_format'].get('type') == 'json_schema'
        )

    def _nombre_proveedor(self) -> str:
        return PRESETS.get(self.settings.provider, {}).get('name') or 'El proveedor'

    def _avisar_reintento(self, status, intento: int, espera: float) -> None:
        motivo = 'ha limitado las peticiones' if status == 429 else 'está saturado'
        detalle = f' (HTTP {status})' if status else ''
        mensaje = (f'{self._nombre_proveedor()} {motivo}{detalle}; reintento {intento} de '
                   f'{len(ESPERAS_REINTENTO)} en {espera:g} s…')
        logger.warning(mensaje)
        emit_live('stage', message=mensaje)

    def _request(self, method: str, path: str, body=None) -> dict:
        if self.client is None:
            raise ProviderError('Generador remoto no inicializado.')
        network_attempts = 0
        saturado_intentos = 0
        schema_fallback_done = False
        while True:
            try:
                with live_transport(self.client):
                    resp = self.client.request(method, path, json=body, extensions=transport_extensions())
                if resp.status_code in (401, 403):
                    raise AuthorizationError(f'Error de autorización con el proveedor ({resp.status_code}). Comprueba tu clave API y saldo en Ajustes.')
                transient = resp.status_code == 429 or 500 <= resp.status_code <= 599
                if transient:
                    retry_after = segundos_retry_after(resp.headers)
                    espera = espera_reintento(saturado_intentos, retry_after)
                    if espera is not None:
                        saturado_intentos += 1
                        self.transport_retries += 1
                        self._avisar_reintento(resp.status_code, saturado_intentos, espera)
                        esperar_cancelable(espera)
                        continue
                    if self._reserva_lista():
                        self._fijar_reserva()
                        raise _CambioAReserva()
                    raise NetworkError(mensaje_saturado(self._nombre_proveedor(), resp.status_code,
                                                        saturado_intentos + 1, retry_after)
                                       + self._motivo_sin_reserva())
                if resp.status_code == 400 and self.settings.provider == 'gemini':
                    categoria, err = self._clasificar_http_error(resp, body)
                    if categoria == 'schema' and not schema_fallback_done and self._puede_degradar_esquema_gemini(body):
                        logger.warning('Gemini rechazó response_format=json_schema (400); reintentando una vez con json_object. Arkhe validará el contrato y las citas.')
                        body = {**body, 'response_format': {'type': 'json_object'}}
                        schema_fallback_done = True
                        continue
                    raise err
                if resp.status_code in (400, 404):
                    raise self._http_error(resp, body)
                resp.raise_for_status()
                data = resp.json()
                if not isinstance(data, dict):
                    raise ValueError
                return data
            except GenerationCancelled:
                raise
            except httpx.TimeoutException:
                if network_attempts == 0:
                    network_attempts += 1
                    self.transport_retries += 1
                    time.sleep(0.5)
                    continue
                if self._reserva_lista():
                    self._fijar_reserva()
                    raise _CambioAReserva() from None
                raise NetworkError('El proveedor agotó el tiempo de espera tras un reintento.'
                                   + self._motivo_sin_reserva()) from None
            except httpx.HTTPStatusError as exc:
                raise self._http_error(exc.response) from None
            except (httpx.RequestError, OSError):
                raise NetworkError('Error de red o conexión con el proveedor.') from None
            except ProviderError:
                raise
            except ValueError:
                raise ProviderError('El proveedor devolvió una respuesta HTTP que no es JSON válido.') from None

    def _payload(self, messages) -> dict:
        """Genera una respuesta JSON usando el proveedor.

        La capacidad declarada del preset determina el formato solicitado.
        El contrato compacto acompaña siempre al mensaje de sistema.
        El servicio valida el JSON antes de guardarlo.
        """
        model = self.settings.model
        messages = mensajes_sin_vacios(deepcopy(messages))
        schema = response_schema(messages, getattr(self, 'response_schema', None))
        instruction = 'Devuelve solo JSON válido. Esquema JSON obligatorio: ' + compact(schema)
        system = next((message for message in messages if message.get('role') == 'system'), None)
        if system is None:
            messages.insert(0, {'role': 'system', 'content': instruction})
        else:
            system['content'] += '\n' + instruction
        body = {
            'model': model,
            'messages': messages,
            'max_tokens': self.settings.max_output_tokens,
            'stream': False,
        }
        if not (self.settings.provider == 'gemini' and _gemini_sin_temperatura_cero(model) and self.settings.temperature == 0):
            body['temperature'] = self.settings.temperature
        if self.settings.provider == 'gemini' and _gemini_admite_razonamiento(model):
            body['reasoning_effort'] = 'high' if self.settings.think else 'low'
        if self.settings.provider == 'deepseek' and model in ('deepseek-flash', 'deepseek-v4-pro'):
            body['thinking'] = {'type': 'enabled' if self.settings.think else 'disabled'}
        # El formato depende de la capacidad declarada, no del nombre del proveedor.
        if self.settings.response_format == 'json_object':
            body['response_format'] = {'type': 'json_object'}

        if self.settings.response_format == 'json_schema':
            if self.settings.provider == 'gemini':
                body['response_format'] = {
                    'type': 'json_schema',
                    'json_schema': {'name': 'docente_response', 'schema': _adaptar_esquema_gemini(schema)},
                }
            else:
                body['response_format'] = {
                    'type': 'json_schema',
                    'json_schema': {'name': 'docente_response', 'strict': True, 'schema': schema},
                }

        return body

    def generate(self, messages):
        try:
            return self._validate(self._request('POST', 'chat/completions', self._payload(messages)))
        except _CambioAReserva:
            # La carga útil depende del proveedor (modelo, formato): se reconstruye para la reserva.
            return self.generate(messages)

    def _metrics(self, usage) -> dict:
        usage = usage if isinstance(usage, dict) else {}
        return {
            'prompt_eval_count': usage.get('prompt_tokens'),
            'eval_count': usage.get('completion_tokens'),
            'provider': self.settings.provider,
            'model': self.settings.model,
            'transport_retries': self.transport_retries,
            'reserva': self.reserva_usada,
            **({'proveedor_principal': self.principal.provider, 'modelo_principal': self.principal.model}
               if self.reserva_usada else {}),
        }

    def generate_stream(self, messages, on_chunk):
        try:
            return self._generate_stream_una_vez(messages, on_chunk)
        except _CambioAReserva:
            # Solo se cambia antes de recibir texto: no se mezclan salidas de dos proveedores.
            if self.supports_streaming:
                return self.generate_stream(messages, on_chunk)
            return self.generate(messages)

    def _generate_stream_una_vez(self, messages, on_chunk):
        if self.client is None:
            raise ProviderError('Generador remoto no inicializado.')
        body = self._payload(messages)
        body['stream'] = True
        network_attempts = 0
        saturado_intentos = 0
        schema_fallback_done = False
        while True:
            chunks, size, usage, finish = [], 0, {}, None
            retry_schema = False
            saw_done = False
            events_count = 0
            try:
                with live_transport(self.client), self.client.stream('POST', 'chat/completions', json=body,
                                                                           extensions=transport_extensions()) as response:
                    if response.status_code in (401, 403):
                        raise AuthorizationError('El proveedor rechazó la autorización.')
                    if response.status_code == 429 or 500 <= response.status_code <= 599:
                        raise ProveedorSaturado('El proveedor no está disponible temporalmente.',
                                                response.status_code, segundos_retry_after(response.headers))
                    if response.status_code == 400 and self.settings.provider == 'gemini':
                        categoria, err = self._clasificar_http_error(response, body)
                        if categoria == 'schema' and not schema_fallback_done and self._puede_degradar_esquema_gemini(body):
                            logger.warning('Gemini rechazó response_format=json_schema (400); reintentando una vez con json_object. Arkhe validará el contrato y las citas.')
                            body = {**body, 'response_format': {'type': 'json_object'}}
                            schema_fallback_done = True
                            retry_schema = True
                        else:
                            raise err
                    elif response.status_code in (400, 404):
                        raise self._http_error(response, body)
                    if not retry_schema:
                        response.raise_for_status()
                        with live_transport(response):
                            for line in response.iter_lines():
                                if current_execution(): current_execution().check()
                                if not line.startswith('data:'): continue
                                value = line[5:].strip()
                                if not value: continue
                                if value == '[DONE]':
                                    saw_done = True
                                    break
                                event = json.loads(value)
                                if not isinstance(event, dict): raise ProviderError('Evento remoto inválido.')
                                events_count += 1
                                if isinstance(event.get('error'), dict):
                                    err_obj = event['error']
                                    err_code = err_obj.get('code')
                                    err_status = err_obj.get('status')
                                    logger.warning('Error en stream de %s (code=%s, status=%s, chunks=%s)',
                                                   self.settings.provider, err_code, err_status, len(chunks))
                                    if err_code in (401, 403) or err_status in ('UNAUTHENTICATED', 'PERMISSION_DENIED'):
                                        raise AuthorizationError('El proveedor rechazó la autorización durante la generación.')
                                    if (isinstance(err_code, int) and (err_code == 429 or 500 <= err_code <= 599)) or err_status in (
                                        'RESOURCE_EXHAUSTED', 'UNAVAILABLE', 'INTERNAL', 'DEADLINE_EXCEEDED'
                                    ):
                                        raise ProveedorSaturado('El proveedor interrumpió la generación temporalmente.',
                                                                err_code if isinstance(err_code, int) else None)
                                    raise ProviderError('El proveedor devolvió un error durante la transmisión.')
                                if isinstance(event.get('usage'), dict): usage = event['usage']
                                choices = event.get('choices', [])
                                if not choices: continue
                                choice = choices[0]
                                delta = choice.get('delta')
                                if delta is None:
                                    delta = {}
                                if not isinstance(delta, dict) or delta.get('tool_calls'):
                                    raise ProviderError('Mensaje remoto inválido o petición de herramientas.')
                                text = delta.get('content') or ''
                                if not isinstance(text, str): raise ProviderError('Texto remoto inválido.')
                                size += len(text.encode('utf-8'))
                                if size > 100_000: raise ProviderError('Respuesta remota demasiado grande.')
                                if text:
                                    chunks.append(text)
                                    on_chunk(text)
                                fr = choice.get('finish_reason')
                                if isinstance(fr, str) and fr.strip():
                                    finish = fr.strip().lower()
                if retry_schema:
                    continue
                content = ''.join(chunks)
                if finish is None:
                    if _es_json_objeto_completo(content):
                        logger.warning(
                            'Stream de %s cerrado sin finish_reason (done=%s, eventos=%s, bytes=%s), '
                            'pero el objeto JSON está completo; se valida localmente.',
                            self.settings.provider, saw_done, events_count, size,
                        )
                        finish = 'stop'
                    elif not content.strip():
                        if not saw_done:
                            logger.warning(
                                'Stream de %s cerrado prematuramente sin contenido ni finish_reason (eventos=%s).',
                                self.settings.provider, events_count,
                            )
                            raise NetworkError('El proveedor cerró la conexión antes de emitir respuesta.')
                        logger.warning(
                            'Stream de %s finalizado con [DONE] sin contenido ni finish_reason (eventos=%s, usage=%s).',
                            self.settings.provider, events_count, usage,
                        )
                        raise ProviderError(
                            'El proveedor cerró la respuesta sin contenido ni motivo de cierre. '
                            'Comprueba el límite de tokens de salida en Ajustes.'
                        )
                    else:
                        logger.warning(
                            'Stream de %s cerrado con JSON incompleto sin finish_reason (done=%s, eventos=%s, bytes=%s).',
                            self.settings.provider, saw_done, events_count, size,
                        )
                        if saw_done:
                            raise GenerationLengthError(
                                'La respuesta del proveedor quedó incompleta; reduce a un máximo de cinco claims y redacta de forma concisa.',
                                content=content,
                                metrics=self._metrics(usage),
                            )
                        raise NetworkError('La transmisión se interrumpió antes de completar el JSON.')
                return self._validate({'usage': usage, 'choices': [{
                    'finish_reason': finish, 'message': {'content': content}}]})
            except GenerationCancelled:
                raise
            except (httpx.RequestError, NetworkError) as exc:
                # Repetir transporte solo antes de mostrar texto; no concatenar salidas de dos peticiones.
                if current_execution(): current_execution().check()
                if isinstance(exc, ProveedorSaturado) and not chunks:
                    espera = espera_reintento(saturado_intentos, exc.retry_after)
                    if espera is not None:
                        saturado_intentos += 1
                        self.transport_retries += 1
                        self._avisar_reintento(exc.status, saturado_intentos, espera)
                        esperar_cancelable(espera)
                        continue
                    if self._reserva_lista():
                        self._fijar_reserva()
                        raise _CambioAReserva() from exc
                    raise NetworkError(mensaje_saturado(self._nombre_proveedor(), exc.status,
                                                        saturado_intentos + 1, exc.retry_after)
                                       + self._motivo_sin_reserva()) from exc
                if network_attempts == 0 and not chunks:
                    network_attempts += 1
                    self.transport_retries += 1
                    execution = current_execution()
                    if execution:
                        if execution.cancelled.wait(0.5): execution.check()
                    else: time.sleep(0.5)
                    continue
                if not chunks and self._reserva_lista():
                    self._fijar_reserva()
                    raise _CambioAReserva() from exc
                if isinstance(exc, httpx.TimeoutException):
                    detail = 'El proveedor agotó el tiempo de espera durante la generación.'
                elif isinstance(exc, NetworkError):
                    detail = 'El proveedor sigue temporalmente indisponible o ha limitado las peticiones.'
                else:
                    detail = 'Se perdió la conexión con el proveedor durante la generación.'
                state = (' Se recibió texto parcial; no se ha guardado como resultado válido.' if chunks
                         else ' No se recibió texto; se ha agotado el único reintento automático.')
                raise NetworkError(detail + state) from exc
            except httpx.HTTPStatusError as exc:
                raise ProviderError(f'Error de API del proveedor ({exc.response.status_code}).') from None
            except (ValueError, UnicodeError) as exc:
                if isinstance(exc, ProviderError): raise
                raise ProviderError('Evento JSON remoto inválido.') from exc

    def _validate(self, data):
        choices = data.get('choices', [])
        if not choices:
            raise ProviderError('El proveedor no devolvió ninguna opción de respuesta.')
        choice = choices[0]
        finish = choice.get('finish_reason')
        if isinstance(finish, str):
            finish = finish.strip().lower() or None
        metrics = self._metrics(data.get('usage'))
        message = choice.get('message', {})
        if finish == 'length':
            raise GenerationLengthError('Generación detenida por límite de tokens; reduce a un máximo de cinco claims y redacta de forma concisa.',
                                        content=message.get('content', '') if isinstance(message, dict) else '', metrics=metrics)
        if finish is None and self.settings.provider == 'gemini' and isinstance(message, dict) and not message.get('tool_calls') and _es_json_objeto_completo(message.get('content', '')):
            logger.warning('Gemini devolvió un objeto JSON completo sin finish_reason; se continúa con la validación local.')
            finish = 'stop'
        if finish != 'stop':
            raise ProviderError(f'El proveedor terminó con motivo inesperado: {finish!r}.')

        if not isinstance(message, dict) or message.get('tool_calls'):
            raise ProviderError('Mensaje remoto inválido o petición de herramientas no permitida.')
        # No almacenar el razonamiento interno del proveedor.
        content = message.get('content', '')
        if not isinstance(content, str) or not content.strip():
            raise ProviderError('El proveedor devolvió contenido vacío.')
        if len(content.encode('utf-8')) > 100_000:
            raise ProviderError('Respuesta remota demasiado grande.')

        return {'content': content, 'metrics': metrics}
