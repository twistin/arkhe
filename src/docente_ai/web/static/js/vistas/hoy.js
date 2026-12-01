// Vista Hoy: la clase de ahora en primer plano y el resto del día en filas.
// Solo presenta datos del estado (agenda y planificador); las acciones reutilizan
// los manejadores existentes: preparar, anotar, abrir propuesta y proyectar.
import { store } from '../state.js';
import { e, icon } from '../ui.js';
import { panelEventosCentro } from '../componentes/eventos-centro.js';

const formatoHora = new Intl.DateTimeFormat('es', {hour: '2-digit', minute: '2-digit'});
const tramo = sesion => `${formatoHora.format(new Date(sesion.start))}–${formatoHora.format(new Date(sesion.end))}`;

// Momento de la sesión respecto al reloj: ahora, próxima o hecha.
export function momento(sesion, ahora = new Date()) {
  const inicio = new Date(sesion.start), fin = new Date(sesion.end);
  if (ahora >= inicio && ahora < fin) return 'ahora';
  return ahora < inicio ? 'proxima' : 'hecha';
}

// Estado de la propuesta vinculada, con la revisión del profesor si existe.
export function estadoPropuesta(sesion) {
  if (!sesion.proposal) return {clave: 'sin-preparar', texto: 'Sin preparar'};
  const run = store.state.runs.find(r => r.id === sesion.proposal.id);
  if (run?.review_action === 'approved') return {clave: 'aprobada', texto: 'Aprobada'};
  if (run?.review_action === 'rejected') return {clave: 'rechazada', texto: 'Rechazada'};
  return {clave: 'borrador', texto: 'Borrador'};
}

// La agenda trae las sesiones del día; el planificador añade propuesta, registro y unidad.
export function sesionesDeHoy() {
  const agenda = store.state.agenda || {sessions: []};
  const dia = (store.state.planner?.days || []).find(d => d.date === agenda.date);
  const enriquecidas = new Map((dia?.sessions || []).map(s => [s.id, s]));
  return agenda.sessions.map(s => ({...s, ...enriquecidas.get(s.id)}));
}

const MOMENTOS = {ahora: 'Ahora', proxima: 'Próxima', hecha: 'Hecha'};
const ANOTAR = {etiqueta: 'Anotar', dato: 'feedback-session'};

function marcaMomento(clave) {
  return `<span class="hoy-momento hoy-momento-${e(clave)}"><span class="hoy-led" aria-hidden="true"></span>` +
    `${e(MOMENTOS[clave])}</span>`;
}

function marcaEstado(estado) {
  return `<span class="hoy-estado hoy-estado-${e(estado.clave)}">${e(estado.texto)}</span>`;
}

// Botón con un único atributo de datos, que es el que lee el manejador delegado.
function botonHoy({etiqueta, dato, valor, primario = false, simbolo = ''}) {
  const clase = primario ? 'hoy-boton hoy-boton-primario' : 'hoy-boton';
  return `<button type="button" class="${e(clase)}" data-${e(dato)}="${e(valor)}">` +
    `${simbolo ? icon(simbolo) : ''}${e(etiqueta)}</button>`;
}

function botonNota(sesion) {
  return sesion.record ?
    botonHoy({etiqueta: 'Ver nota', dato: 'session-record', valor: sesion.record.id}) :
    botonHoy({...ANOTAR, valor: sesion.id});
}

function accionesDestacada(sesion) {
  const propuesta = sesion.proposal;
  if (!propuesta) {
    return botonHoy({etiqueta: 'Preparar', dato: 'prepare-session', valor: sesion.id, primario: true,
      simbolo: 'plus'}) + botonNota(sesion);
  }
  return botonHoy({etiqueta: 'Proyectar', dato: 'presentation-run', valor: propuesta.id, primario: true,
    simbolo: 'screen'}) + botonHoy({etiqueta: 'Abrir propuesta', dato: 'run', valor: propuesta.id}) +
    botonNota(sesion);
}

function destacada(sesion, clave) {
  const titulo = sesion.proposal?.title || sesion.curriculum_unit?.title || sesion.subject;
  const etiqueta = clave === 'ahora' ? 'Sesión en curso' : 'Próxima sesión';
  return [
    `<section class="hoy-destacada hoy-destacada-${e(clave)}" aria-label="${e(etiqueta)}">`,
    `<div class="hoy-linea">${marcaMomento(clave)}<span class="hoy-hora">${e(tramo(sesion))}</span>`,
    `${sesion.room ? `<span class="hoy-aula">${e(sesion.room)}</span>` : ''}</div>`,
    `<p class="hoy-grupo">${e(sesion.subject)} · ${e(sesion.group)}</p>`,
    `<h2 class="hoy-titulo">${e(titulo)}</h2>`,
    `<div class="hoy-linea">${marcaEstado(estadoPropuesta(sesion))}</div>`,
    `<div class="hoy-acciones">${accionesDestacada(sesion)}</div>`,
    `</section>`
  ].join('');
}

function accionFila(sesion, clave) {
  if (clave === 'hecha' || sesion.record) return botonNota(sesion);
  if (sesion.proposal) return botonHoy({etiqueta: 'Abrir', dato: 'run', valor: sesion.proposal.id});
  return botonHoy({etiqueta: 'Preparar', dato: 'prepare-session', valor: sesion.id});
}

function fila(sesion, clave) {
  const pendiente = clave === 'hecha' && !sesion.record;
  const estado = pendiente ? {clave: 'sin-anotar', texto: 'Sin anotar'} : estadoPropuesta(sesion);
  const tema = sesion.proposal?.title || sesion.curriculum_unit?.title || '';
  return [
    `<li class="hoy-fila">${marcaMomento(clave)}<span class="hoy-hora">${e(tramo(sesion))}</span>`,
    `<span class="hoy-fila-texto"><span class="hoy-fila-grupo">${e(sesion.subject)} · ${e(sesion.group)}</span>`,
    `${tema ? `<span class="hoy-fila-tema">${e(tema)}</span>` : ''}</span>`,
    `${marcaEstado(estado)}${accionFila(sesion, clave)}</li>`
  ].join('');
}

// Lo pendiente de la semana visible en el planificador, sin pedir nada al servidor.
function lateralHoy(sesiones, ahora) {
  const sinAnotar = sesiones.filter(s => momento(s, ahora) === 'hecha' && !s.record).length;
  const hoy = store.state.agenda?.date || '';
  const sinPreparar = (store.state.planner?.days || [])
    .filter(d => d.date >= hoy)
    .flatMap(d => d.sessions)
    .filter(s => !s.proposal && new Date(s.end) > ahora).length;
  return [
    `<aside class="hoy-lateral" aria-label="Pendiente"><h2 class="hoy-lateral-titulo">Pendiente</h2>`,
    `<dl class="hoy-cifras"><div class="hoy-cifra"><dt>Sin anotar hoy</dt><dd>${e(sinAnotar)}</dd></div>`,
    `<div class="hoy-cifra"><dt>Sin preparar esta semana</dt><dd>${e(sinPreparar)}</dd></div></dl>`,
    `<a class="hoy-enlace" href="#clases">Ver la semana ${icon('arrow')}</a>`,
    `${panelEventosCentro()}</aside>`
  ].join('');
}

function cuerpoHoy(sesiones, ahora) {
  if (!sesiones.length) {
    return `<section class="hoy-vacio"><p>Hoy no tienes clases.</p>` +
      `<a class="hoy-enlace" href="#clases">Ver la semana ${icon('arrow')}</a></section>`;
  }
  const principal = sesiones.find(s => momento(s, ahora) === 'ahora') ||
    sesiones.find(s => momento(s, ahora) === 'proxima');
  const resto = sesiones.filter(s => s !== principal);
  return [
    `${principal ? destacada(principal, momento(principal, ahora)) : ''}`,
    `${resto.length ? `<ol class="hoy-lista" aria-label="Resto del día">` : ''}`,
    `${resto.map(s => fila(s, momento(s, ahora))).join('')}${resto.length ? '</ol>' : ''}`
  ].join('');
}

export function hoy() {
  const ahora = new Date();
  const sesiones = sesionesDeHoy();
  const dia = new Date(`${store.state.agenda?.date || ahora.toISOString().slice(0, 10)}T12:00:00`);
  const fecha = new Intl.DateTimeFormat('es', {weekday: 'short', day: '2-digit', month: 'short'}).format(dia);
  return [
    `<div class="vista-hoy"><div class="hoy-principal">`,
    `<header class="hoy-cabecera"><h1>Hoy</h1><span class="hoy-fecha">${e(fecha.toLocaleUpperCase('es'))}</span>`,
    `</header>${cuerpoHoy(sesiones, ahora)}</div>${lateralHoy(sesiones, ahora)}</div>`
  ].join('');
}

// Sin acciones propias: los botones usan los manejadores de propuestas, diario y presentación.
export const actions = {};
