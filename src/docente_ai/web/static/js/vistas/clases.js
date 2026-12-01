// Vista Clases › Semana: la semana del planificador por grupos, con un inspector de la sesión elegida.
// Lee `store.state.planner`; navegar de semana pide /api/planner y vuelve a pintar.
import { api } from '../api.js';
import { store } from '../state.js';
import { e, header, icon, render, subnavClases, toast } from '../ui.js';
import { buscarSesion, estadoSesion, momento, tramo } from '../componentes/sesiones.js';

const DIAS_CORTOS = ['LUN', 'MAR', 'MIÉ', 'JUE', 'VIE', 'SÁB', 'DOM'];

// Botón con un único atributo de datos, que es el que lee el manejador delegado.
function botonClase({etiqueta, dato, valor, primario = false, simbolo = ''}) {
  const clase = primario ? 'clases-boton clases-boton-primario' : 'clases-boton';
  return `<button type="button" class="${e(clase)}" data-${e(dato)}="${e(valor)}">` +
    `${simbolo ? icon(simbolo) : ''}${e(etiqueta)}</button>`;
}

function marcaEstado(estado) {
  return `<span class="clases-estado clases-estado-${e(estado.clave)}">${e(estado.texto)}</span>`;
}

const sesionesVisibles = dia => (dia.sessions || [])
  .filter(s => !store.claseGrupo || s.group_id === store.claseGrupo);

// Sin elección explícita, el inspector abre la sesión en curso o la siguiente de la semana.
function sesionInspeccionada(planner, ahora) {
  const todas = (planner?.days || []).flatMap(sesionesVisibles);
  return todas.find(s => s.id === store.claseSesion) ||
    todas.find(s => momento(s, ahora) !== 'hecha') || todas[todas.length - 1] || null;
}

function chipGrupo(id, nombre) {
  const pulsado = store.claseGrupo === id ? 'true' : 'false';
  return `<button type="button" class="clases-chip" data-action="filtrar-grupo" data-grupo="${e(id)}" ` +
    `aria-pressed="${e(pulsado)}">${e(nombre)}</button>`;
}

function filtroGrupos() {
  const grupos = store.state.config.groups || [];
  if (grupos.length < 2) return '';
  return `<div class="clases-grupos" role="group" aria-label="Grupo">${chipGrupo('', 'Todos')}` +
    `${grupos.map(g => chipGrupo(g.id, g.name)).join('')}</div>`;
}

function barraSemana(planner) {
  return [
    `<div class="clases-barra">`,
    `<button type="button" class="clases-boton clases-boton-icono" data-action="planner-prev" `,
    `data-date="${e(planner.prev_week)}" aria-label="Semana anterior">${icon('arrowleft')}</button>`,
    `<button type="button" class="clases-boton" data-action="planner-today">Esta semana</button>`,
    `<button type="button" class="clases-boton clases-boton-icono" data-action="planner-next" `,
    `data-date="${e(planner.next_week)}" aria-label="Semana siguiente">${icon('arrow')}</button>`,
    `<h2 class="clases-semana">${e(planner.week_label)}</h2>`,
    `<label class="clases-fecha"><span>Ir a</span><input type="date" class="planner-date-input" `,
    `value="${e(planner.selected_date)}"></label>`,
    `<button type="button" class="clases-boton" data-action="download-calendar">`,
    `${icon('download')}Horario .ics</button>`,
    `</div>`
  ].join('');
}

function tarjeta(sesion, elegida, ahora) {
  const tema = sesion.proposal?.title || sesion.curriculum_unit?.title || 'Sin tema previsto';
  const clase = sesion.id === elegida?.id ? 'clases-tarjeta clases-tarjeta-elegida' : 'clases-tarjeta';
  return [
    `<li><button type="button" class="${e(clase)}" data-action="elegir-sesion" data-sesion="${e(sesion.id)}" `,
    `aria-pressed="${sesion.id === elegida?.id ? 'true' : 'false'}">`,
    `<span class="clases-hora">${e(tramo(sesion))}</span>`,
    `<span class="clases-grupo">${e(sesion.group)}</span>`,
    `<span class="clases-tema">${e(tema)}</span>`,
    `${marcaEstado(estadoSesion(sesion, ahora))}</button></li>`
  ].join('');
}

function eventoDia(ev) {
  return `<li class="clases-evento clases-evento-${e(ev.prioridad || 'normal')}">` +
    `${ev.hora ? `<span class="clases-hora">${e(ev.hora)}</span>` : ''}${e(ev.titulo)}</li>`;
}

function columnaDia(dia, elegida, ahora) {
  const sesiones = sesionesVisibles(dia);
  const nombre = DIAS_CORTOS[dia.weekday - 1] || dia.weekday_name;
  const eventos = (dia.events || []).map(eventoDia).join('');
  return [
    `<section class="clases-dia${dia.is_today ? ' clases-dia-hoy' : ''}" `,
    `aria-label="${e(dia.weekday_name)} ${e(dia.day_label)}">`,
    `<h3 class="clases-dia-cabecera">${e(nombre)} ${e(dia.day_label)}${dia.is_today ? ' · HOY' : ''}</h3>`,
    `${eventos ? `<ul class="clases-eventos">${eventos}</ul>` : ''}`,
    sesiones.length ?
      `<ul class="clases-sesiones">${sesiones.map(s => tarjeta(s, elegida, ahora)).join('')}</ul>` :
      `<p class="clases-sin">Sin clases</p>`,
    `</section>`
  ].join('');
}

function accionesInspector(sesion) {
  const propuesta = sesion.proposal;
  const nota = sesion.record ?
    botonClase({etiqueta: 'Ver nota', dato: 'session-record', valor: sesion.record.id}) :
    botonClase({etiqueta: 'Anotar', dato: 'feedback-session', valor: sesion.id});
  if (!propuesta) {
    return botonClase({etiqueta: 'Preparar', dato: 'prepare-session', valor: sesion.id, primario: true,
      simbolo: 'plus'}) + nota;
  }
  return [
    botonClase({etiqueta: 'Proyectar', dato: 'presentation-run', valor: propuesta.id, primario: true,
      simbolo: 'screen'}),
    botonClase({etiqueta: 'Abrir propuesta', dato: 'run', valor: propuesta.id}),
    botonClase({etiqueta: 'Material alumnado', dato: 'student-run', valor: propuesta.id}),
    nota
  ].join('');
}

function inspector(sesion, ahora) {
  if (!sesion) {
    return `<aside class="clases-inspector" aria-label="Sesión"><p class="clases-sin">` +
      `Elige una sesión para ver su propuesta y sus notas.</p></aside>`;
  }
  const dia = new Intl.DateTimeFormat('es', {weekday: 'short', day: '2-digit', month: 'short'})
    .format(new Date(sesion.start)).toLocaleUpperCase('es');
  const registro = sesion.record;
  const nota = registro && (registro.next_session_note || registro.what_worked || registro.topic);
  const titulo = sesion.proposal?.title || sesion.curriculum_unit?.title || 'Sin tema previsto';
  // La unidad se muestra aparte solo si el título ya es el de la propuesta.
  const unidad = sesion.proposal ? sesion.curriculum_unit?.title : '';
  return [
    `<aside class="clases-inspector" aria-label="Sesión elegida">`,
    `<p class="clases-hora">${e(dia)} · ${e(tramo(sesion))}${sesion.room ? ` · ${e(sesion.room)}` : ''}</p>`,
    `<p class="clases-grupo">${e(sesion.subject)} · ${e(sesion.group)}</p>`,
    `<h2 class="clases-inspector-titulo">${e(titulo)}</h2>`,
    `${unidad ? `<p class="clases-unidad">${e(unidad)}</p>` : ''}`,
    `<div>${marcaEstado(estadoSesion(sesion, ahora))}</div>`,
    `<div class="clases-acciones">${accionesInspector(sesion)}</div>`,
    `${nota ? `<div class="clases-nota"><h3>Nota de la sesión</h3><p>${e(nota)}</p></div>` : ''}`,
    `</aside>`
  ].join('');
}

function cabeceraClases() {
  return header('Clases', `<button type="button" class="clases-boton" data-action="new-feedback">` +
    `${icon('record')}Registrar otra sesión</button>`) + subnavClases();
}

export function clases() {
  const planner = store.state.planner;
  if (!planner?.days?.length) {
    return `<div class="vista-clases">${cabeceraClases()}<section class="clases-vacio">` +
      `<p>No hay horario para esta semana.</p><a class="clases-enlace" href="#ajustes">` +
      `Configurar grupos y horarios ${icon('arrow')}</a></section></div>`;
  }
  const ahora = new Date();
  const elegida = sesionInspeccionada(planner, ahora);
  return [
    `<div class="vista-clases">${cabeceraClases()}${filtroGrupos()}${barraSemana(planner)}`,
    `<div class="clases-cuerpo"><div class="clases-semana-rejilla">`,
    `${planner.days.map(dia => columnaDia(dia, elegida, ahora)).join('')}</div>`,
    `${inspector(elegida, ahora)}</div></div>`
  ].join('');
}

// Acciones de la vista: filtrar, elegir sesión y cambiar de semana.
function accionFiltrarGrupo({target}) {
  store.claseGrupo = target.closest('[data-grupo]')?.dataset.grupo || '';
  store.claseSesion = '';
  render();
}

function accionElegirSesion({target}) {
  const id = target.closest('[data-sesion]')?.dataset.sesion;
  if (!buscarSesion(id)) return;
  store.claseSesion = id;
  render();
  document.querySelector('.clases-inspector')?.scrollIntoView?.({block: 'nearest'});
}

async function cargarSemana(fecha, aviso) {
  toast(aviso);
  store.state.planner = await api('/planner' + (fecha ? '?date=' + encodeURIComponent(fecha) : ''));
  store.claseSesion = '';
  render();
}

const accionPlannerPrev = ({target}) => cargarSemana(target.closest('[data-date]')?.dataset.date,
  'Cargando semana anterior…');
const accionPlannerNext = ({target}) => cargarSemana(target.closest('[data-date]')?.dataset.date,
  'Cargando semana siguiente…');
const accionPlannerToday = () => cargarSemana('', 'Cargando semana actual…');
const accionPlannerJumpDate = ({target}) => target.value && cargarSemana(target.value, 'Cargando semana…');

export const actions = {
  'filtrar-grupo': accionFiltrarGrupo,
  'elegir-sesion': accionElegirSesion,
  'planner-prev': accionPlannerPrev,
  'planner-next': accionPlannerNext,
  'planner-today': accionPlannerToday,
};

export const events = {
  change: {
    '.planner-date-input': event => accionPlannerJumpDate({target: event.target}),
  }
};
