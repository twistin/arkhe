import { ensureRemoteConsent } from '../componentes/consentimiento.js';
import { queue } from '../componentes/trabajos.js';
import { modal, render, toast, dateLabel, e, header, icon, option, runStatus, subjectOptions } from '../ui.js';
import { resultHTML } from '../componentes/documentos.js';
import { draft, readyDocs, store, subjectName } from '../state.js';
// Módulo local: responsabilidad separada sin alterar el contenido.

export function assistant() {
  const subject = draft('ask-form', 'subject', store.selected || store.state.config.subjects[0]?.id || '');
  const count = readyDocs(subject).length;
  return header('ASISTENTE DOCUMENTAL', 'Piensa con tus fuentes.',
    'Consulta, contrasta y desarrolla ideas a partir de tu biblioteca.') + [
    `<div class="workspace-grid"><div><form id="ask-form" class="panel" `,
    `data-form="ask"><div class="field"><label class="label" for="ask-subject">¿En `,
    `qué materia estás trabajando?</label><select id="ask-subject" name="subject" required>`,
    `${subjectOptions(subject,true)}`,
    `</select></div><div class="field"><label class="label" for="exam-type">Qué quieres preparar</label>`,
    `<select id="exam-type" name="exam_type">${
      [['', 'Consulta documental'], ['desarrollo', 'Examen de desarrollo'],
       ['corta', 'Examen de respuesta corta'], ['test', 'Examen tipo test']]
      .map(([v,t]) => option(v,t,draft('ask-form','exam_type',''))).join('')
    }</select></div>`,
    `<div class="field"><label class="label" for="exam-count">Número de preguntas del examen</label>`,
    `<input id="exam-count" name="exam_count" type="number" `,
    `min="1" max="10" value="${e(draft('ask-form','exam_count','5'))}"></div>`,
    `<p class="muted-small">Los exámenes incluyen un solucionario para el profesor. `,
    `Revisa y separa las soluciones antes de entregarlos.</p>`,
    `<label class="label" for="question">Tu pregunta o tema del examen</label><textarea `,
    `id="question" name="question" class="question-box" maxlength="4000" required `,
    `placeholder="¿Qué te gustaría comprender o preparar?">${e(draft('ask-form','question'))}`,
    `</textarea><div class="field"><label class="label" for="ask-category">`,
    `Utilizar</label><select id="ask-category" name="category">`,
    [
      `${
        [
          ['all', 'Fuentes y materiales propios'],
          ['documental', 'Solo documentación'],
          ['profesor', 'Solo mis materiales']
        ].map(([v, t]) => option(v, t, draft('ask-form', 'category', 'all'))).join('')
      }`
    ].join(''),
    `</select></div><div class="form-error" role="alert"></div><div `,
    `class="form-footer"><p>Respuestas con referencias.<br>Siempre bajo tu `,
    `revisión.</p><button class="button primary" type="submit" `,
    `${!store.state.config.subjects.length?'disabled':''}>${icon('spark')}`,
    `Generar</button></div></form><div id="answer-result">`,
    [
      `${
        store.currentRun && !store.currentRun.request.pedagogy ? resultHTML(store.currentRun) : ''
      }`
    ].join(''),
    [
      `</div></div><aside class="panel context-panel"><div class="aside-title">TU CONTEXTO</div><h3>`
    ].join(''),
    [
      `${e(subjectName(subject))}</h3><div class="context-number">${e(count)}</div><div class="context-label">`
    ].join(''),
    `${count===1?'fuente preparada':'fuentes preparadas'}`,
    `</div><hr class="context-rule"><p class="muted-small">`,
    [
      `${
        count ? 'El asistente consultará solo las fuentes que has autorizado para esta materia.' :
          'Añade y autoriza una fuente para que el asistente pueda trabajar con ella.'
      }`
    ].join(''),
    `</p><a href="#biblioteca" class="button ghost small">Ir a la biblioteca ${icon('arrow')}`,
    `</a><hr class="context-rule"><div class="aside-title">CONSULTAS RECIENTES</div>`,
    [
      `${
        store.state.runs.filter(r => r.kind === 'answer').slice(0, 5).map(r => [
          [
            `<button class="recent-item" data-run="${e(r.id)}">${e(r.title)}<span>${e(dateLabel(r.created_at))} · `
          ].join(''),
          `${e(runStatus(r.status))}</span></button>`
        ].join('')).join('') || '<p class="muted-small">Tus consultas aparecerán aquí.</p>'
      }`
    ].join(''),
    [
      `${
        store.state.runs.filter(r => r.kind === 'answer').length > 5 ?
          '<button class="button ghost small" data-action="all-answers">Ver todas las consultas</button>' : ''
      }`
    ].join(''),
    `</aside></div>`
  ].join('');
}

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionAllAnswers() {
  modal('Tus consultas', store.state.runs.filter(r => r.kind === 'answer').map(r => [
    [
      `<button class="recent-item" data-run="${e(r.id)}">${e(r.title)}<span>${e(dateLabel(r.created_at))} · `
    ].join(''),
    `${e(runStatus(r.status))}</span></button>`
  ].join('')).join(''));
}

async function formularioAsk({data}) {
  if (!await ensureRemoteConsent('ask')) return;
  await queue('/generate', {
    ...data,
    mode: 'ask'
  });
  toast('Consulta en marcha. Puedes seguir navegando.');
}

export const actions = {
  'all-answers': accionAllAnswers,
};

export const forms = {
  'ask': formularioAsk,
};

export const events = {
  'change': {
    '#ask-subject': event => {
      store.drafts['ask-form'] ??= {};
      store.drafts['ask-form'].subject = event.target.value;
      render();
    },
  },
};
