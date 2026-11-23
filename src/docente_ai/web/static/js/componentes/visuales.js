import { e } from '../ui.js';

// Elementos visuales de estudio: cronología de época y cuadro comparativo.
// Se dibujan en el navegador a partir de los datos ya validados por el servidor;
// el servidor marca en cada hito si su fecha está documentada en un pasaje citado.

const ANCHO = 960;
const MARGEN = 24;
const ALTO_FILA_BANDA = 22;
const ALTO_FILA_BARRA = 26;
const ALTO_FILA_PUNTO = 34;
const ANCHO_LETRA = 6.6;
const MAX_LETRAS = 34;

export function formatoAnos(inicio, fin) {
  const uno = ano => (Number.isInteger(ano) ? (ano < 0 ? `${-ano} a. C.` : String(ano)) : '');
  let texto = uno(inicio);
  if (Number.isInteger(fin) && fin !== inicio) texto += `–${uno(fin)}`;
  return texto;
}

function recortar(texto, letras = MAX_LETRAS) {
  const limpio = String(texto || '');
  return limpio.length > letras ? `${limpio.slice(0, letras - 1)}…` : limpio;
}

function anchoTexto(texto) {
  return Math.min(String(texto || '').length, MAX_LETRAS) * ANCHO_LETRA + 8;
}

// Reparto voraz en filas para que ni barras ni etiquetas se pisen.
function colocar(elementos) {
  const finales = [];
  return [...elementos].sort((a, b) => a.x0 - b.x0).map(el => {
    let fila = finales.findIndex(fin => fin < el.x0 - 6);
    if (fila < 0) {
      fila = finales.length;
      finales.push(el.x1);
    } else {
      finales[fila] = el.x1;
    }
    return { ...el, fila };
  });
}

function pasoDeMarcas(amplitud) {
  const pasos = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000];
  return pasos.find(paso => amplitud / paso <= 10) || 1000;
}

function hitosVisibles(visual, alumnado) {
  const hitos = (visual?.items || []).filter(item => Number.isInteger(item.start));
  return alumnado ? hitos.filter(item => item.fecha_documentada) : hitos;
}

export function lineaTemporalSVG(visual, opciones) {
  const alumnado = Boolean(opciones?.alumnado);
  const hitos = hitosVisibles(visual, alumnado);
  if (!hitos.length) return '';
  const anos = hitos.flatMap(item => [item.start, Number.isInteger(item.end) ? item.end : item.start]);
  let minimo = Math.min(...anos);
  let maximo = Math.max(...anos);
  const holgura = Math.max(2, Math.round((maximo - minimo) * 0.05));
  minimo -= holgura;
  maximo += holgura;
  const util = ANCHO - 2 * MARGEN;
  const x = ano => MARGEN + ((ano - minimo) / (maximo - minimo)) * util;
  const fin = item => (Number.isInteger(item.end) ? item.end : item.start);
  const claseFuente = item => (item.fecha_documentada ? '' : ' tl-sin-fuente');

  const bandas = colocar(hitos.filter(item => item.lane === 'contexto').map(item => ({
    item, x0: x(item.start), x1: Math.max(x(fin(item)), x(item.start) + anchoTexto(item.label)),
  })));
  const barras = colocar(hitos.filter(item => item.lane === 'persona').map(item => ({
    item, x0: x(item.start), x1: Math.max(x(fin(item)), x(item.start) + anchoTexto(item.label)),
  })));
  const puntos = colocar(hitos.filter(item => !['contexto', 'persona'].includes(item.lane)).map(item => {
    const centro = x(item.start);
    const ancho = anchoTexto(`${formatoAnos(item.start)} · ${item.label}`);
    const x0 = Math.min(Math.max(MARGEN, centro - 10), ANCHO - MARGEN - ancho);
    return { item, centro, x0, x1: x0 + ancho };
  }));

  const filasBanda = bandas.length ? Math.max(...bandas.map(b => b.fila)) + 1 : 0;
  const filasBarra = barras.length ? Math.max(...barras.map(b => b.fila)) + 1 : 0;
  const filasPunto = puntos.length ? Math.max(...puntos.map(p => p.fila)) + 1 : 0;
  const yBandas = 8;
  const yBarras = yBandas + filasBanda * ALTO_FILA_BANDA + (filasBanda ? 6 : 0);
  const yEje = yBarras + filasBarra * ALTO_FILA_BARRA + 14;
  const yPuntos = yEje + 34;
  const alto = yPuntos + filasPunto * ALTO_FILA_PUNTO + 6;

  const partes = [];
  // Primero todas las bandas y después sus etiquetas, para que una banda no tape el nombre de otra.
  bandas.forEach(({ item }, indice) => {
    const x0 = x(item.start);
    const anchoBanda = Math.max(x(fin(item)) - x0, 3);
    const clase = 'tl-banda tl-banda-' + (indice % 2) + claseFuente(item);
    partes.push(
      `<rect class="${e(clase)}" x="${e(x0.toFixed(1))}" y="${e(yBandas)}" width="${e(anchoBanda.toFixed(1))}" ` +
      `height="${e((yEje - yBandas).toFixed(1))}" rx="4"><title>${e(item.label)} ` +
      `(${e(formatoAnos(item.start, item.end))})</title></rect>`
    );
  });
  bandas.forEach(({ item, fila }) => {
    partes.push(
      `<text class="${e(`tl-banda-etiqueta${claseFuente(item)}`)}" x="${e((x(item.start) + 6).toFixed(1))}" ` +
      `y="${e(yBandas + 15 + fila * ALTO_FILA_BANDA)}">${e(recortar(item.label))}</text>`
    );
  });
  const paso = pasoDeMarcas(maximo - minimo);
  for (let ano = Math.ceil(minimo / paso) * paso; ano <= maximo; ano += paso) {
    const xi = x(ano).toFixed(1);
    partes.push(`<line class="tl-marca" x1="${e(xi)}" x2="${e(xi)}" y1="${e(yEje - 4)}" y2="${e(yEje + 4)}"/>`,
      `<text class="tl-marca-texto" x="${e(xi)}" y="${e(yEje + 18)}">${e(formatoAnos(ano))}</text>`);
  }
  partes.push(`<line class="tl-eje" x1="${e(MARGEN)}" x2="${e(ANCHO - MARGEN)}" y1="${e(yEje)}" y2="${e(yEje)}"/>`);
  barras.forEach(({ item, fila }) => {
    const x0 = x(item.start);
    const y = yBarras + fila * ALTO_FILA_BARRA;
    const anchoBarra = Math.max(x(fin(item)) - x0, 4);
    partes.push(
      `<rect class="${e(`tl-barra${claseFuente(item)}`)}" x="${e(x0.toFixed(1))}" y="${e(y)}" ` +
      `width="${e(anchoBarra.toFixed(1))}" height="16" rx="8">` +
      `<title>${e(item.label)} (${e(formatoAnos(item.start, item.end))})</title></rect>`,
      `<text class="${e(`tl-barra-etiqueta${claseFuente(item)}`)}" x="${e((x0 + 8).toFixed(1))}" y="${e(y + 12)}">` +
      `${e(recortar(item.label))}</text>`
    );
  });
  puntos.forEach(({ item, centro, x0, fila }) => {
    const y = yPuntos + fila * ALTO_FILA_PUNTO;
    const xc = centro.toFixed(1);
    partes.push(
      `<line class="tl-guia" x1="${e(xc)}" x2="${e(xc)}" y1="${e(yEje)}" y2="${e(y - 12)}"/>`,
      `<circle class="${e(`tl-punto${claseFuente(item)}`)}" cx="${e(xc)}" cy="${e(yEje)}" r="5">` +
      `<title>${e(item.label)}</title></circle>`,
      `<text class="${e(`tl-punto-texto${claseFuente(item)}`)}" x="${e(x0.toFixed(1))}" y="${e(y)}">` +
      `<tspan class="tl-ano">${e(formatoAnos(item.start))}</tspan> · ${e(recortar(item.label))}</text>`
    );
  });
  const svg = partes.join('');
  return `<svg class="cronologia-svg" viewBox="0 0 ${e(ANCHO)} ${e(alto.toFixed(0))}" role="img" ` +
    `aria-label="${e(visual.title || 'Cronología')}">${svg}</svg>`;
}

function avisoHito(item, alumnado) {
  if (alumnado) return '';
  if (!item.fecha_documentada) {
    return '<em class="cronologia-sin-fuente">fecha sin fuente en la biblioteca: compruébala</em>';
  }
  return item.fuente_fecha ? `<em>${e(item.fuente_fecha)}</em>` : '';
}

export function listaCronologiaHTML(visual, opciones) {
  const alumnado = Boolean(opciones?.alumnado);
  const hitos = hitosVisibles(visual, alumnado).sort((a, b) => a.start - b.start);
  if (!hitos.length) return '';
  const filas = hitos.map(item => `<li><strong>${e(formatoAnos(item.start, item.end))}</strong> ${e(item.label)}` +
    `${item.detail ? `<span>${e(item.detail)}</span>` : ''}${avisoHito(item, alumnado)}</li>`).join('');
  return `<ol class="cronologia-lista">${filas}</ol>`;
}

function avisoFechasPendientes(visual, alumnado) {
  const pendientes = alumnado ? 0 : hitosVisibles(visual, false).filter(item => !item.fecha_documentada).length;
  if (!pendientes) return '';
  return `<p class="aviso-fechas">${e(pendientes)} fecha${pendientes === 1 ? '' : 's'} sin fuente en la ` +
    'biblioteca: aparecen atenuadas y el alumnado no las ve.</p>';
}

export function cronologiaHTML(visual, opciones) {
  const alumnado = Boolean(opciones?.alumnado);
  const svg = lineaTemporalSVG(visual, { alumnado });
  if (!svg) return '';
  return `<div class="cronologia">${avisoFechasPendientes(visual, alumnado)}${svg}` +
    `${listaCronologiaHTML(visual, { alumnado })}</div>`;
}

export function cuadroComparativoHTML(visual) {
  const columnas = visual?.columns || [];
  if (!columnas.length) return '';
  const cabecera = columnas.map(columna => `<th scope="col">${e(columna)}</th>`).join('');
  const filas = (visual.items || []).map(item => {
    const celdas = columnas.map((_, indice) => `<td>${e((item.values || [])[indice] || '')}</td>`).join('');
    const nota = item.detail ? `<span>${e(item.detail)}</span>` : '';
    return `<tr><th scope="row">${e(item.label)}${nota}</th>${celdas}</tr>`;
  }).join('');
  return `<div class="tabla-comparativa-envoltorio"><table class="tabla-comparativa"><thead><tr>` +
    `<th scope="col">Aspecto</th>${cabecera}</tr></thead><tbody>${filas}</tbody></table></div>`;
}

export function esVisualEstructurado(visual) {
  return visual?.type === 'timeline' || visual?.type === 'comparison';
}

export function cuerpoVisualHTML(visual, opciones) {
  const alumnado = Boolean(opciones?.alumnado);
  if (visual?.type === 'timeline') return cronologiaHTML(visual, { alumnado });
  if (visual?.type === 'comparison') return cuadroComparativoHTML(visual);
  return '';
}

// Pares etiqueta-detalle para las diapositivas, que muestran listas.
export function itemsParaLista(visual, opciones) {
  const alumnado = Boolean(opciones?.alumnado);
  if (visual?.type === 'timeline') {
    return hitosVisibles(visual, alumnado).sort((a, b) => a.start - b.start)
      .map(item => ({ label: `${formatoAnos(item.start, item.end)} · ${item.label}`, detail: item.detail || '' }));
  }
  if (visual?.type === 'comparison') {
    const columnas = visual.columns || [];
    return (visual.items || []).map(item => ({
      label: item.label,
      detail: columnas.map((columna, indice) => `${columna}: ${(item.values || [])[indice] || ''}`).join(' · '),
    }));
  }
  return visual?.items || [];
}

// Sin acciones propias: lo usan la guía, el material del alumnado y las diapositivas.
export const actions = {};
