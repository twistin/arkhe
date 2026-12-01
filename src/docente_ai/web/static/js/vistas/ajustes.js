import { ensureRemoteConsent } from '../componentes/consentimiento.js';
import { api } from '../api.js';
import { checkStatus, refresh } from '../componentes/trabajos.js';
import { view, store, subjectName } from '../state.js';
import { $, navigate, dialog, modal, render, toast, e, header, icon, option } from '../ui.js';
// Módulo local: responsabilidad separada sin alterar el contenido.

export function runStatsPanel() {
  const stats = store.selectedRunStats || store.state.run_stats;
  if (!stats) return '';
  const names = {
    json_format: 'Formato JSON',
    contract: 'Contrato',
    extra_fields: 'Campos extra',
    invalid_enum: 'Valor no permitido',
    quote_unresolved: 'Cita no resoluble',
    length: 'Límite de tokens',
    network: 'Red o disponibilidad',
    authorization: 'Autorización',
    source_changed: 'Fuente cambiada',
    context_budget: 'Presupuesto de contexto',
    provider: 'Proveedor',
    internal: 'Otro fallo',
    legacy_untyped: 'Histórico sin tipo registrado'
  };
  return [
    `<section class="panel"><div class="panel-header"><h2>Calidad de generación</h2>`,
    `</div><form data-form="run-stats"><label class="label" for="stats-limit">Últimas `,
    `ejecuciones</label><div class="form-footer"><input id="stats-limit" name="limit" `,
    `type="number" min="1" max="10000" value="${e(stats.limit)}`,
    `" required><button class="button small" type="submit">Actualizar</button></div>`,
    `<div class="form-error" role="alert"></div></form><p class="muted-small">${e(stats.total)}`,
    ` ejecuciones · porcentajes sobre el total seleccionado.</p>`,
    [
      `${
        [
          ['draft', 'Borradores válidos'],
          ['failed', 'Fallidas'],
          ['abstained', 'Sin respaldo']
        ].map(([key, label]) => [
          [
            `<div class="setting-row"><span>${e(label)}</span><strong>${e(stats.counts[key])} · ${e(stats.rates[key])}`
          ].join(''),
          `%</strong></div>`
        ].join('')).join('')
      }`
    ].join(''),
    [
      `<p class="muted-small">${e(stats.repaired_drafts)} borradores recuperados mediante reparación · `
    ].join(''),
    `${e(stats.counts.cancelled)} canceladas · ${e(stats.counts.running)}`,
    ` en curso.</p><details class="metadata"><summary>Errores por tipo</summary>`,
    [
      `${
        Object.entries(stats.errors).map(([key, count]) => [
            `<div class="setting-row"><span>${e(names[key]||key)}</span><strong>${e(count)}</strong></div>`
          ].join('')).join('') ||
          '<p class="muted-small">Sin errores en este periodo.</p>'
      }`
    ].join(''),
    `</details></section>`
  ].join('');
}

export function providerSettingsPanel() {
  const info = store.state.provider_info || {},
    presets = store.state.provider_presets || {},
    current = store.state.generation_provider || 'ollama',
    activeModel = info.model || store.state.generation_model || '',
    presetFmt = presets[current]?.models?.[activeModel] ?? presets[current]?.response_format ?? '',
    selectedFmt = info.response_format && info.response_format !== presetFmt ? info.response_format : '',
    defaultFmtLabel = presetFmt ? `Usar capacidad del preset (${presetFmt})` : 'Usar capacidad del preset',
    modelChoices = current === 'ollama' ?
      (store.modelStatus?.ollama_models || []) :
      Object.keys(presets[current]?.models || {});
  return [
    `<section class="panel"><div class="panel-header"><h2>Motor de IA</h2><button `,
    [
      `class="icon-button" data-action="status" aria-label="Comprobar conexión">${icon('refresh')}`
    ].join(''),
    `</button></div><p>${e(info.indicator||'Proveedor sin configurar')}`,
    `</p><p class="muted-small">Embeddings siempre locales. Biblioteca y diario `,
    `permanecen en tu equipo.</p><form data-form="models" class="model-form"><div `,
    `class="field"><label class="label" for="model-provider">Proveedor</label><select `,
    `name="provider" id="model-provider">`,
    `${
      Object.entries(presets).map(([key, p]) => option(key, p.name, current)).join('')
    }`,
    `</select></div><div class="field"><label class="label" for="model-generation">`,
    `Modelo generativo</label><input id="model-generation" name="generation" value="`,
    `${e(info.model||store.state.generation_model)}`,
    `" required list="provider-models"><datalist id="provider-models">`,
    [
      `${
        modelChoices.map(m => `<option value="${e(m)}">`).join('')
      }`
    ].join(''),
    `</datalist></div><div class="field custom-only" ${current!=='custom'?'hidden':''}`,
    `><label class="label" for="provider-url">URL base HTTPS</label><input `,
    `name="base_url" id="provider-url" type="url" value="${e(info.base_url||'')}`,
    `" placeholder="https://servidor.example/v1"></div><div class="field remote-only" `,
    `${!info.is_remote?'hidden':''}`,
    `><label class="label" for="model-apikey">Clave del proveedor</label><input `,
    [
      `id="model-apikey" name="api_key" type="password" autocomplete="off" value=""><p class="field-note">`
    ].join(''),
    `${store.state.api_key_configured?'Clave configurada.':'Clave pendiente.'}`,
    ` Se guarda en el Llavero; deja vacío para conservarla.</p><button type="button" `,
    `class="button ghost small" data-action="delete-api-key">Borrar clave del `,
    `proveedor activo</button><label class="label" for="response-format">Capacidad `,
    `declarada de salida</label><select id="response-format" name="response_format">`,
    [
      `${
        [
          ['', defaultFmtLabel],
          ['none', 'Sin response_format'],
          ['json_object', 'JSON object'],
          ['json_schema', 'JSON schema']
        ].map(([key, label]) => option(key, label, selectedFmt)).join('')
      }`
    ].join(''),
    `</select></div>${panelReserva(info, presets)}`,
    `<div class="field"><label class="label" for="model-embeddings">`,
    `Embeddings (Ollama local)</label><input name="embeddings" id="model-embeddings" value="`,
    `${e(store.modelStatus?.embeddings||'bge-m3')}`,
    `" required></div><div class="form-error" role="alert"></div><button `,
    `class="button small" type="submit">Guardar proveedor</button></form>`,
    [
      `${
        info.is_remote ? [
          `<p class="field-note">`,
          [
            `${
        info.remote_confirmed ? 'Envío remoto confirmado para este destino.' :
          'Antes de consultar se pedirá autorización para enviar la pregunta y los fragmentos.'
        }`
          ].join(''),
          `</p><button class="button ghost small" data-action="confirm-provider">Revisar y `,
          `confirmar envío</button>`
        ].join('') : ''
      }`
    ].join(''),
    `</section>`
  ].join('');
}

// Proveedor de reserva: solo entra si el principal sigue saturado tras sus reintentos.
export function panelReserva(info, presets) {
  const reserva = info.reserva || null,
    elegido = reserva?.provider || '',
    candidatos = store.state.proveedores_reserva || [],
    modelos = elegido ? Object.keys(presets[elegido]?.models || {}) : [],
    estadoClave = reserva?.api_key_configured ? 'Clave de reserva configurada.' : 'Clave de reserva pendiente.',
    estadoEnvio = reserva?.remote_confirmed ?
      `Envío a ${reserva.name} (${reserva.data_residency}) autorizado.` :
      'Falta autorizar el envío a este destino; sin autorización la reserva no se usa.';
  return [
    `<fieldset class="reserva-proveedor remote-only" ${!info.is_remote ? 'hidden' : ''}>`,
    `<legend>Proveedor de reserva</legend><p class="field-note">Si el proveedor principal sigue `,
    `saturado tras sus reintentos, Arkhé continúa la consulta con este y la propuesta lo indica.</p>`,
    `<div class="field"><label class="label" for="fallback-provider">Reserva</label>`,
    `<select name="fallback_provider" id="fallback-provider">${option('', 'Sin reserva', elegido)}`,
    `${candidatos.map(clave => option(clave, presets[clave]?.name || clave, elegido)).join('')}</select></div>`,
    `<div class="field fallback-only" ${!elegido ? 'hidden' : ''}><label class="label" `,
    `for="fallback-model">Modelo de reserva</label><input id="fallback-model" name="fallback_model" `,
    `value="${e(reserva?.model || '')}" list="fallback-models"><datalist id="fallback-models">`,
    `${modelos.map(m => `<option value="${e(m)}">`).join('')}</datalist>`,
    `<label class="label" for="fallback-apikey">Clave del proveedor de reserva</label>`,
    `<input id="fallback-apikey" name="fallback_api_key" type="password" autocomplete="off" value="">`,
    `<p class="field-note">${e(estadoClave)} Se guarda en el Llavero; deja vacío para conservarla.</p>`,
    `${reserva ? `<p class="field-note">${e(estadoEnvio)}</p>` : ''}`,
    `${reserva && !reserva.remote_confirmed ? [
      `<button type="button" class="button ghost small" data-action="confirm-fallback">`,
      `Autorizar envío a la reserva</button>`
    ].join('') : ''}`,
    `</div></fieldset>`
  ].join('');
}

const dias = ['', 'Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'];

function horarioRegla(regla) {
  const [horas, minutos] = regla.start_time.split(':').map(Number);
  const fin = horas * 60 + minutos + regla.duration_minutes;
  const horaFinal = [
    `${String(Math.floor(fin / 60) % 24).padStart(2, '0')}:${String(fin % 60).padStart(2, '0')}`
  ].join('');
  return `${e(regla.start_time)}–${e(horaFinal)} · ${e(regla.room || 'Aula sin indicar')}`;
}

function excepcionHorario(excepcion, regla) {
  const contenido = excepcion.cancelled ?
    'Clase cancelada' :
    horarioRegla({
      ...regla,
      ...excepcion
    });
  return `<small>${e(excepcion.date)} · ${contenido}</small>`;
}

function grupoHorario(grupo, reglas, excepciones) {
  const sesiones = reglas.filter(regla => regla.group_id === grupo.id)
    .sort((a, b) => a.weekday - b.weekday || a.start_time.localeCompare(b.start_time));
  const filas = sesiones.map(regla => {
    const cambios = excepciones.filter(item => item.schedule_rule_id === regla.id)
      .sort((a, b) => a.date.localeCompare(b.date))
      .map(item => excepcionHorario(item, regla)).join('');
    return `<small>${e(dias[regla.weekday])} · ${horarioRegla(regla)}</small>${cambios}`;
  }).join('') || '<small>Sin horario. Importa o crea las reglas de este grupo.</small>';
  return `<div class="setting-row"><span>${e(grupo.name)} (${e(grupo.level)})${filas}</span></div>`;
}

export function schedulePanel() {
  const {
    groups = [], schedule_rules = [], calendar_exceptions = []
  } = store.state.config;
  const grupos = groups.map(grupo => grupoHorario(grupo, schedule_rules, calendar_exceptions)).join('');
  return `<section class="panel"><div class="panel-header"><h2>Horario y Calendario</h2>` + [
      `<button class="button primary small" data-action="download-calendar">${icon('download')}`,
      `Descargar .ics</button>`
    ].join('') +
    '</div><p class="muted-small">Sincroniza tus clases semanales con Apple Calendar, Google Calendar u Outlook, ' +
    'con recordatorios configurados 15 min antes.</p>' +
    (grupos ||
      '<p class="muted-small">Crea grupos y horarios o importa tu configuración para ver las clases.</p>') +
    '</section>';
}

function panelMaterias() {
  return [
    `<section class="panel"><div class="panel-header"><h2>Materias</h2><button `,
    `class="button small" data-action="new-subject">${icon('plus')}Añadir</button></div>`,
    [
      `${
        store.state.config.subjects.map(s => [
          `<div class="setting-row"><span>${e(s.name)}<small>`,
          `${e(store.state.documents.filter(d=>d.subjects.includes(s.id)).length)}`,
          ` ${store.state.documents.filter(d=>d.subjects.includes(s.id)).length === 1 ? 'documento' : 'documentos'}`,
          `</small></span><button class="icon-button" data-edit-subject="${e(s.id)}`,
          `" aria-label="Editar ${e(s.name)}">${icon('edit')}</button></div>`
        ].join('')).join('') || '<p class="muted-small">Crea una materia para empezar a organizar tus fuentes.</p>'
      }`
    ].join(''),
    `</section>`
  ].join('');
}

function panelGrupos() {
  return [
    `<section class="panel"><div class="panel-header"><h2>Grupos</h2><button `,
    `class="button small" data-action="new-group">${icon('plus')}Añadir</button></div>`,
    [
      `${
        store.state.config.groups.map(g => [
            [
              `<div class="setting-row"><span>${e(g.name)}<small>${e(subjectName(g.subject_id))} · ${e(g.level)}`
            ].join(''),
            [
              `</small></span><button class="icon-button" data-edit-group="${e(g.id)}" aria-label="Editar `
            ].join(''),
            `${e(g.name)}">${icon('edit')}</button></div>`
          ].join('')).join('') ||
          '<p class="muted-small">Añade tus grupos para preparar propuestas adaptadas a su nivel.</p>'
      }`
    ].join(''),
    `</section>`
  ].join('');
}

function panelConocimiento() {
  return [
    `<section class="panel"><div class="panel-header"><h2>Tu carpeta de conocimiento</h2>`,
    [
      `${icon('folder')}</div><p class="muted-small">Los documentos permanecen en tu equipo. Fuentes `
    ].join(''),
    `documentales y materiales propios se guardan por separado.</p><p class="path">`,
    [
      `${e(store.state.knowledge_path)}</p><button class="button" data-action="reveal">${icon('external')}`
    ].join(''),
    `Abrir en Finder</button><button class="button ghost" data-action="scan">Revisar `,
    `archivos</button></section>`
  ].join('');
}

export function settings() {
  return header('MI ESPACIO', 'A tu manera.', 'Organiza tus materias, grupos y entorno de trabajo local.') + [
    [
      `<div class="settings-grid">${runStatsPanel()}\n  ${panelMaterias()}\n  ${panelGrupos()}\n  `
    ].join(''),
    `${schedulePanel()}\n  ${panelConocimiento()}\n  ${providerSettingsPanel()}`,
    `</div><div class="form-footer"><span></span><button class="button ghost small" `,
    `data-action="shutdown-dialog">Cerrar Arkhé</button></div>`
  ].join('');
}

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionShutdownDialog() {
  modal('Cerrar tu espacio', [
    `<p>Se cerrará el servidor local. Tus documentos y propuestas quedan `,
    `guardados.</p><div class="dialog-actions"><button class="button ghost" `,
    `data-action="close-dialog">Volver</button><button class="button primary" `,
    `data-action="shutdown">Cerrar Arkhé</button></div>`
  ].join(''));
}

async function accionShutdown() {
  await api('/shutdown', {});
  store.isClosed = true;
  clearInterval(store.monitorTimer);
  dialog.close();
  $('#connection').disabled = true;
  $('#connection').innerHTML = 'Arkhé cerrado';
  render();
}

async function accionDeleteApiKey() {
  await api('/secrets/provider', undefined, {
    method: 'DELETE'
  });
  await refresh();
  await checkStatus();
  toast(store.state.api_key_configured ? 'Entrada borrada; sigue configurada desde el entorno.' :
    'Clave borrada del Llavero.');
}

async function accionStatus() {
  await checkStatus();
  if (view() !== 'ajustes') {
    navigate('ajustes');
  }
}

async function formularioRunStats({data}) {
  store.selectedRunStats = await api('/runs/stats?limit=' + encodeURIComponent(data.limit));
  render();
}

async function formularioModels({form, data}) {
  const provider = data.provider || 'ollama';
  const generation = data.generation;
  await api('/models', {
    ...data,
    provider,
    generation
  });
  if (form.elements.api_key) form.elements.api_key.value = '';
  if (form.elements.fallback_api_key) form.elements.fallback_api_key.value = '';
  await refresh();
  await checkStatus();
  toast('Configuración de motor actualizada.');
  await ensureRemoteConsent();
  await refresh();
}

export const actions = {
  'logout': accionLogout,
  'shutdown-dialog': accionShutdownDialog,
  'shutdown': accionShutdown,
  'delete-api-key': accionDeleteApiKey,
  'status': accionStatus,
};

export const forms = {
  'run-stats': formularioRunStats,
  'models': formularioModels,
};

export const events = {
  'change': {
    '#model-provider': event => {
      const form = event.target.closest('form');
      const preset = store.state.provider_presets[event.target.value];
      const isDS = preset.transport !== 'ollama';
      const models = isDS ? Object.keys(preset.models || {}) : (store.modelStatus?.ollama_models || []);
      form.elements.generation.value = models[0] || '';
      const datalist = form.querySelector('#provider-models');
      if (datalist) datalist.innerHTML = models.map(m => `<option value="${e(m)}">`).join('');
      const formatSelect = form.elements.response_format;
      if (formatSelect) {
        formatSelect.value = '';
        if (formatSelect.options[0]) {
          formatSelect.options[0].textContent = preset.response_format ?
            `Usar capacidad del preset (${preset.response_format})` :
            'Usar capacidad del preset';
        }
      }
      form.elements.base_url.value = preset.base_url;
      form.querySelectorAll('.custom-only').forEach(el => el.hidden = event.target.value !== 'custom');
      form.querySelectorAll('.remote-only').forEach(el => el.hidden = !isDS);
      form.querySelectorAll('.ollama-only').forEach(el => el.hidden = isDS);
      // La reserva no puede coincidir con el principal: si coincide, se quita.
      if (form.elements.fallback_provider?.value === event.target.value) {
        form.elements.fallback_provider.value = '';
        form.querySelectorAll('.fallback-only').forEach(el => el.hidden = true);
      }
    },
    '#fallback-provider': event => {
      const form = event.target.closest('form');
      const preset = store.state.provider_presets[event.target.value];
      const models = Object.keys(preset?.models || {});
      form.elements.fallback_model.value = models[0] || '';
      const datalist = form.querySelector('#fallback-models');
      if (datalist) datalist.innerHTML = models.map(m => `<option value="${e(m)}">`).join('');
      form.querySelectorAll('.fallback-only').forEach(el => el.hidden = !event.target.value);
    },
  },
};


async function accionLogout() {
  await api('/logout', {});
  location.href = '/login';
}
