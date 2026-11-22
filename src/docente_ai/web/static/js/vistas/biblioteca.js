import { confirmar } from '../componentes/dialogo.js';
import { request, token, api } from '../api.js';
import { queue, refresh } from '../componentes/trabajos.js';
import {
  dialog,
  render,
  $,
  e,
  subjectStyle,
  formatPeriod,
  header,
  icon,
  modal,
  option,
  primary,
  statusBadge,
  subjectOptions,
  toast,
  normalizeAuthorsDisplay,
} from '../ui.js';
import { subjectModal } from '../componentes/configuracion.js';
import { locatorLabel } from '../componentes/documentos.js';
import { store, subjectName } from '../state.js';
// Módulo local: responsabilidad separada sin alterar el contenido.

export function library() {
  const subjectPeriods = (store.selected ? store.state.subject_periods?.[store.selected] : []) || [];
  return header('BIBLIOTECA DE CONOCIMIENTO', 'Tus fuentes, en un solo lugar.',
    'Elige el conocimiento con el que trabajará tu asistente.', primary('Añadir documentos', 'add-source')
  ) + [
    `<section class="folder-banner"><div class="folder-symbol">${icon('folder')}`,
    `</div><div class="folder-copy"><h3>Una biblioteca que sigue siendo tuya</h3><p>`,
    `Añade archivos aquí o cópialos a tu carpeta Conocimiento.</p></div><button `,
    `class="button ghost" data-action="reveal">Abrir carpeta ${icon('external')}`,
    `</button></section>\n  <div class="library-toolbar"><div class="tabs" `,
    `role="tablist" aria-label="Tipo de fuente">`,
    [
      `${
        [
          ['all', 'Todas las fuentes'],
          ['documental', 'Documentación'],
          ['profesor', 'Mis materiales'],
          ['sin_clasificar', 'Sin clasificar'],
          ['pending', 'Por revisar']
        ].map(([id, text]) => [
          [
            `<button class="tab ${store.tab===id?'active':''}" role="tab" aria-selected="${e(store.tab===id)}`
          ].join(''),
          `" data-tab="${e(id)}">${e(text)}</button>`
        ].join('')).join('')
      }`
    ].join(''),
    `</div><label class="search">${icon('search')}`,
    `<input id="library-search" type="search" placeholder="Buscar en la biblioteca" `,
    `aria-label="Buscar en la biblioteca" value="${e(store.query)}`,
    `"></label></div>\n  <div class="filter-row"><span class="filter-label">CURSO / `,
    [
      `MATERIA</span><button class="chip ${!store.selected?'active':''}" data-subject="">Todas</button>`
    ].join(''),
    [
      `${
        store.state.config.subjects.map(s => [
          [
            `<button class="chip ${store.selected===s.id?'active':''}" data-subject="${e(s.id)}">${e(s.name)}`
          ].join(''),
          `</button>`
        ].join('')).join('')
      }`
    ].join(''),
    `<button class="icon-button" data-action="new-subject" aria-label="Añadir `,
    `materia" title="Añadir materia">${icon('plus')}</button></div>\n  `,
    [
      `${
        subjectPeriods.length ? [
          `<div class="filter-row period-filter-row"><span class="filter-label">`,
          `PERÍODO</span><button class="chip ${!store.selectedPeriod?'active':''}`,
          [
            `" data-period="">Todos os períodos</button>${subjectPeriods.map(botonPeriodo).join('')}</div>`
          ].join('')
        ].join('') : ''
      }`
    ].join(''),
    `\n  <div id="library-results">${libraryResults()}</div>`
  ].join('');
}

export function libraryResults() {
  const docs = store.state.documents.filter(d => (!store.selected || d.shared || d.subjects.includes(store
    .selected)) && (!store.selectedPeriod || d.period === store.selectedPeriod) && (store.tab === 'all' ||
    store.tab === 'pending' && !d.enabled ||
    store.tab === 'sin_clasificar' && (
      d.metadata.origin === 'sin_clasificar' ||
      d.metadata.origin === 'posible_generado_ia' ||
      !d.metadata.origin
    ) ||
    d.category === store.tab) && [
    [
      `${d.metadata.title} ${(d.metadata.authors||[]).join(' ')} `,
      `${(d.metadata.tags||[]).join(' ')} ${d.metadata.origin||''} `
    ].join(''),
    `${d.period||''}`
  ].join('').toLocaleLowerCase().includes(store.query.toLocaleLowerCase()));
  if (!store.state.documents.length) return [
    `<section class="empty-library"><div class="library-art" aria-hidden="true"><span `,
    `class="book-spine"></span><span class="book-spine"></span><span `,
    `class="book-spine"></span></div><h2>Empieza por tus fuentes.</h2><p>Libros, `,
    `artículos y apuntes que conoces y en los que confías. Tú decides qué puede `,
    `utilizar el asistente.</p>${primary('Añadir mi primer documento','add-source','plus')}`,
    `<span class="format-hint">PDF · DOCX · Markdown · TXT</span></section><div `,
    `class="steps"><div class="step"><span>01</span><div><h3>Incorpora tus `,
    `fuentes</h3><p>Arrastra archivos o elígelos desde tu equipo.</p></div></div><div `,
    `class="step"><span>02</span><div><h3>Organiza y revisa</h3><p>Asigna una materia `,
    `y comprueba el contenido.</p></div></div><div class="step"><span>03</span><div>`,
    `<h3>Trabaja con el asistente</h3><p>Consulta y prepara con referencias a tus `,
    `fuentes.</p></div></div></div><div class="form-footer"><span></span><button `,
    [
      `class="button ghost small" data-action="scan">${icon('refresh')}Revisar carpeta</button></div>`
    ].join('')
  ].join('');
  const periodSub = store.selectedPeriod ? ` · ${formatPeriod(store.selectedPeriod)}` : '';
  const selectedDocs = store.selectedDocIds || [];
  const selectedCount = selectedDocs.length;
  const unclassifiedDocs = store.state.documents.filter(d =>
    !d.metadata?.origin || d.metadata?.origin === 'archivo local' || d.metadata?.origin === 'sin_clasificar'
  );
  const unclassifiedCount = unclassifiedDocs.length;

  const batchActions = selectedCount > 0 ? [
    `<div class="batch-bar">`,
    `  <button class="button small primary" data-action="batch-classify-bibliography">`,
    `    ${icon('check')}Clasificar como bibliografía (${e(selectedCount)})`,
    `  </button>`,
    `  <button class="button small ghost" data-action="clear-selected-docs">Deseleccionar</button>`,
    `</div>`
  ].join('') : (
    unclassifiedCount > 0 ? [
      `<div class="batch-bar">`,
      `  <button class="button small secondary" data-action="batch-classify-bibliography">`,
      `    ${icon('check')}Clasificar como bibliografía (${e(unclassifiedCount)})`,
      `  </button>`,
      `  <button class="button small ghost" data-action="select-unclassified-docs">`,
      `    Seleccionar sin clasificar (${e(unclassifiedCount)})`,
      `  </button>`,
      `</div>`
    ].join('') : ''
  );

  return [
    `<div class="library-summary">`,
    `  <div class="summary-meta">`,
    `    <span>${e(docs.length)} ${docs.length===1?'documento':'documentos'}`,
    `    ${store.selected?' · '+e(subjectName(store.selected)):''}${e(periodSub)}</span>`,
    `  </div>`,
    `  <div class="summary-actions">`,
    `    ${batchActions}`,
    `    <button class="button ghost small" data-action="scan">${icon('refresh')}Revisar carpeta</button>`,
    `  </div>`,
    `</div>`
  ].join('') + (docs.length ? `<div class="source-list">${docs.map(filaFuente).join('')}</div>` : [
    `<div class="empty-library"><h2>No hay coincidencias.</h2><p>Prueba otra materia, `,
    `período o una búsqueda diferente.</p><button class="button" `,
    `data-action="clear-filter">Limpiar filtros</button></div>`
  ].join(''));
}

export function sourceModal() {
  if (!store.state.config.subjects.length) {
    subjectModal();
    toast('Primero, crea la materia a la que pertenecen tus fuentes.');
    return;
  }
  store.chosenFiles = [];
  modal('Añadir a tu biblioteca', [
    `<p>Incorpora documentos y revisa su contenido antes de permitir que los utilice `,
    `el asistente.</p><form data-form="upload" id="upload-form"><label `,
    `class="dropzone" id="dropzone" tabindex="0">${icon('up')}`,
    `<strong>Arrastra tus archivos aquí</strong><small>o haz clic para elegirlos · `,
    `PDF, DOCX, TXT y Markdown</small><input class="file-input" type="file" `,
    `id="files" multiple accept=".pdf,.docx,.txt,.md" aria-label="Elegir documentos">`,
    `</label><div class="chosen-files" id="chosen-files">Hasta 300 MB por `,
    `archivo</div><div class="form-row"><div class="field"><label class="label" `,
    `for="upload-subject">Materia</label><select id="upload-subject" name="subject" required>`,
    `${subjectOptions(store.selected,true)}`,
    `</select></div><div class="field"><label class="label" for="upload-category">`,
    `Tipo de contenido</label><select id="upload-category" name="category"><option `,
    `value="documental">Fuente documental</option><option value="profesor">Material `,
    `propio</option></select></div><div class="field"><label class="label" for="upload-origin">`,
    `Origen de la fuente</label><select id="upload-origin" name="origin">`,
    `<option value="bibliografia">Bibliografía</option>`,
    `<option value="fuente_primaria">Fuente primaria</option>`,
    `<option value="programacion">Programación</option>`,
    `<option value="notas_profesor">Notas del profesor</option>`,
    `<option value="generado_ia">Generado por IA</option>`,
    `<option value="sin_clasificar">Sin clasificar</option></select></div></div><p class="field-note">`,
    `Libros y artículos van en documentación. Material propio para tus apuntes. `,
    `Los documentos de IA no entrarán como evidencia.</p><div `,
    `class="dialog-actions"><button class="button ghost" type="button" `,
    `data-action="scan">Revisar carpeta</button><button class="button primary" `,
    `type="submit">Añadir y revisar ${icon('arrow')}</button></div></form>`
  ].join(''));
}

export function setFiles(files) {
  store.chosenFiles = Array.from(files);
  $('#chosen-files').textContent = store.chosenFiles.length ? store.chosenFiles.map(f => f.name).join(' · ') :
    'Hasta 300 MB por archivo';
}

export async function showDocument(id) {
  modal('Abriendo documento',
    '<div class="initial-loading"><span class="spinner"></span>Consultando la biblioteca…</div>');
  const doc = await api('/documents/' + encodeURIComponent(id));
  const version = doc.versions.find(v => v.id === doc.selected_version_id),
    warnings = version?.warnings || [];
  modal(e(doc.metadata.title), [
    `<div class="document-meta"><span class="file-icon ${e(doc.category)}">`,
    `${e(version?.format?.toUpperCase()||'DOC')}</span><span>`,
    `${doc.category==='profesor'?'Material del profesor':'Fuente documental'}<br>`,
    `${e(doc.subjects.map(subjectName).join(', ')||'Sin materia')}</span></div>`,
    [
      `${
        version?.derived_from_version_id ?
          '<p class="field-note">Texto OCR · Versión derivada. El PDF original se conserva por separado.</p>' : ''
      }`
    ].join(''),
    `${version?.error?`<div class="notice error">${e(version.error)}</div>`:''}`,
    `${warnings.map(w=>`<div class="notice warning">${e(w)}</div>`).join('')}`,
    `<details class="metadata"><summary>Editar título, autor y materia</summary><form `,
    `data-form="metadata" data-id="${e(id)}`,
    `"><div class="field"><label class="label" for="doc-title">Título</label><input `,
    `class="input" id="doc-title" name="title" required value="${e(doc.metadata.title)}`,
    `"></div><div class="form-row"><div class="field"><label class="label" `,
    `for="doc-authors">Autores, separados por punto y coma</label><input `,
    [
      `class="input" id="doc-authors" name="authors" value="${e(doc.metadata.authors?.join('; ')||'')}`
    ].join(''),
    `"></div><div class="field"><label class="label" for="doc-year">Año · `,
    `opcional</label><input class="input" id="doc-year" name="year" type="number" value="`,
    [
      `${e(doc.metadata.year||'')}"></div></div><div class="field"><label class="label" for="doc-subject">`
    ].join(''),
    `Materia</label><select id="doc-subject" name="subject" required>`,
    `${subjectOptions(doc.subjects[0]||'',true)}`,
    `</select></div><div class="field"><label class="label" for="doc-origin">Origen</label>`,
    `<select id="doc-origin" name="origin">`,
    `${option('bibliografia', 'Bibliografía', doc.metadata.origin||'sin_clasificar')}`,
    `${option('fuente_primaria', 'Fuente primaria', doc.metadata.origin||'sin_clasificar')}`,
    `${option('programacion', 'Programación didáctica', doc.metadata.origin||'sin_clasificar')}`,
    `${option('notas_profesor', 'Notas del profesor', doc.metadata.origin||'sin_clasificar')}`,
    `${option(
      'posible_generado_ia',
      'Posible generado por IA (por confirmar)',
      doc.metadata.origin||'sin_clasificar'
    )}`,
    `${option('generado_ia', 'Generado por IA', doc.metadata.origin||'sin_clasificar')}`,
    `${option('sin_clasificar', 'Sin clasificar', doc.metadata.origin||'sin_clasificar')}`,
    `</select></div><button class="button small" type="submit">Guardar `,
    `cambios</button></form></details><div class="panel-header"><h3>Vista previa del `,
    [
      `contenido</h3><button class="button ghost small" data-original="${e(id)}">${icon('download')}`
    ].join(''),
    `Original</button>`,
    [
      `${
        version?.derived_from_version_id ? [
          `<button class="button ghost small" data-ocr-document="${e(id)}">${icon('download')}`,
          `PDF con texto OCR</button>`
        ].join('') : ''
      }`
    ].join(''),
    `</div><div class="text-preview">`,
    [
      `${
        doc.segments.map(s => `<small>${e(locatorLabel(s.locator))}</small>${e(s.text)}`).join('') ||
          'No se ha podido extraer texto utilizable.'
      }`
    ].join(''),
    `</div>`,
    [
      `${
        doc.preview_truncated ?
          '<p class="field-note">Vista previa abreviada. El original completo se conserva en la biblioteca.</p>' : ''
      }`
    ].join(''),
    `<form data-form="authorize" data-id="${e(id)}">`,
    [
      `${
        warnings.length ?
          '<label class="check"><input type="checkbox" name="accept_warnings" required>He ' +
            'revisado los avisos y acepto utilizar esta extracción.</label>' :
          ''
      }`
    ].join(''),
    [
      `<div class="dialog-actions"><button type="button" class="button danger small" data-delete-document="`
    ].join(''),
    `${e(id)}">${icon('trash')}Eliminar de la biblioteca</button>`,
    [
      `${
        doc.enabled ? [
          `<button type="button" class="button ghost small" data-exclude="${e(id)}`,
          `">Excluir del asistente</button>`
        ].join('') : '<span class="field-note">Este archivo aún no puede utilizarse.</span>'
      }`
    ].join(''),
    [
      `<button class="button primary" type="submit" ${version?.status==='failed'?'disabled':''}>`
    ].join(''),
    [
      `${icon('check')}${doc.enabled?'Preparar de nuevo':'Permitir al asistente'}</button></div></form>`
    ].join('')
  ].join(''));
}

export async function scanFolder() {
  modal('Archivos de tu carpeta',
    '<div class="initial-loading"><span class="spinner"></span>Revisando archivos locales…</div>');
  const data = await api('/inbox');
  const pending = data.files.filter(f => !f.imported);
  modal('Archivos de tu carpeta', [
    `<p>Incorpora los archivos nuevos o sus versiones actualizadas. Después podrás `,
    `revisar y autorizar cada fuente.</p>`,
    [
      `${
        data.truncated ? '<div class="notice warning">Se muestran los primeros 1000 archivos de la carpeta.</div>' :
          ''
      }`
    ].join(''),
    [
      `${
        pending.length ? pending.map(f => [
          `<form class="inbox-row" data-form="inbox" data-path="${e(f.path)}" data-document-id="`,
          `${e(f.document_id||'')}"><div>${icon('document')}<span>${e(f.name)}`,
          `${f.document_id?' <span class="pill">Nueva versión</span>':''}</span></div>`,
          [
            `${
        f.too_large ? '<div class="notice error">Supera los 300 MB por archivo.</div>' : [
          `<div class="form-row"><select name="subject" aria-label="Materia de ${e(f.name)}" `,
          `${f.document_id?'disabled':'required'}>${subjectOptions(f.subject||store.selected,true)}`,
          [
            `</select><select name="category" aria-label="Tipo de ${e(f.name)}" ${f.document_id?'disabled':''}>`
          ].join(''),
          `${option('documental','Fuente documental',f.category)}`,
          `${option('profesor','Material propio',f.category)}`,
          `</select><button class="button small" type="submit">Incorporar</button></div>`
        ].join('')
        }`
          ].join(''),
          `</form>`
        ].join('')).join('') : [
          `<div class="empty-compact"><h2>Todo al día.</h2><p>`,
          [
            `${
        data.files.length ? 'Los archivos de esta carpeta ya están incorporados.' :
          'Copia tus documentos a Conocimiento o añádelos desde la aplicación.'
        }`
          ].join(''),
          `</p>${primary('Añadir documentos','add-source')}</div>`
        ].join('')
      }`
    ].join(''),
    [
      `<div class="dialog-actions"><button class="button ghost" data-action="reveal">Abrir carpeta `
    ].join(''),
    [
      `${icon('external')}</button><button class="button" data-action="close-dialog">Cerrar</button></div>`
    ].join('')
  ].join(''));
}

function filaFuente(d) {
  const isSelected = (store.selectedDocIds || []).includes(d.id);
  const firstSubj = d.subjects && d.subjects.length ? d.subjects[0] : 'none';
  const subjBadges = d.shared ? '<span class="subject-badge subject-tag">Compartido</span>' : (d
    .subjects && d.subjects.length ? d.subjects.map(s => [
      `<span class="subject-badge subject-tag" style="${e(subjectStyle(s))}">${e(subjectName(s))}</span>`
    ].join('')).join(' ') :
    '<span class="subject-badge subject-tag">Sin materia</span>');
  const isUnclassified = !d.metadata.origin || d.metadata.origin === 'sin_clasificar' ||
    d.metadata.origin === 'archivo local';
  const subtitle = normalizeAuthorsDisplay(d.metadata.authors).join(', ') || (d.category === 'profesor' ?
    'Material propio' : 'Autor pendiente de indicar');
  return [
    `<div class="source-row-wrap ${isSelected ? 'selected' : ''}">`,
    `  <label class="doc-select-box" title="Seleccionar para clasificar">`,
    `    <input type="checkbox" class="doc-select-checkbox" data-select-doc="${e(d.id)}" ` +
    `data-action="toggle-doc-select" ${isSelected ? 'checked' : ''} aria-label="Seleccionar ${e(d.metadata.title)}">`,
    `  </label>`,
    `  <button class="source-row subject-colored" style="${e(subjectStyle(firstSubj))}" data-document="${e(d.id)}">`,
    `    <span class="file-icon ${e(d.category)}">${e(d.format.toUpperCase())}</span>`,
    `    <span><span class="source-title">${e(d.metadata.title)}</span><span class="source-subtitle">`,
    `    ${e(subtitle)}`,
    `${d.metadata.year ? ' · ' + e(d.metadata.year) : ''}`,
    `${d.period ? ` · <span class="period-tag">${e(formatPeriod(d.period))}</span>` : ''}`,
    `${
      d.metadata.origin === 'generado_ia' ? ' · <span class="pill warning">Generado por IA</span>' :
      d.metadata.origin === 'posible_generado_ia' ? ' · <span class="pill warning">Posible IA (por confirmar)</span>' :
      isUnclassified ? ' · <span class="pill danger">Sin clasificar</span>' :
      d.metadata.origin === 'fuente_primaria' ? ' · <span class="pill">Fuente primaria</span>' :
      d.metadata.origin === 'notas_profesor' ? ' · <span class="pill">Notas profesor</span>' : ''
    }`,
    `    </span></span><span class="source-area">${subjBadges}</span>${statusBadge(d)}${icon('arrow')}`,
    `  </button>`,
    `</div>`
  ].join('');
}

function botonPeriodo(p) {

  const pCount = store.state.documents.filter(d => (!store.selected || d.shared || d.subjects.includes(store
    .selected)) && d.period === p).length;
  return [
    `<button class="chip ${store.selectedPeriod===p?'active':''}" data-period="${e(p)}">`,
    `${e(formatPeriod(p))}${pCount ? ` <small>(${e(pCount)})</small>` : ''}</button>`
  ].join('');

}

// Acciones y formularios de este módulo; delegación central en main.js.
async function accionOpenDocument({target}) {
  await showDocument(target.dataset.document);
}

async function accionOpenDeleteDocument({target}) {
  const docId = target.dataset.deleteDocument;
  if (!await confirmar({titulo: 'Eliminar documento', accion: 'Eliminar', peligro: true, mensaje:
      '¿Estás seguro de que deseas eliminar este documento de tu biblioteca? Se ' +
        'eliminarán todas sus versiones y fragmentos procesados.'
    })) return;
  target.disabled = true;
  await api('/documents/' + encodeURIComponent(docId) + '/delete', {});
  if (dialog.open) dialog.close();
  await refresh();
  toast('Documento eliminado de la biblioteca.');
}

async function accionOpenExclude({target}) {
  target.disabled = true;
  await api('/documents/' + target.dataset.exclude + '/exclude', {});
  dialog.close();
  await refresh();
  toast('Fuente excluida. El asistente ya no puede utilizarla.');
}

async function accionSelectPeriod({target}) {
  store.selectedPeriod = target.dataset.period;
  render();
}

async function accionSelectSubject({target}) {
  store.selected = target.dataset.subject;
  store.selectedPeriod = '';
  localStorage.setItem('enjambre-subject', store.selected);
  render();
}

async function accionSelectTab({target}) {
  store.tab = target.dataset.tab;
  render();
}

async function accionAddSource() {
  sourceModal();
}

async function accionReveal() {
  await api('/reveal', {});
}

async function accionScan() {
  await scanFolder();
}

async function accionClearFilter() {
  store.selected = '';
  store.selectedPeriod = '';
  store.tab = 'all';
  store.query = '';
  render();
}

async function formularioUpload({data, button}) {
  if (!store.chosenFiles.length) throw new Error('Elige al menos un archivo.');
  if (store.chosenFiles.length > 8) throw new Error('Añade hasta ocho archivos cada vez.');
  for (const file of store.chosenFiles) {
    if (!/\.(pdf|docx|md|txt)$/i.test(file.name)) throw new Error(
      'Solo se admiten PDF, DOCX, Markdown y TXT.');
    if (file.size > 300 * 1024 * 1024) throw new Error(file.name + ' supera los 300 MB.');
  }
  let uploaded = 0;
  for (const file of store.chosenFiles) {
    button.textContent = `Añadiendo ${++uploaded} de ${store.chosenFiles.length}…`;
    const response = await request('/api/upload?name=' + encodeURIComponent(file.name), {
      method: 'POST',
      headers: {
        'X-Docente-Token': token
      },
      body: file
    });
    const stored = await response.json();
    if (!response.ok) throw new Error(stored.error);
    await queue('/import', {
      ...data,
      path: stored.path
    });
  }
  dialog.close();
  toast('Archivos añadidos. Revisa cada fuente para permitir su uso.');
}

async function formularioInbox({form, data}) {
  await queue('/import', {
    ...data,
    path: form.dataset.path,
    document_id: form.dataset.documentId || undefined
  });
  form.innerHTML = '<p class="inbox-status">' + icon('check') +
    ' En proceso. Aparecerá en la biblioteca para su revisión.</p>';
}

async function formularioAuthorize({form, data}) {
  await queue('/documents/' + form.dataset.id + '/authorize', {
    accept_warnings: !!data.accept_warnings
  });
  dialog.close();
}

async function formularioMetadata({form, data}) {
  await api('/documents/' + form.dataset.id + '/metadata', {
    ...data,
    authors: data.authors.split(';').map(a => a.trim()).filter(Boolean),
    year: data.year ? Number(data.year) : null
  });
  await refresh();
  await showDocument(form.dataset.id);
  toast('Metadatos actualizados.');
}

async function accionBatchClassifyBibliography() {
  const selected = store.selectedDocIds || [];
  let idsToClassify = selected;
  if (!idsToClassify.length) {
    const unclassified = (store.state.documents || []).filter(d =>
      !d.metadata?.origin || d.metadata?.origin === 'archivo local' || d.metadata?.origin === 'sin_clasificar'
    );
    if (!unclassified.length) {
      toast('No hay documentos sin clasificar en la biblioteca.');
      return;
    }
    if (!await confirmar({titulo: 'Clasificar bibliografía',
      mensaje: `¿Deseas clasificar como bibliografía los ${unclassified.length} documentos pendientes?`})) {
      return;
    }
    idsToClassify = unclassified.map(d => d.id);
  }

  const res = await api('/documents/batch-origin', { ids: idsToClassify, origin: 'bibliografia' });
  store.selectedDocIds = [];
  await refresh();
  toast(`${res.updated || idsToClassify.length} documentos clasificados como bibliografía.`);
}

function accionToggleDocSelect({target, event}) {
  event?.stopPropagation?.();
  const docId = target.dataset.selectDoc;
  if (!docId) return;
  store.selectedDocIds = store.selectedDocIds || [];
  if (store.selectedDocIds.includes(docId)) {
    store.selectedDocIds = store.selectedDocIds.filter(id => id !== docId);
  } else {
    store.selectedDocIds.push(docId);
  }
  render();
}

function accionSelectUnclassifiedDocs() {
  const unclassified = (store.state.documents || []).filter(d =>
    !d.metadata?.origin || d.metadata?.origin === 'archivo local' || d.metadata?.origin === 'sin_clasificar'
  );
  store.selectedDocIds = unclassified.map(d => d.id);
  render();
}

function accionClearSelectedDocs() {
  store.selectedDocIds = [];
  render();
}

export const actions = {
  'open-document': accionOpenDocument,
  'delete-document': accionOpenDeleteDocument,
  'exclude': accionOpenExclude,
  'select-period': accionSelectPeriod,
  'select-subject': accionSelectSubject,
  'select-tab': accionSelectTab,
  'add-source': accionAddSource,
  'reveal': accionReveal,
  'scan': accionScan,
  'clear-filter': accionClearFilter,
  'batch-classify-bibliography': accionBatchClassifyBibliography,
  'toggle-doc-select': accionToggleDocSelect,
  'select-unclassified-docs': accionSelectUnclassifiedDocs,
  'clear-selected-docs': accionClearSelectedDocs,
};

export const forms = {
  'upload': formularioUpload,
  'inbox': formularioInbox,
  'authorize': formularioAuthorize,
  'metadata': formularioMetadata,
};

export const clickBindings = [
  {priority: 1, matches: target => target.dataset.document, action: 'open-document'},
  {priority: 4, matches: target => target.dataset.selectDoc, action: 'toggle-doc-select'},
  {
    priority: 5,
    matches: target => target.dataset.action === 'batch-classify-bibliography',
    action: 'batch-classify-bibliography',
  },
  {
    priority: 6,
    matches: target => target.dataset.action === 'select-unclassified-docs',
    action: 'select-unclassified-docs',
  },
  {priority: 7, matches: target => target.dataset.action === 'clear-selected-docs', action: 'clear-selected-docs'},
  {priority: 12, matches: target => target.dataset.deleteDocument, action: 'delete-document'},
  {priority: 13, matches: target => target.dataset.exclude, action: 'exclude'},
  {priority: 24, matches: target => 'period' in target.dataset, action: 'select-period'},
  {priority: 25, matches: target => 'subject' in target.dataset, action: 'select-subject'},
  {priority: 26, matches: target => target.dataset.tab, action: 'select-tab'},
];

export const events = {
  'input': {
    '#library-search': event => {
      store.query = event.target.value;
      $('#library-results').innerHTML = libraryResults();
    },
  },
  'change': {
    '#files': event => {
      setFiles(event.target.files);
    },
  },
  'keydown': {
    '#dropzone': event => {
      if (!['Enter', ' '].includes(event.key)) return;
      event.preventDefault();
      $('#files').click();
    },
    '[role="tab"]': event => {
      if (event.target.getAttribute('role') !== 'tab' || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(
          event.key)) return;
      event.preventDefault();
      const tabs = Array.from(document.querySelectorAll('[role="tab"]')),
        index = tabs.indexOf(event.target);
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key ===
        'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      tabs[next].click();
      document.querySelectorAll('[role="tab"]')[next].focus();
    },
  },
  'dragover': {
    '#dropzone': event => {
      event.preventDefault();
      $('#dropzone').classList.add('dragging');
    },
  },
  'dragleave': {
    '#dropzone': event => {
      event.target.closest('#dropzone')?.classList.remove('dragging');
    },
  },
  'drop': {
    '#dropzone': event => {
      event.preventDefault();
      setFiles(event.dataTransfer.files);
      $('#dropzone').classList.remove('dragging');
    },
  },
};
