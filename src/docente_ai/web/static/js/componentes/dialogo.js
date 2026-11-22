import { dialog, modal, e } from '../ui.js';
// Solo el botón afirmativo resuelve a true; todo cierre o error rechaza.
let pendiente = false;
export function confirmar({titulo, mensaje, accion = 'Confirmar', peligro = false}) {
  if (pendiente) return Promise.resolve(false);
  pendiente = true;
  return new Promise(resolve => {
    const anterior = document.activeElement;
    const contenido = document.getElementById('dialog-content');
    const guardado = document.createDocumentFragment();
    const abierto = dialog.open;
    const claseAnterior = dialog.className;
    let terminado = false;
    const finalizar = valor => {
      if (terminado) return;
      terminado = true;
      pendiente = false;
      let aceptado = valor === true;
      try {
        dialog.removeEventListener('cancel', cancelar);
        dialog.removeEventListener('close', cancelar);
        dialog.removeEventListener('click', pulsar);
        if (dialog.open && !abierto) dialog.close();
        contenido.replaceChildren(guardado);
        dialog.className = claseAnterior;
        anterior?.focus();
      } catch {
        aceptado = false;
      } finally {
        resolve(aceptado);
      }
    };
    const cancelar = evento => {
      evento?.preventDefault();
      finalizar(false);
    };
    const pulsar = evento => {
      if (evento.target.closest('[data-confirmar]')) finalizar(true);
      else if (evento.target === dialog || evento.target.closest('[data-action="close-dialog"]')) {
        evento.stopPropagation();
        finalizar(false);
      }
    };
    try {
      guardado.append(...contenido.childNodes);
      modal(titulo, [
        `<p>${e(mensaje)}</p><div class="dialog-actions">`,
        '<button class="button ghost" data-action="close-dialog">Cancelar</button>',
        `<button class="button ${peligro ? 'danger' : 'primary'}" data-confirmar>${e(accion)}</button></div>`
      ].join(''));
      dialog.addEventListener('cancel', cancelar);
      dialog.addEventListener('close', cancelar);
      dialog.addEventListener('click', pulsar);
      dialog.querySelector('[data-action="close-dialog"]').focus();
    } catch {
      finalizar(false);
    }
  }).catch(() => {
    pendiente = false;
    return false;
  });
}

async function accionCloseDialog() {
  // confirmar gestiona su cancelación sin cerrar un diálogo previo.
  if (!pendiente) dialog.close();
}
export const actions = {
  'close-dialog': accionCloseDialog,
};
