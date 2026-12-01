# Inventario de paridad · rediseño «Hoy y Clases»

Rama: `refactor/hoy-y-clases`, sobre `main` en `4105d16` (1 dic 2026).
Fuente: lectura del código de `src/docente_ai/web/` y recorrido de la app con el espacio sintético de `scripts/check_ui_local.py`.

**Qué es.** Todo lo que la versión actual hace y la nueva debe seguir haciendo. Una reescritura pierde justo lo que no se ve.

**Estados.**
- **mantener:** igual en comportamiento, aunque cambie de sitio o de aspecto.
- **cambiar:** se mantiene la función con otro diseño; se indica cuál.
- **eliminar (propuesto):** solo lo decide el profesor. Hasta entonces se trata como *mantener*.

La columna «Destino» dice dónde vive cada cosa en la navegación nueva: **Hoy · Clases · Biblioteca · Ajustes**.

## 1. Rutas y navegación

| Actual | Estado | Destino |
|---|---|---|
| `#biblioteca`, vista por defecto | cambiar | Vista por defecto pasa a `#hoy`. `#biblioteca` sigue existiendo |
| `#asistente` | cambiar | «Preguntar a tus fuentes», dentro de Biblioteca. `#asistente` redirige ahí |
| `#propuestas` | cambiar | Las propuestas viven en Clases (por grupo y sesión), y las que no tienen sesión van a «Sin asignar». `#propuestas` redirige a Clases |
| `#diario` | cambiar | El planificador semanal y el historial pasan a Clases, y el registro rápido a Hoy. `#diario` redirige a Clases |
| `#ajustes` | mantener | Ajustes |
| Hash desconocido, que cae en biblioteca (`state.js::view`) | cambiar | Cae en Hoy |
| Menú móvil: botón «Menú», `aria-expanded` y `aria-controls`, cierre con Escape y al navegar, foco devuelto al botón | mantener | Menú de la barra superior compacta |
| Enlace «Saltar al contenido» (`.skip`) | mantener | — |
| Contador de fuentes en la navegación (`#source-count`) | mantener | Junto a Biblioteca |
| Indicador del proveedor (`#generation-indicator`) y botón de conexión (`data-action="status"`) | cambiar | Un solo LED con nombre del proveedor y estado. La acción de comprobar se mantiene |
| Miga de pan «Mi espacio / sección» (`#section-name`) | eliminar (propuesto) | La navegación ya marca la sección |
| Estado «Tu espacio está cerrado» tras apagar | mantener | — |

## 2. Hoy (hoy es la tarjeta `componentes/agenda.js::dailyAgenda`, repetida en todas las vistas)

| Actual | Estado | Destino |
|---|---|---|
| Sesiones del día desde `/api/planner?date=` con hora, materia, grupo, aula y color de materia | mantener | Hoy, como lista principal |
| Estado de la sesión: Ahora, Próxima o Finalizada | mantener | Hoy, con LED y texto |
| «Preparar» la sesión (`data-prepare-session`), que abre «Preparar una propuesta» con grupo y fecha | mantener | Acción de la sesión en Hoy |
| «Dar feedback» de la sesión (`data-feedback-session`) en modo diario | cambiar | Acción «Anotar» de la sesión en Hoy, sin cambiar de vista |
| Mensaje «Hoy no tienes clases programadas» | mantener | Estado vacío de Hoy, con acceso a la semana |
| La tarjeta repetida en cabeza de cada vista | eliminar (propuesto) | Solo existe la vista Hoy |
| Nuevo: estado de la propuesta vinculada (sin preparar, borrador, aprobada) y acceso a Proyectar | nuevo | Hoy |

## 3. Propuestas

### 3.1 Listado (`vistas/propuestas.js::proposals`)

| Actual | Estado | Destino |
|---|---|---|
| Tarjetas con materia, estado (Borrador, Por revisar, Aprobada), fecha, grupo, duración y «Abrir propuesta» (`data-action="open-run"`) | cambiar | Filas compactas en Clases, agrupadas por grupo y sesión. «Sin asignar» para las propuestas sin sesión |
| Eliminar desde la tarjeta (`delete-run`), con el diálogo `confirmar()` | mantener | Menú de la fila |
| «Nueva propuesta» (`new-proposal`) | mantener | Clases, como acción principal, y en cada sesión de Hoy |
| Estado vacío «Una clase empieza con una buena idea.» | cambiar | Una línea más la acción |
| Cabecera «TALLER DOCENTE · De las fuentes a la clase.» | eliminar (propuesto) | — |

### 3.2 Crear y regenerar

| Actual | Estado | Destino |
|---|---|---|
| Modal «Preparar una propuesta» (`data-form="proposal"`): materia, grupo, sesión prevista (`sessionOptions`), unidad (`unitOptions`), duración, tema, indicaciones y aviso de fecha sin clase (`checkDateWarning`) | mantener | — |
| Modal «Primero, tu grupo», si no hay grupos | mantener | — |
| «He entendido esto» (`/api/planning/preview-requirements`): requisitos con fragmento literal, ejecutor editable, añadir y borrar, sugerencias aparte, banner de fallo de extracción, fichas aplicables con casilla e «Importar MusicXML» en los pendientes | mantener | — |
| Regenerar (`regenerate-proposal`), que crea una propuesta nueva y abre «He entendido esto» con los requisitos previos | mantener | Menú «Más» |
| Ampliar (`expand-proposal`, modal «Ampliar propuesta pedagógica») | mantener | Menú «Más» |
| Cola de trabajos: panel en vivo (`trabajos.js`, SSE `/api/jobs/{id}/events`), cancelar (`cancel-job`), descartar panel (`dismiss-live`), bandeja `#job-tray` y avisos `/api/inbox` | mantener | Indicador global en la barra y panel de la propuesta en curso |
| Toasts: «Analizando requisitos…», «Preparando el borrador con tus fuentes.», «Consulta en marcha. Puedes seguir navegando.» | mantener | — |

### 3.3 Propuesta abierta (`componentes/documentos.js`, 1.239 líneas)

| Actual | Estado | Destino |
|---|---|---|
| Cabecera: materia (editable, `edit-proposal-subject`), estado, grupo, duración y título editable (`edit-proposal-title`) | mantener | — |
| Barra de acciones (primarias: Material del alumnado y Proyectar; secundarias: Guardar Markdown, Copiar y Anexo documental; «Más»: Ampliar, Regenerar y Eliminar) | mantener | — |
| Panel rojo de requisitos no cumplidos con su acción | mantener | — |
| «Tus indicaciones» | mantener | Plegado bajo la cabecera |
| Objetivos | mantener | — |
| Contenidos y ejemplos: secciones con título, texto, ideas clave, notas numeradas y ejemplos musicales (`scoreExampleCard`) con compases editables y análisis calculado | mantener | — |
| Esquemas calculados (componentes didácticos: tetracordos, Gran Sistema Perfecto, monocordio, escalera y línea temporal) con selector de afinación y audio | mantener | — |
| Secuencia de aula: minutos, modalidad, «Trabaja: …», pautas, consigna, entregable, solución y aviso de actividad sin material | mantener | — |
| Organización y evaluación (recursos, nivel, evaluación, observaciones) | mantener | — |
| Esquema gráfico (visualizaciones `.source-visual-*`) | mantener | — |
| Notas y fuentes al final | mantener | — |
| Control de calidad plegado: cobertura de requisitos | mantener | — |
| Glosario de ficha con «Revisar y verificar» (`verificar-ficha`, `POST /api/fichas/{id}/verificar`) | mantener | — |
| Ejemplos musicales pendientes: adoptar (`adopt-score`), descartar (`discard-score`), buscar en repositorios abiertos (`search-open-repos`), importar MusicXML (`import-musicxml`) y descargar ejemplos de ficha (`descargar-ejemplos-ficha`) | mantener | — |
| Partituras: vista SVG o piano roll (`toggle-score-mode`), reproducción (`play-score-sample`, MIDI y Web Audio), voz resaltada | mantener | — |
| Revisión: Aprobar (`review-approve`) y Rechazar con motivo (`review-reject`, `data-form="reject"`) | mantener | — |
| Propuestas antiguas (sin `title` en las secciones), con su formato original (`hasStructuredSections`) | mantener | — |
| Fila de saltos «01 Objetivos · 02 Contenidos…» y subtítulos de bloque | eliminar (propuesto) | — |
| Números 01–05 de bloque | eliminar (propuesto) | — |
| Ramas por tema en `documentos.js` (20) y `audiciones.js` (12): Egipto y polifonía | cambiar | Datos de ficha, sin nombres de tema en el código |
| Cabecera del listado encima de la propuesta | ya eliminada (encargo 08) | — |

### 3.4 Material para el alumnado, proyección y exportación

| Actual | Estado |
|---|---|
| Modal «Material para el alumnado» (`studentMaterialModal`): secciones, ideas clave, partituras con «Observa», glosario verificado, esquemas, trabajos y «Para saber más» | mantener |
| Imprimir o guardar PDF (`print-student`), esperando a que terminen los renders (`_renderPromise`), en un iframe aislado | mantener |
| Copiar para Classroom (`copy-student`), descargar Markdown (`download-student`) y confirmación previa si hay requisitos pendientes | mantener |
| Proyectar (`open-presentation-run`): pestañas, anterior y siguiente, pantalla completa, teclado (← → Espacio Re Pág Av Pág Inicio Fin F Esc), descarga HTML y MD, imprimir | mantener |
| Anexo documental (`open-sources-run`, `download-sources`) | mantener |
| Pestañas de infografía de Egipto (`egypt-tab`) | cambiar: genérico por ficha |
| `print.css` (502 líneas, 213 `!important`) | cambiar: capa de impresión sin `!important` |

## 4. Diario y planificador (`vistas/diario.js`)

| Actual | Estado | Destino |
|---|---|---|
| Planificador semanal con anterior, Hoy, siguiente, ir a fecha (`planner-*`), modo semana o día (`set-planner-mode`), tarjetas de sesión con «Preparar sesión» y «Anotar clase» | mantener | Clases › Semana |
| Historial de registros, «Material de sesiones ordenado por fecha» | mantener | Clases › grupo › Historial |
| «Registrar clase impartida» (`data-form="record"`) | mantener | Desde Hoy (sesión) y Clases |
| «Feedback de la clase» (`data-form="feedback"`): qué funcionó, notas y progreso de unidad (`/api/records/{id}/progress`) | mantener | Anotar, desde Hoy |
| Abrir registro (`session-record`), ver en Finder (`reveal-record`, `reveal-diary`) | mantener | Clases |
| Proyectar desde una sesión del diario | mantener | — |
| Horario `.ics` (`download-calendar`) | mantener | Clases › Semana y Ajustes |
| Cabecera «ESPACIO DEL PROFESOR · Planificador y diario docente.» | eliminar (propuesto) | — |

## 5. Biblioteca (`vistas/biblioteca.js`)

| Actual | Estado |
|---|---|
| Pestañas Todas, Documentación, Mis materiales, Sin clasificar y Por revisar, con teclado (← → Inicio Fin) | mantener |
| Filtro por curso o materia y por periodo (`select-subject`, `select-period`), materia recordada en `localStorage['enjambre-subject']` | mantener (misma clave) |
| Búsqueda (`input`) y limpiar filtro | mantener |
| Añadir documentos (`add-source`, modal «Añadir a tu biblioteca», `/api/upload`), abrir carpeta (`reveal`) y revisar carpeta (`scan`, modal «Archivos de tu carpeta», `data-form="inbox"`) | mantener |
| Fila de fuente: tipo, título, autor, materia y estado (Preparada, Por revisar); abrir (`open-document`, vista previa y metadatos `data-form="metadata"`); autorizar (`data-form="authorize"`); excluir; eliminar | mantener |
| Selección múltiple (`toggle-doc-select`, `select-unclassified-docs`, `clear-selected-docs`) y «Clasificar como bibliografía» (`batch-classify-bibliography`) | mantener |
| Estados vacíos («Empieza por tus fuentes.», «No hay coincidencias.», «Todo al día.») | cambiar: una línea más acción |
| Tarjeta «Una biblioteca que sigue siendo tuya» | eliminar (propuesto) |
| Cabecera «BIBLIOTECA DE CONOCIMIENTO · Tus fuentes, en un solo lugar.» | eliminar (propuesto) |

## 6. Asistente (`vistas/asistente.js`), que pasa a «Preguntar a tus fuentes» en Biblioteca

| Actual | Estado |
|---|---|
| Formulario `ask`: materia, «Qué quieres preparar» (consulta documental o examen), número de preguntas del examen, pregunta o tema, fuentes que usar | mantener |
| Examen con solucionario aparte | mantener |
| Panel de contexto (materia, nº de fuentes preparadas, ir a la biblioteca) | cambiar: una línea |
| «Tus consultas» (`all-answers`) y consultas recientes | mantener |
| «Respuestas con referencias. Siempre bajo tu revisión.» | eliminar (propuesto) |
| Cabecera «ASISTENTE DOCUMENTAL · Piensa con tus fuentes.» | eliminar (propuesto) |

## 7. Ajustes (`vistas/ajustes.js`, `componentes/configuracion.js`, `componentes/eventos-centro.js`, `componentes/consentimiento.js`)

| Actual | Estado |
|---|---|
| Materias: crear y editar (`new-subject`, `edit-subject`, `data-form="subject"`) con color | mantener |
| Grupos: crear y editar (`new-group`, `edit-group`, `data-form="group"`) | mantener (accesible también desde Clases) |
| Horario y calendario: reglas, excepciones y `.ics` con avisos | mantener |
| Eventos del centro: listado y `.ics` completo o solo prioritarios | mantener |
| Carpeta de conocimiento: abrir en Finder y revisar archivos | mantener |
| Motor de IA: proveedor, modelo, embeddings, URL base, clave y clave de reserva (`/api/secrets/*`), borrar clave, confirmación de proveedor remoto (`/api/provider/confirm`, consentimiento) | mantener |
| Calidad de generación: últimas N ejecuciones (`data-form="run-stats"`, `/api/runs/stats`), errores por tipo | cambiar: panel de diagnóstico plegado |
| Cerrar Arkhé (`shutdown-dialog`, `shutdown`, `/api/shutdown`) y cerrar sesión en el servidor (`logout`) | mantener |
| Cabecera «MI ESPACIO · A tu manera.» | eliminar (propuesto) |

## 8. Armazón

| Actual | Estado |
|---|---|
| Barra lateral: logo, «ESPACIO DOCENTE», «Mi espacio / Biblioteca personal» con la «E», nota «A TU CRITERIO…» y «Biblioteca en tu equipo» | eliminar (propuesto), salvo logo y navegación |
| Pie «ARKHÉ · Fuentes propias. Criterio docente.» | eliminar (propuesto) |
| `<dialog id="dialog">` único con `confirmar()` y `modal()` | mantener |
| Toast `#toast` con `aria-live` | mantener |
| Diálogo de consentimiento de proveedor remoto | mantener |
| Página `/privacy` | mantener |
| `meta docente-token` y cabecera `X-Docente-Token` en todas las llamadas | mantener |
| Mermaid cargado desde `/assets/mermaid.min.js` | mantener |
| Tema: solo claro, `theme-color #f6f5f0` | cambiar: oscuro en el armazón y claro en los documentos (decisión 2) |

## 9. Contratos que no se tocan

- **API.** Las 60 rutas de `web/app.py` sin cambios, de `/api/state` a `/api/runs/stats`. Si el nuevo Hoy necesita algo más, irá en una ruta nueva o como campo añadido a `/api/planner` o `/api/state`.
- **Datos.** Tablas de SQLite (`generation_runs`, `session_records`, `groups`, `subjects`, `schedule_rules`, `calendar_exceptions`, `documents`…), `config/*.yaml`, `config/fichas/`, `data/fichas/` y `data/ejemplos/`. Sin migraciones.
- **Navegador.** `localStorage['enjambre-subject']`, única clave persistida.
- **Delegación.** Los nombres de `data-action` y `data-form` (90 acciones y 17 formularios registrados en `main.js`) se conservan, para no romper `tests/test_ui_actions.py`. Si alguno cambia de nombre, se cambia en el mismo commit que su test.
- **Tests y verificación.** `tests/ui_baseline/` y `scripts/check_ui_local.py`. Las referencias se regeneran vista a vista, con `arkhe-diferencias.md` actualizado.

## 10. Flujos críticos para los tests de humo

1. Abrir la app → Hoy muestra las sesiones del día → Preparar una sesión → «He entendido esto» → Generar → la propuesta aparece vinculada a esa sesión en Hoy.
2. Hoy → sesión con propuesta → Proyectar → navegar con el teclado → cerrar.
3. Hoy → Anotar una sesión terminada → guardar feedback → aparece en el historial del grupo.
4. Clases → grupo → propuesta → Material para el alumnado → Imprimir (el iframe contiene los SVG).
5. Biblioteca → añadir documento → autorizar → aparece como Preparada; Preguntar a tus fuentes → consulta en cola.
6. Ajustes → crear materia y grupo → aparecen en Clases.
7. Rutas antiguas `#propuestas`, `#diario` y `#asistente` llevan a su nuevo sitio.
