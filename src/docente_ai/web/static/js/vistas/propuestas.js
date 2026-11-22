import { confirmar } from '../componentes/dialogo.js';
import { api } from '../api.js';
import { ensureRemoteConsent } from '../componentes/consentimiento.js';
import { queue, refresh } from '../componentes/trabajos.js';
import { $, dialog, render, toast, dateLabel, e, subjectStyle, header, icon, modal, option, primary } from '../ui.js';
import { resultHTML } from '../componentes/documentos.js';
import { draft, store, subjectName } from '../state.js';
// Módulo local: responsabilidad separada sin alterar el contenido.

export function proposals() {
  const runs = store.state.runs.filter(r => r.kind === 'proposal');
  const groups = store.state.config.groups;
  if (store.currentRun?.request.pedagogy) return [
    `<button class="button ghost small" data-action="close-run">${icon('arrowleft')}Volver a mis propuestas</button>`,
    resultHTML(store.currentRun)
  ].join('');
  return header('TALLER DOCENTE', 'De las fuentes a la clase.',
      'Propuestas a tu medida, para revisar y hacer tuyas.', primary('Nueva propuesta', 'new-proposal',
        'plus')) +
    (runs.length ? [
        `<div class="library-summary"><span>${e(runs.length)} `,
        `${runs.length===1?'propuesta guardada':'propuestas guardadas'}`,
        [
          `</span><span>Revisa cada propuesta antes de utilizarla</span></div><div class="proposal-list">`
        ].join(''),
        `${runs.map(tarjetaPropuesta).join('')}</div>`
      ].join('') : [
        `<section class="empty-library"><div class="onboarding-mark">${icon('document')}`,
        `</div><h2>Una clase empieza con una buena idea.</h2><p>Elige un grupo, un tema y `,
        [
          `el tiempo disponible. El asistente propondrá objetivos y actividades con base en tu biblioteca.</p>`
        ].join(''),
        `${primary('Preparar una propuesta','new-proposal','plus')}`,
        `<span class="format-hint">Tú decides qué llevar al aula.</span></section>`
      ].join(''));
}

export function proximasSesionesGrupo(groupId, fromDate = null, limit = 8) {

  const config = store.state?.config;
  if (!config) return [];
  const group = (config.groups || []).find(g => g.id === groupId);
  if (!group) return [];
  const year = (config.academic_years || []).find(y => y.id === group.academic_year_id);
  const rules = (config.schedule_rules || []).filter(r => r.group_id === groupId);
  if (!rules.length || !year) return [];

  const startRef = fromDate ? new Date(fromDate + 'T00:00:00') : new Date();
  startRef.setHours(0, 0, 0, 0);

  const exceptions = new Map();
  (config.calendar_exceptions || []).forEach(e => {
    exceptions.set(`${e.schedule_rule_id}:${e.date}`, e);
  });

  const yearStart = new Date(year.start_date + 'T00:00:00');
  const yearEnd = new Date(year.end_date + 'T23:59:59');

  const upcoming = [];
  for (let i = 0; i < 90 && upcoming.length < limit; i++) {
    const current = new Date(startRef);
    current.setDate(startRef.getDate() + i);
    if (current < yearStart || current > yearEnd) continue;
    const isoDate = [current.getFullYear(), String(current.getMonth() + 1).padStart(2, '0'),
      String(current.getDate()).padStart(2, '0')].join('-');
    const isoDay = current.getDay() === 0 ? 7 : current.getDay();

    for (const rule of rules) {
      if (rule.weekday !== isoDay) continue;
      const validFrom = new Date(rule.valid_from + 'T00:00:00');
      const validTo = new Date(rule.valid_to + 'T23:59:59');
      if (current < validFrom || current > validTo) continue;

      const exc = exceptions.get(`${rule.id}:${isoDate}`);
      if (exc?.cancelled) continue;

      const startTime = exc?.start_time || rule.start_time;
      const duration = exc?.duration_minutes || rule.duration_minutes;
      const f = new Intl.DateTimeFormat('es', { weekday: 'long', day: 'numeric', month: 'long' }).format(current);
      const cap = f.charAt(0).toUpperCase() + f.slice(1);
      upcoming.push({
        date: isoDate,
        label: `${cap} · ${startTime} (${duration} min)`,
        duration: duration
      });
      if (upcoming.length >= limit) break;
    }
  }
  return upcoming;
}

export function grupoTieneClaseEnFecha(groupId, dateStr) {
  if (!dateStr || dateStr === '__custom__') return false;
  const config = store.state?.config;
  if (!config) return false;
  const group = (config.groups || []).find(g => g.id === groupId);
  if (!group) return false;
  const rules = (config.schedule_rules || []).filter(r => r.group_id === groupId);
  if (!rules.length) return false;
  const current = new Date(dateStr + 'T12:00:00');
  const isoDay = current.getDay() === 0 ? 7 : current.getDay();
  const exceptions = new Map();
  (config.calendar_exceptions || []).forEach(e => {
    exceptions.set(`${e.schedule_rule_id}:${e.date}`, e);
  });
  for (const rule of rules) {
    if (rule.weekday !== isoDay) continue;
    const validFrom = new Date(rule.valid_from + 'T00:00:00');
    const validTo = new Date(rule.valid_to + 'T23:59:59');
    if (current < validFrom || current > validTo) continue;
    const exc = exceptions.get(`${rule.id}:${dateStr}`);
    if (exc?.cancelled) continue;
    return true;
  }
  return false;
}

export function sessionOptions(groupId, selectedDate = '') {
  const upcoming = proximasSesionesGrupo(groupId);
  const isCustom = selectedDate && selectedDate !== '' && !upcoming.some(s => s.date === selectedDate);
  const options = [];
  upcoming.forEach((s, idx) => {
    const isSel = s.date === selectedDate || (!selectedDate && idx === 0);
    const label = `${e(s.label)}${idx === 0 ? ' (próxima clase)' : ''}`;
    options.push(`<option value="${e(s.date)}" ${isSel ? 'selected' : ''}>${label}</option>`);
  });
  const sinFechaSel = selectedDate === '' && upcoming.length ? '' : (!upcoming.length ? 'selected' : '');
  options.push(`<option value="" ${sinFechaSel}>Sin fecha (no vincular a una sesión)</option>`);
  options.push(`<option value="__custom__" ${isCustom ? 'selected' : ''}>Elegir otra fecha...</option>`);
  return options.join('');
}

export function proposalModal(session = null, preset = null) {
  if (!store.state.config.groups.length) {
    modal('Primero, tu grupo', [
      `<p>Para preparar una propuesta útil necesitamos conocer el nivel y la materia `,
      [
        `del grupo.</p><div class="dialog-actions">${primary('Añadir un grupo','new-group')}</div>`
      ].join('')
    ].join(''));
    return;
  }
  const group = preset?.group || session?.group_id ||
    draft('proposal-form', 'group', store.state.config.groups[0].id);
  const duration = preset?.duration || session?.duration_minutes ||
    draft('proposal-form', 'duration', '60');
  const upcoming = proximasSesionesGrupo(group);
  const defaultDate = upcoming[0]?.date || '';
  const draftDate = draft('proposal-form', 'session_date');
  const sessionDate = preset?.session_date ||
    (session ? store.state.agenda.date : (draftDate !== undefined ? draftDate : defaultDate));
  const isCustom = sessionDate && !upcoming.some(s => s.date === sessionDate);
  const initTopic = preset?.question || draft('proposal-form', 'question');
  const initCriteria = preset?.criteria || draft('proposal-form', 'criteria');

  modal('Preparar una propuesta', [
    `<p>Un punto de partida con objetivos, actividades y tiempos. Tú tendrás la `,
    `última palabra.</p><form data-form="proposal" id="proposal-form"><div `,
    `class="form-row proposal-schedule"><div class="field"><label class="label" `,
    `for="proposal-group">Grupo</label><select id="proposal-group" name="group" required>`,
    [
      `${
        store.state.config.groups.map(g => option(g.id, `${g.name} · ${subjectName(g.subject_id)}`, group)).join('')
      }`
    ].join(''),
    `</select></div><div class="field"><label class="label" for="proposal-session-select">Fecha `,
    `de la clase · opcional</label><select class="select input" id="proposal-session-select" name="session_select">`,
    `${sessionOptions(group, sessionDate)}`,
    `</select><input class="input" id="proposal-date" `,
    `type="date" name="session_date" value="${e(sessionDate)}" `,
    `style="${isCustom ? 'margin-top:0.4rem;' : 'display:none; margin-top:0.4rem;'}">`,
    `<div id="proposal-date-warning" class="field-hint" `,
    `style="color:#d97706; margin-top:0.4rem; display:none;"></div></div><div class="field">`,
    `<label class="label" for="proposal-duration">Duración</label><input class="input" id="proposal-duration" `,
    `type="number" name="duration" min="5" max="240" required value="${e(duration)}"></div></div>`,
    `<div class="field"><label class="label" for="proposal-topic">Tema `,
    `de la sesión</label><input class="input" id="proposal-topic" name="question" `,
    `maxlength="4000" required placeholder="¿Qué quieres trabajar?" value="`,
    `${e(initTopic)}`,
    `"></div><div class="field"><label class="label" for="proposal-unit">Unidad de la `,
    [
      `programación · opcional</label><select id="proposal-unit" name="unit">${unitOptions(group)}`
    ].join(''),
    `</select></div><div class="field"><label class="label" for="proposal-criteria">`,
    `Tus indicaciones · opcional</label><textarea id="proposal-criteria" `,
    `name="criteria" maxlength="2000" placeholder="Qué priorizar, qué materiales `,
    `tienes, qué conviene evitar…">${e(initCriteria)}`,
    `</textarea></div><p class="field-note">La propuesta combinará la programación `,
    `didáctica de la materia con tus fuentes autorizadas.</p><div `,
    `class="dialog-actions"><button class="button ghost" type="button" `,
    [
      `data-action="close-dialog">Cancelar</button><button class="button primary">${icon('spark')}`
    ].join(''),
    `Preparar propuesta</button></div></form>`
  ].join(''));
}


export function expandProposalModal(run) {
  if (!run) return;
  const ctx = run.request?.pedagogy;
  const groups = store.state.config.groups || [];
  const currentGroupId = ctx?.group?.id || groups[0]?.id || '';
  const currentTopic = run.display_title || run.title || run.request?.display_title || run.request?.question || '';
  const currentDuration = ctx?.duration_minutes || 60;
  const priorCriteria = ctx?.teacher_criteria || '';

  modal('Ampliar propuesta pedagógica', [
    `\n    <p class="muted-small">Añade nuevas técnicas, contenidos o ejercicios `,
    `prácticos manteniendo la base de tu biblioteca sin necesidad de rechazar esta `,
    `propuesta.</p>\n    <form data-form="proposal" id="proposal-form">\n      <input `,
    `type="hidden" name="session_date" value="${e(ctx?.session?.date||'')}`,
    `">\n      <div class="form-row">\n        <div class="field">\n          <label `,
    `class="label" for="proposal-group">Grupo</label>\n          <select `,
    `id="proposal-group" name="group" required>\n            `,
    [
      `${
        groups.map(g => option(g.id, `${g.name} · ${subjectName(g.subject_id)}`, currentGroupId)).join('')
      }`
    ].join(''),
    `\n          </select>\n        </div>\n        <div class="field">\n          `,
    `<label class="label" for="proposal-duration">Duración en minutos</label>\n       `,
    `   <input class="input" id="proposal-duration" type="number" name="duration" `,
    `min="5" max="240" required value="${e(currentDuration)}`,
    `">\n        </div>\n      </div>\n      <div class="field">\n        <label `,
    `class="label" for="proposal-topic">Tema principal</label>\n        <input `,
    `class="input" id="proposal-topic" name="question" maxlength="4000" required value="`,
    [
      `${e(currentTopic)}">\n      </div>\n      <div class="field">\n        <label class="label" `
    ].join(''),
    `for="proposal-criteria">Contenidos, técnicas y ejercicios a añadir</label>\n     `,
    `   <textarea id="proposal-criteria" name="criteria" maxlength="2000" rows="3" `,
    `required placeholder="Ej. Añadir técnicas de composición de compositores `,
    `ingleses: paráfrasis, melodía migratoria, faburden y ejercicios prácticos `,
    `individuales y en grupo...">${priorCriteria ? e(priorCriteria + '\nAmpliación: ') : ''}`,
    `</textarea>\n        <p class="field-note">El asistente consultará tu biblioteca `,
    `y elaborará una propuesta enriquecida con los nuevos contenidos y ejercicios `,
    `prácticos solicitados.</p>\n      </div>\n      <div class="dialog-actions">\n   `,
    `     <button class="button ghost" type="button" data-action="close-dialog">`,
    `Cancelar</button>\n        <button class="button primary" type="submit">${icon('spark')}`,
    `Generar ampliación</button>\n      </div>\n    </form>\n  `
  ].join(''));
}

export function unitOptions(group) {
  const binding = store.state.config.group_curricula.find(b => b.group_id === group);
  return '<option value="">Sin unidad seleccionada</option>' + store.state.config.curriculum_units.filter(u =>
    u.curriculum_id === binding?.curriculum_id).map(u => option(u.id, u.title, draft('proposal-form',
    'unit'))).join('');
}

function tarjetaPropuesta(r) {

  const reviewClass = r.review_action === 'approved' ? 'approved' : r.review_action === 'rejected' ?
    'rejected' : 'pending';
  const reviewLabel = r.review_action === 'approved' ? 'Aprobada' : r.review_action === 'rejected' ?
    'Rechazada' : 'Borrador';
  const subj = r.subject || 'none';
  const nombreGrupo = r.request?.pedagogy?.group?.name || '';
  const duration = r.request?.pedagogy?.duration_minutes ? `${r.request.pedagogy.duration_minutes} min` : '';
  const metaParts = [dateLabel(r.created_at), nombreGrupo, duration].filter(Boolean);
  return [
    `<article class="proposal-card subject-colored" style="${e(subjectStyle(subj))}" data-subject="${e(subj)}`,
    `">\n          <div class="proposal-card-header">\n            <div `,
    [
      `class="proposal-card-tags">\n              <span class="subject-badge subject-tag" ` +
      `style="${e(subjectStyle(subj))}">`
    ].join(''),
    `${e(subjectName(r.subject) || 'Sin materia')}</span>\n              <span class="badge `,
    `${reviewClass}">${reviewLabel}`,
    `</span>\n            </div>\n            <button class="icon-button danger `,
    `proposal-delete-btn" data-delete-run="${e(r.id)}`,
    `" aria-label="Eliminar propuesta" title="Eliminar propuesta">${icon('trash')}`,
    [
      `</button>\n          </div>\n          <button class="proposal-card-body" data-run="${e(r.id)}`
    ].join(''),
    `">\n            <h3 class="proposal-card-title">`,
    `${e(r.display_title || r.title || r.request?.display_title || r.request?.question || 'Propuesta sin título')}`,
    [
      `</h3>\n            <div class="proposal-card-meta">\n              <span>${e(metaParts.join(' · '))}`
    ].join(''),
    [
      `</span>\n            </div>\n            <span class="proposal-card-cta">Abrir propuesta `
    ].join(''),
    `${icon('arrow')}</span>\n          </button>\n        </article>`
  ].join('');

}

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionOpenDeleteRun({target}) {
  const runId = target.dataset.deleteRun;
  if (!await confirmar({titulo: 'Eliminar propuesta',
    mensaje: '¿Deseas eliminar esta propuesta del historial?', accion: 'Eliminar', peligro: true})) return;
  target.disabled = true;
  await api('/runs/' + encodeURIComponent(runId) + '/delete', {});
  if (store.currentRun && store.currentRun.id === runId) store.currentRun = null;
  if (dialog.open) dialog.close();
  await refresh();
  toast('Propuesta eliminada.');
}

async function accionOpenReviewApprove({target}) {
  target.disabled = true;
  const result = await api('/runs/' + encodeURIComponent(target.dataset.reviewApprove) +
    '/review', {
      action: 'approved'
    });
  store.currentRun = {
    ...store.currentRun,
    ...result
  };
  render();
  toast('Propuesta aprobada. Puedes exportarla o guardar una copia.');
}

async function accionOpenReviewReject({target}) {
  const runId = target.dataset.reviewReject;
  modal('Rechazar propuesta', [
    [
      `<p>Puedes añadir una nota para recordar el motivo.</p><form data-form="reject" data-id="${e(runId)}`
    ].join(''),
    `"><div class="field"><label class="label" for="reject-notes">Notas `,
    `(opcional)</label><textarea id="reject-notes" name="notes" maxlength="2000" `,
    `placeholder="Motivo del rechazo o qué mejorar…"></textarea></div><div `,
    `class="form-error" role="alert"></div><div class="dialog-actions"><button `,
    `class="button ghost" type="button" data-action="close-dialog">Cancelar</button>`,
    [
      `<button class="button danger" type="submit">${icon('close')}Rechazar propuesta</button></div></form>`
    ].join('')
  ].join(''));
}

async function accionOpenExpandProposal() {
  expandProposalModal(store.currentRun);
}

async function accionOpenPrepareSession({target}) {
  const session = store.state.agenda.sessions.find(item => item.id === target.dataset
    .prepareSession);
  if (session) proposalModal(session);
}

async function accionNewProposal() {
  proposalModal();
}

const EJECUTORES_OPCIONES = [
  { valor: 'texto_fuentes', etiqueta: 'Texto basado en fuentes' },
  { valor: 'componente_calculado', etiqueta: 'Componente visual interactivo' },
  { valor: 'partitura_obra', etiqueta: 'Partitura de repertorio' },
  { valor: 'analisis_sobre_partitura', etiqueta: 'Análisis sobre partitura' },
  { valor: 'linea_temporal', etiqueta: 'Línea temporal' },
  { valor: 'actividad', etiqueta: 'Actividad didáctica' },
];

function modalImportarMusicxmlCatalogo({ work, composer, onDone }) {
  const defWork = work || 'Epitafio de Seikilos';
  const defComp = composer || 'Anónimo / Grecia antigua';

  modal('Importar transcripción en MusicXML', [
    `<form class="import-musicxml-catalog-form">`,
    `  <div class="form-group">`,
    `    <label><strong>Título de la obra / fragmento:</strong></label>`,
    `    <input type="text" name="titulo" class="input" value="${e(defWork)}" required>`,
    `  </div>`,
    `  <div class="form-group">`,
    `    <label><strong>Compositor / Época:</strong></label>`,
    `    <input type="text" name="compositor" class="input" value="${e(defComp)}" required>`,
    `  </div>`,
    `  <div class="form-group">`,
    `    <label><strong>Fuente bibliográfica o procedencia (requerido):</strong></label>`,
    `    <input type="text" name="fuente" class="input" ` +
    `placeholder="ej. Transcripción del profesor según NAWM 1, Burkholder" required>`,
    `  </div>`,
    `  <div class="form-group">`,
    `    <label><input type="checkbox" name="verificado" checked> ` +
    `<strong>Marcar como verificado por el profesor</strong></label>`,
    `  </div>`,
    `  <div class="form-group">`,
    `    <label><strong>Subir archivo MusicXML (.musicxml o .xml):</strong></label>`,
    `    <input type="file" name="file" accept=".musicxml,.xml" class="input-file">`,
    `  </div>`,
    `  <div class="form-group">`,
    `    <label><strong>O pegar directamente código MusicXML:</strong></label>`,
    `    <textarea name="musicxml" class="textarea" rows="8" ` +
    `placeholder="<?xml version=&quot;1.0&quot; encoding=&quot;UTF-8&quot;?>&#10;<score-partwise..."></textarea>`,
    `  </div>`,
    `  <div class="form-actions" style="margin-top: 1rem; display: flex; gap: 0.5rem; justify-content: flex-end;">`,
    `    <button type="button" class="button ghost" data-action="close-dialog">Cancelar</button>`,
    `    <button type="submit" class="button primary">${icon('upload')}Guardar en el catálogo</button>`,
    `  </div>`,
    `</form>`,
  ].join(''));

  const form = dialog.querySelector('.import-musicxml-catalog-form');
  if (!form) return;
  const fileInput = form.querySelector('input[type="file"]');
  const textArea = form.querySelector('textarea[name="musicxml"]');

  fileInput.addEventListener('change', () => {
    const file = fileInput.files?.[0];
    if (file) {
      const reader = new FileReader();
      reader.onload = ev => {
        textArea.value = ev.target.result;
      };
      reader.readAsText(file);
    }
  });

  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const submitBtn = form.querySelector('button[type="submit"]');
    submitBtn.disabled = true;
    submitBtn.textContent = 'Guardando e importando…';
    try {
      const formData = new FormData(form);
      const xmlContent = (formData.get('musicxml') || '').trim();
      const fuenteVal = (formData.get('fuente') || '').trim();
      const titVal = (formData.get('titulo') || '').trim();
      const compVal = (formData.get('compositor') || '').trim();
      const verificadoVal = form.querySelector('input[name="verificado"]')?.checked !== false;

      if (!xmlContent) throw new Error('Debes seleccionar un archivo o pegar el código MusicXML.');
      if (!fuenteVal) throw new Error('Debes indicar la fuente de la transcripción.');

      await api('/catalog/import-musicxml', {
        musicxml: xmlContent,
        fuente: fuenteVal,
        titulo: titVal,
        compositor: compVal,
        verificado: verificadoVal,
        verificado_por: 'profesor',
      });

      dialog.close();
      toast('Transcripción guardada en el catálogo.');
      if (onDone) await onDone();
    } catch (err) {
      toast(`Error al importar: ${err.message}`, 'error');
    } finally {
      submitBtn.disabled = false;
      submitBtn.innerHTML = `${icon('upload')}Guardar en el catálogo`;
    }
  });
}

function renderRequirementRow(r, fulfillment) {
  const f = (fulfillment || []).find(x => x.requirement_id === r.id) || {};
  const estado = f.estado || 'pendiente';
  let badgeHTML = '';
  let importBtnHTML = '';

  if (estado === 'cumplido') {
    const artLabel = f.artefacto_id ? ` (${f.artefacto_id})` : '';
    badgeHTML = `<span class="badge approved" title="Cumplido">${icon('check')} Listo${e(artLabel)}</span>`;
  } else if (estado === 'pendiente_busqueda') {
    const msg = f.falta || 'Se buscará en tus fuentes al generar';
    badgeHTML = `<span class="badge pending" title="${e(msg)}">${icon('search')} Buscar en fuentes</span>`;
  } else if (estado === 'sin_fuentes') {
    const faltaTxt = f.falta || 'Sin fuentes en biblioteca';
    badgeHTML = `<span class="badge rejected" title="${e(faltaTxt)}">${icon('alert')} Sin fuentes</span>`;
  } else if (estado === 'descartado') {
    const motivo = f.falta || 'Parámetros no válidos o fuera de ámbito';
    badgeHTML = `<span class="badge rejected" title="${e(motivo)}">${icon('close')} Descartado: ${e(motivo)}</span>`;
  } else {
    const faltaMsg = f.falta || 'Acción requerida';
    badgeHTML = `<span class="badge pending" title="${e(faltaMsg)}">${icon('clock')} ${e(faltaMsg)}</span>`;
    const needsScore = r.ejecutor === 'partitura_obra' || r.ejecutor === 'analisis_sobre_partitura' ||
      (f.falta && f.falta.toLowerCase().includes('partitura'));
    if (needsScore) {
      let workHint = '';
      if (f.falta && f.falta.includes(':')) {
        workHint = f.falta.split(':')[1].trim();
      }
      importBtnHTML = `<button type="button" class="button small ghost req-import-score-btn" ` +
        `data-work="${e(workHint)}">${icon('upload')} Importar MusicXML</button>`;
    }
  }

  const citaHTML = r.cita_profesor ? [
    `  <div class="req-quote-box" style="font-size: 0.78rem; color: var(--muted); ` +
      `font-style: italic; margin-bottom: 0.2rem;">`,
    `    Fragmento literal del profesor: «${e(r.cita_profesor)}»`,
    `  </div>`,
  ].join('') : '';

  const sugsHTML = (r.sugerencias && r.sugerencias.length) ? [
    `  <div class="req-sugerencias-box" style="font-size: 0.78rem; color: #0284c7; background: #f0f9ff; `,
    `padding: 0.35rem 0.5rem; border-radius: 4px; margin-top: 0.25rem;">`,
    `    <strong>💡 Sugerencias del sistema (no pedidas por ti):</strong> ${e(r.sugerencias.join(', '))}`,
    `  </div>`,
  ].join('') : '';

  return [
    `<div class="requirement-row" data-id="${e(r.id)}" data-cita="${e(r.cita_profesor || '')}" ` +
      `style="display: flex; flex-direction: column; `,
    `gap: 0.5rem; padding: 0.75rem; border: 1px solid var(--border); border-radius: 6px; margin-bottom: 0.75rem; `,
    `background: var(--surface);">`,
    `  <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.5rem;">`,
    `    <span style="font-weight: 600; font-size: 0.85rem; color: var(--muted);">${e(r.id)}</span>`,
    `    <div style="display: flex; align-items: center; gap: 0.5rem;">`,
    `      ${badgeHTML}`,
    `      ${importBtnHTML}`,
    `      <button type="button" class="icon-button danger req-remove-btn" title="Eliminar requisito">`,
    `        ${icon('trash')}`,
    `      </button>`,
    `    </div>`,
    `  </div>`,
    citaHTML,
    `  <textarea class="input req-description" rows="2" style="width: 100%; resize: vertical;" `,
    `    placeholder="Descripción del requisito...">${e(r.description || '')}</textarea>`,
    sugsHTML,
    `  <div style="display: flex; align-items: center; gap: 0.5rem;">`,
    `    <label style="font-size: 0.85rem; color: var(--muted); font-weight: 500;">Ejecutor:</label>`,
    `    <select class="select req-ejecutor" style="flex: 1; font-size: 0.85rem;">`,
    EJECUTORES_OPCIONES.map(opt => option(opt.valor, opt.etiqueta, r.ejecutor || 'texto_fuentes')).join(''),
    `    </select>`,
    `  </div>`,
    `</div>`,
  ].join('');
}

export function modalHeEntendidoEsto(propPayload, previewData, options = {}) {
  const reqs = [...(previewData?.requirements || [])];
  let fulfillment = previewData?.fulfillment || [];
  const fichasAplicables = previewData?.fichas_aplicables || [];
  const errorDescomposicion = previewData?.error;
  const errorDetalle = previewData?.error_detail;
  const sugerenciasGlobales = previewData?.sugerencias || [];

  function construirCuerpo() {
    let errorBannerHTML = '';
    if (errorDescomposicion) {
      errorBannerHTML = [
        `<div class="banner-descomposicion-error" style="margin-bottom: 1rem; padding: 0.75rem 1rem; `,
        `border-left: 4px solid #dc2626; background: #fef2f2; border-radius: 4px; color: #991b1b;">`,
        `  <strong>⚠️ ${e(errorDescomposicion)}</strong>`,
        `  <p style="font-size: 0.85rem; margin-top: 0.25rem; margin-bottom: 0;">`,
        `    El sistema no ha podido descomponer tus indicaciones automáticamente. `,
        `    A continuación tienes el texto dividido por frases para que puedas revisarlo y editarlo como requisitos:`,
        `  </p>`,
        ...(errorDetalle ? [
          `  <p style="font-size: 0.82rem; margin-top: 0.35rem; margin-bottom: 0;">`,
          `<strong>Motivo:</strong> ${e(errorDetalle)}</p>`
        ] : []),
        `</div>`,
      ].join('');
    }

    let sugerenciasGlobalesHTML = '';
    if (sugerenciasGlobales.length > 0) {
      sugerenciasGlobalesHTML = [
        `<div class="sugerencias-box" style="margin-top: 1rem; margin-bottom: 1rem; padding: 0.75rem; `,
        `border: 1px dashed #0284c7; border-radius: 6px; background: #f0f9ff;">`,
        `  <strong style="font-size: 0.85rem; color: #0369a1; display: block; margin-bottom: 0.25rem;">`,
        `    💡 Sugerencias conceptuales de apoyo (opcionales):`,
        `  </strong>`,
        `  <ul style="margin: 0.25rem 0 0 1.25rem; font-size: 0.82rem; color: #0c4a6e;">`,
        sugerenciasGlobales.map(s => `<li>${e(s)}</li>`).join(''),
        `  </ul>`,
        `</div>`,
      ].join('');
    }

    let fichasHTML = '';
    if (fichasAplicables.length > 0) {
      fichasHTML = [
        `<div class="fichas-preview-box" style="margin-top: 1rem; margin-bottom: 1.25rem; padding: 0.75rem; `,
        `border: 1px solid var(--border); border-radius: 6px; background: var(--surface);">`,
        `  <strong style="font-size: 0.85rem; display: block; margin-bottom: 0.25rem;">`,
        `    Fichas temáticas aplicables:`,
        `  </strong>`,
        `  <p class="muted-small" style="margin-bottom: 0.5rem;">`,
        `    Se incorporará el glosario y materiales de las siguientes fichas correspondientes a este periodo:`,
        `  </p>`,
        `  <div style="display: flex; flex-direction: column; gap: 0.4rem;">`,
        fichasAplicables.map(f => [
          `    <label style="display: flex; align-items: center; gap: 0.5rem; font-size: 0.85rem; cursor: pointer;">`,
          `      <input type="checkbox" class="ficha-checkbox" data-ficha-id="${e(f.id)}" checked> `,
          `      <span><strong>${e(f.tema || f.id)}</strong> (${e(f.periodo || 'Periodo')} · ` +
          `${f.verificado ? 'Verificada' : 'Sin verificar'})</span>`,
          `    </label>`,
        ].join('')).join(''),
        `  </div>`,
        `</div>`,
      ].join('');
    }

    return [
      `<div class="he-entendido-container" style="max-height: 65vh; overflow-y: auto; padding-right: 0.5rem;">`,
      errorBannerHTML,
      `  <p class="muted-small" style="margin-bottom: 1rem;">`,
      `    Revisa y ajusta los requisitos antes de generar la propuesta. Cada requisito tiene un ejecutor `,
      `    asignado para garantizar su cumplimiento.`,
      `  </p>`,
      `  <div id="requirements-list">`,
      reqs.map(r => renderRequirementRow(r, fulfillment)).join(''),
      `  </div>`,
      `  <div style="margin-top: 0.5rem; margin-bottom: 0.5rem;">`,
      `    <button type="button" class="button small ghost" id="req-add-btn">`,
      `      ${icon('plus')} Añadir requisito`,
      `    </button>`,
      `  </div>`,
      sugerenciasGlobalesHTML,
      fichasHTML,
      `</div>`,
      `<div class="dialog-actions" style="margin-top: 1rem;">`,
      `  <button type="button" class="button ghost" data-action="close-dialog">Cancelar</button>`,
      `  <button type="button" class="button primary" id="req-confirm-btn">`,
      `    ${icon('spark')} Generar propuesta`,
      `  </button>`,
      `</div>`,
    ].join('');
  }

  modal('He entendido esto', construirCuerpo());

  function bindEvents() {
    const listEl = dialog.querySelector('#requirements-list');
    const addBtn = dialog.querySelector('#req-add-btn');
    const confirmBtn = dialog.querySelector('#req-confirm-btn');

    function recogerRequisitosActuales() {
      return Array.from(dialog.querySelectorAll('.requirement-row')).map((rEl, idx) => {
        const cita = (rEl.dataset.cita || '').trim();
        return {
          id: `R${idx + 1}`,
          description: rEl.querySelector('.req-description')?.value?.trim() || '',
          ejecutor: rEl.querySelector('.req-ejecutor')?.value || 'texto_fuentes',
          ...(cita ? { cita_profesor: cita } : {}),
        };
      }).filter(r => r.description.length > 0);
    }

    if (addBtn) {
      addBtn.onclick = () => {
        const nextIdx = dialog.querySelectorAll('.requirement-row').length + 1;
        const newReq = {
          id: `R${nextIdx}`,
          description: '',
          ejecutor: 'texto_fuentes',
        };
        reqs.push(newReq);
        if (fulfillment.some(x => x.estado === 'pendiente_busqueda')) {
          fulfillment.push({
            requirement_id: newReq.id,
            ejecutor: 'texto_fuentes',
            estado: 'pendiente_busqueda',
            falta: 'Se buscará en tus fuentes al generar',
          });
        }
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = renderRequirementRow(newReq, fulfillment);
        const newRow = tempDiv.firstElementChild;
        listEl.appendChild(newRow);
        bindRowEvents(newRow);
      };
    }

    function bindRowEvents(row) {
      const removeBtn = row.querySelector('.req-remove-btn');
      if (removeBtn) {
        removeBtn.onclick = () => {
          row.remove();
        };
      }
      const importBtn = row.querySelector('.req-import-score-btn');
      if (importBtn) {
        importBtn.onclick = () => {
          const workName = importBtn.dataset.work || '';
          modalImportarMusicxmlCatalogo({
            work: workName,
            onDone: async () => {
              const currentReqs = recogerRequisitosActuales();

              const refreshed = await api('/planning/preview-requirements', {
                ...propPayload,
                requirements: currentReqs,
              });
              modalHeEntendidoEsto(propPayload, refreshed, options);
            },
          });
        };
      }
    }

    dialog.querySelectorAll('.requirement-row').forEach(bindRowEvents);

    if (confirmBtn) {
      confirmBtn.onclick = async () => {
        confirmBtn.disabled = true;
        confirmBtn.textContent = 'Encolando propuesta…';
        try {
          const finalReqs = recogerRequisitosActuales();

          const fichasCheckboxes = Array.from(dialog.querySelectorAll('.ficha-checkbox'));
          const fichasExcluidas = fichasCheckboxes
            .filter(cb => !cb.checked)
            .map(cb => cb.dataset.fichaId);

          await queue('/generate', {
            ...propPayload,
            requirements: finalReqs,
            fichas_excluidas: fichasExcluidas,
          });
          dialog.close();
          toast('Preparando el borrador con tus fuentes.');
        } catch (err) {
          toast(`Error al iniciar generación: ${err.message}`, 'error');
          confirmBtn.disabled = false;
          confirmBtn.innerHTML = `${icon('spark')} Generar propuesta`;
        }
      };
    }
  }

  bindEvents();
}

async function accionOpenRegenerateProposal({target}) {
  const btn = target.closest('[data-regenerate-proposal]');
  const runId = btn?.dataset.regenerateProposal || target.dataset.regenerateProposal;
  if (!runId) return;
  const run = (store.state.runs || []).find(r => r.id === runId) || store.currentRun;
  if (!run) return;
  const ctx = run.request?.pedagogy;
  const propPayload = {
    mode: 'pedagogy',
    group: ctx?.group?.id || (store.state.config.groups?.[0]?.id || ''),
    duration: Number(ctx?.duration_minutes || 60),
    question: run.original_topic || run.request?.original_topic || run.request?.question || '',
    criteria: ctx?.teacher_criteria || '',
    session_date: ctx?.session?.date || null,
  };
  const existingReqs = run.result?.requirements || [];
  toast('Cargando requisitos de la propuesta...');
  try {
    const previewData = await api('/planning/preview-requirements', {
      ...propPayload,
      requirements: existingReqs.length ? existingReqs : undefined,
    });
    modalHeEntendidoEsto(propPayload, previewData, { runId });
  } catch (err) {
    toast(`Error al cargar requisitos: ${err.message}`, 'error');
  }
}

async function formularioProposal({data}) {
  if (!await ensureRemoteConsent('pedagogy')) return;
  const rawSel = data.session_select;
  const finalDate = rawSel === '__custom__' ? (data.session_date || '') : (rawSel || '');
  const propPayload = {
    ...data,
    session_date: finalDate || null,
    mode: 'pedagogy',
    duration: Number(data.duration)
  };
  dialog.close();
  toast('Analizando requisitos...');
  try {
    const previewData = await api('/planning/preview-requirements', propPayload);
    modalHeEntendidoEsto(propPayload, previewData);
  } catch (err) {
    await queue('/generate', propPayload);
    toast('Preparando el borrador con tus fuentes.');
  }
}

async function formularioReject({form, data}) {
  const result = await api('/runs/' + encodeURIComponent(form.dataset.id) + '/review', {
    action: 'rejected',
    notes: data.notes || ''
  });
  if (store.currentRun && store.currentRun.id === form.dataset.id) store.currentRun = {
    ...store.currentRun,
    ...result
  };
  dialog.close();
  render();
  toast('Propuesta rechazada y anotada.');
}

export const actions = {
  'delete-run': accionOpenDeleteRun,
  'review-approve': accionOpenReviewApprove,
  'review-reject': accionOpenReviewReject,
  'expand-proposal': accionOpenExpandProposal,
  'prepare-session': accionOpenPrepareSession,
  'new-proposal': accionNewProposal,
  'regenerate-proposal': accionOpenRegenerateProposal,
};

export const forms = {
  'proposal': formularioProposal,
  'reject': formularioReject,
};

export const clickBindings = [
  {priority: 11, matches: target => target.dataset.deleteRun, action: 'delete-run'},
  {priority: 16, matches: target => target.dataset.reviewApprove, action: 'review-approve'},
  {priority: 17, matches: target => target.dataset.reviewReject, action: 'review-reject'},
  {priority: 22, matches: target => target.dataset.expandProposal, action: 'expand-proposal'},
  {priority: 23, matches: target => target.dataset.prepareSession, action: 'prepare-session'},
  {priority: 24, matches: target => !!target.closest('[data-regenerate-proposal]'), action: 'regenerate-proposal'},
];

function checkDateWarning(groupId, dateStr) {
  const warningEl = document.getElementById('proposal-date-warning');
  if (!warningEl) return;
  if (!dateStr || dateStr === '__custom__') {
    warningEl.style.display = 'none';
    warningEl.textContent = '';
    return;
  }
  const group = (store.state?.config?.groups || []).find(g => g.id === groupId);
  const groupName = group?.name || 'el grupo';
  if (!grupoTieneClaseEnFecha(groupId, dateStr)) {
    warningEl.textContent = `Ese día no hay sesión de ${groupName} en el calendario; ` +
      `la propuesta se guardará sin vincular a una sesión.`;
    warningEl.style.display = 'block';
  } else {
    warningEl.style.display = 'none';
    warningEl.textContent = '';
  }
}

export const events = {
  'change': {
    '#proposal-group': event => {
      const gid = event.target.value;
      const unitEl = document.getElementById('proposal-unit');
      if (unitEl) unitEl.innerHTML = unitOptions(gid);
      if (store.drafts['proposal-form']) store.drafts['proposal-form'].unit = '';
      const select = document.getElementById('proposal-session-select');
      if (select) {
        select.innerHTML = sessionOptions(gid);
        const firstVal = select.value;
        const dateInput = document.getElementById('proposal-date');
        if (dateInput) {
          dateInput.value = firstVal === '__custom__' ? '' : firstVal;
          dateInput.style.display = firstVal === '__custom__' ? 'block' : 'none';
        }
        checkDateWarning(gid, firstVal);
      }
    },
    '#proposal-session-select': event => {
      const val = event.target.value;
      const dateInput = document.getElementById('proposal-date');
      const gid = document.getElementById('proposal-group')?.value;
      if (val === '__custom__') {
        if (dateInput) {
          dateInput.style.display = 'block';
          checkDateWarning(gid, dateInput.value);
        }
      } else {
        if (dateInput) {
          dateInput.value = val;
          dateInput.style.display = 'none';
        }
        checkDateWarning(gid, val);
      }
    },
    '#proposal-date': event => {
      const gid = document.getElementById('proposal-group')?.value;
      checkDateWarning(gid, event.target.value);
    },
  },
  'input': {
    '#proposal-date': event => {
      const gid = document.getElementById('proposal-group')?.value;
      checkDateWarning(gid, event.target.value);
    },
  },
};

