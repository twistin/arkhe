import { request, token } from '../api.js';
import { toast } from '../ui.js';
// Descarga del horario como calendario; la agenda del día se muestra en la vista Hoy.

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionDownloadCalendar() {
  const res = await request('/api/calendar.ics', {
    headers: {
      'X-Docente-Token': token
    }
  });
  if (!res.ok) throw new Error('No se pudo descargar el calendario.');
  const blobUrl = URL.createObjectURL(await res.blob());
  const dlLink = document.createElement('a');
  dlLink.href = blobUrl;
  dlLink.setAttribute('download', 'horario-docente.ics');
  document.body.appendChild(dlLink);
  dlLink.click();
  document.body.removeChild(dlLink);
  setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
  toast('Descargando calendario con avisos (.ics)...');
}

export const actions = {
  'download-calendar': accionDownloadCalendar,
};
