import { e } from '../ui.js';
import { store } from '../state.js';

// Campos y lectura del archivo de partitura compartidos por los dos diálogos de importación.
const MB = 1024 * 1024;
const LIMITE_DEFECTO = 10 * MB;

export function limitePartitura() {
  return store.state?.limites?.partitura_bytes || LIMITE_DEFECTO;
}

export function tamanoLegible(bytes) {
  if (bytes >= MB) return `${(bytes / MB).toFixed(1).replace('.', ',')} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function avisoLimite() {
  return `La partitura supera el límite de ${tamanoLegible(limitePartitura())}. ` +
    'Exporta solo los compases y las voces que vayas a usar.';
}

export function camposArchivoMusicxml() {
  return [
    `<div class="form-group">`,
    `  <label><strong>Subir archivo MusicXML (.musicxml, .xml o .mxl comprimido):</strong></label>`,
    `  <input type="file" name="file" accept=".musicxml,.xml,.mxl" class="input-file">`,
    `  <p class="field-hint" data-archivo-estado>Máximo ${e(tamanoLegible(limitePartitura()))}. `,
    `Si la obra es larga, exporta solo los compases y las voces que vayas a usar.</p>`,
    `</div>`,
    `<div class="form-group">`,
    `  <label><strong>O pegar directamente código MusicXML:</strong></label>`,
    `  <textarea name="musicxml" class="textarea" rows="8" ` +
    `placeholder="<?xml version=&quot;1.0&quot; encoding=&quot;UTF-8&quot;?>&#10;<score-partwise..."></textarea>`,
    `</div>`,
  ].join('');
}

function base64DeBuffer(buffer) {
  const bytes = new Uint8Array(buffer);
  const tramo = 0x8000;
  let binario = '';
  for (let i = 0; i < bytes.length; i += tramo) {
    binario += String.fromCharCode.apply(null, bytes.subarray(i, i + tramo));
  }
  return btoa(binario);
}

// Conecta el selector de archivo y devuelve la función que obtiene la partitura para enviar.
// El archivo no se vuelca en el cuadro de texto: con obras largas bloqueaba el navegador.
export function prepararArchivoMusicxml(form) {
  const entrada = form.querySelector('input[type="file"]');
  const estado = form.querySelector('[data-archivo-estado]');
  const textoInicial = estado?.textContent || '';
  let archivo = null;
  entrada?.addEventListener('change', () => {
    archivo = entrada.files?.[0] || null;
    if (!estado) return;
    if (!archivo) estado.textContent = textoInicial;
    else if (archivo.size > limitePartitura()) estado.textContent = `${archivo.name}: ${avisoLimite()}`;
    else estado.textContent = `${archivo.name} · ${tamanoLegible(archivo.size)}`;
  });
  return async function partituraParaEnviar() {
    if (archivo) {
      if (archivo.size > limitePartitura()) throw new Error(avisoLimite());
      if (archivo.name.toLowerCase().endsWith('.mxl')) {
        return { mxl_base64: base64DeBuffer(await archivo.arrayBuffer()) };
      }
      return { musicxml: await archivo.text() };
    }
    const pegado = (form.querySelector('textarea[name="musicxml"]')?.value || '').trim();
    if (!pegado) throw new Error('Debes seleccionar un archivo o pegar el código MusicXML.');
    return { musicxml: pegado };
  };
}

// Sin acciones propias: los diálogos que lo usan registran las suyas.
export const actions = {};
