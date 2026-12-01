// Sesiones del horario: momento, estado de su propuesta y búsqueda por identificador.
// Lo comparten Hoy y Clases; no conoce las vistas.
import { store } from '../state.js';

const formatoHora = new Intl.DateTimeFormat('es', {hour: '2-digit', minute: '2-digit'});

export const tramo = sesion =>
  `${formatoHora.format(new Date(sesion.start))}–${formatoHora.format(new Date(sesion.end))}`;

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

// Estado que ve el profesor: una sesión pasada sin registro queda «sin anotar».
export function estadoSesion(sesion, ahora = new Date()) {
  if (momento(sesion, ahora) === 'hecha' && !sesion.record) return {clave: 'sin-anotar', texto: 'Sin anotar'};
  if (sesion.record) return {clave: 'anotada', texto: 'Anotada'};
  return estadoPropuesta(sesion);
}

// Las sesiones de hoy vienen en la agenda y las de la semana visible en el planificador.
export function buscarSesion(id) {
  const delPlanificador = (store.state.planner?.days || []).flatMap(d => d.sessions || []);
  return delPlanificador.find(s => s.id === id) || (store.state.agenda?.sessions || []).find(s => s.id === id);
}

export const actions = {};
