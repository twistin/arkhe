// Módulo local: responsabilidad separada sin alterar el contenido.

export const store = {
  state: null,
  modelStatus: null,
  selected: localStorage.getItem('enjambre-subject') || '',
  selectedPeriod: '',
  tab: 'all',
  query: '',
  currentRun: null,
  drafts: {},
  chosenFiles: [],
  knownJobs: new Map(),
  polling: false,
  toastTimer: null,
  monitorTimer: null,
  connectionLost: false,
  isClosed: false,
  selectedRunStats: null,
  selectedDocIds: [],
  // Clases: grupo filtrado ('' = todos) y sesión abierta en el inspector.
  claseGrupo: '',
  claseSesion: ''
};
// Rutas: Hoy, Clases (con Propuestas e Historial como subvistas), Biblioteca (con Preguntar) y Ajustes.
export const VISTAS = ['hoy', 'clases', 'propuestas', 'historial', 'biblioteca', 'asistente', 'ajustes'];
// Rutas antiguas que siguen funcionando para no romper enlaces guardados.
export const REDIRECCIONES = {diario: 'clases'};
// Subvistas que se muestran bajo otra entrada del carril.
export const SECCION = {propuestas: 'clases', historial: 'clases', asistente: 'biblioteca'};
export const view = () => {
  const ruta = location.hash.slice(1);
  const destino = REDIRECCIONES[ruta] || ruta;
  return VISTAS.includes(destino) ? destino : 'hoy';
};
export const seccion = (vista = view()) => SECCION[vista] || vista;
export const subjectName = id => store.state.config.subjects.find(s => s.id === id)?.name || 'Sin materia';
export const readyDocs = subject => store.state.documents.filter(d => d.enabled && d.indexed && (!subject || d
  .shared || d.subjects.includes(subject)));
export const draft = (form, key, fallback = '') => store.drafts[form]?.[key] ?? fallback;
