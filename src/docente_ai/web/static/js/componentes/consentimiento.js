import { confirmar } from './dialogo.js';
import { api } from '../api.js';
import { refresh } from './trabajos.js';
import { toast } from '../ui.js';
import { store } from '../state.js';
// Módulo local: responsabilidad separada sin alterar el contenido.

export async function ensureRemoteConsent(mode = 'ask') {
  // Consultar el destino guardado, incluso si cambió en otra pestaña.
  await refresh(false);
  const info = (mode === 'pedagogy' ? store.state.pedagogy_provider_info : null) || store.state
    .provider_info;
  if (!info?.is_remote || info.remote_confirmed) return true;
  try {
    const accepted = await confirmar({titulo: 'Autorizar envío al proveedor', accion: 'Autorizar envío', mensaje: [
      `Enviar a ${info.name} · ${info.model} (${info.data_residency}) en ${info.base_url}`,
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
  } catch (error) {
    toast(`No se pudo confirmar el envío. ${error.message}`, 'error');
    return false;
  }
}

// La reserva tiene su propio consentimiento: es otro destino y otra residencia de datos.
export async function confirmarReserva() {
  const info = store.state.provider_info || {};
  const reserva = info.reserva;
  if (!reserva || reserva.remote_confirmed) return Boolean(reserva);
  try {
    const aceptado = await confirmar({titulo: 'Autorizar proveedor de reserva', accion: 'Autorizar reserva',
      mensaje: [
        `Solo si ${info.name} sigue saturado tras sus reintentos, la consulta continuará en `,
        `${reserva.name} (${reserva.data_residency}) en ${reserva.base_url} con el modelo ${reserva.model}. `,
        `Se enviaría lo mismo que al principal: pregunta y fragmentos recuperados con su referencia `,
        `bibliográfica y, en propuestas, nivel, idioma, duración, criterios y unidad. Nunca documentos `,
        `completos, registros del diario ni feedback de sesiones. ¿Autorizas este destino de reserva?`
      ].join('')});
    if (!aceptado) return false;
    await api('/provider/confirm', {confirmed: true, consent_scope: reserva.consent_scope, target: 'reserva'});
    await refresh(false);
    return true;
  } catch (error) {
    toast(`No se pudo confirmar el envío. ${error.message}`, 'error');
    return false;
  }
}

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionConfirmProvider() {
  await ensureRemoteConsent();
  await refresh();
}

async function accionConfirmFallback() {
  await confirmarReserva();
  await refresh();
}

export const actions = {
  'confirm-provider': accionConfirmProvider,
  'confirm-fallback': accionConfirmFallback,
};
