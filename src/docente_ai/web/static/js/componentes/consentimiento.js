import { confirmar } from './dialogo.js';
import { api } from '../api.js';
import { refresh } from './trabajos.js';
import { store } from '../state.js';
// Módulo local: responsabilidad separada sin alterar el contenido.

export async function ensureRemoteConsent(mode = 'ask') {
  const info = (mode === 'pedagogy' ? store.state.pedagogy_provider_info : null) || store.state
    .provider_info;
  if (!info?.is_remote || info.remote_confirmed) return true;
  try {
    const accepted = await confirmar({titulo: 'Autorizar envío al proveedor', accion: 'Autorizar envío', mensaje: [
      `Enviar a ${info.name} (${info.data_residency}) en ${info.base_url}`,
      `: pregunta y fragmentos recuperados, con título, autor, año y tipo de fuente. `,
      `Para propuestas también se envían nivel, idioma, duración, criterios que `,
      `escribas y la unidad seleccionada. Nunca se envían documentos completos, `,
      `registros del diario ni feedback de sesiones. También se usa este proveedor para `,
      `reformular la búsqueda y ordenar pasajes. ¿Confirmas este envío?`
    ].join('')});
    if (!accepted) return false;
    await api('/provider/confirm', {
      confirmed: true,
      consent_scope: info.consent_scope,
      mode
    });
    await refresh(false);
    return true;
  } catch {
    return false;
  }
}

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionConfirmProvider() {
  await ensureRemoteConsent();
  await refresh();
}

export const actions = {
  'confirm-provider': accionConfirmProvider,
};
