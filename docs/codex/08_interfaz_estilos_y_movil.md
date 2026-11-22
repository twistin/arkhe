# Encargo 08 · Interfaz: estilos que faltan, móvil y propuesta abierta

Lee `AGENTS.md` y cúmplelo durante todo el encargo. Es un encargo de interfaz: no toca prompts, esquemas de respuesta ni el contrato de citas.

Rutas: `web/` cuelga de `src/docente_ai/`; `vistas/` y `componentes/` cuelgan de `src/docente_ai/web/static/js/`; `static/css/` de `src/docente_ai/web/`. El resto (`scripts/`, `tests/`) es relativo a la raíz del repositorio.

## Contexto

Revisión de una propuesta real abierta en el navegador y de las referencias de `tests/ui_baseline/`:

- **Clases sin estilo.** De unas 565 clases que usan los módulos de `web/static/js/` e `index.html`, unas 186 no aparecen en ninguna regla de `static/css/`.
  - Algunas son solo ganchos de JS, pero muchas se ven: `spinner`, `initial-loading`, `job-tray`, `error-state`, `form-row`, `form-group`, `form-actions`, `form-error`, `form-footer`, `field-hint`, `field-note`, `settings-grid`, `setting-row`, `diary-entry`, `diary-list`, `review-actions`, `coverage-table`, `bibliography-card`, `table-wrapper`, `status-badge` y las `step-*`.
  - Según el historial de git, ninguna ha tenido nunca regla CSS. Los indicadores de carga, por ejemplo, no se ven.
- **Esquema documentado.** `componentes/documentos.js::visualHTML` y `componentes/material-alumnado.js` generan `.source-visual`, `.source-visual-{sequence|relationship|table}`, `.visual-canvas`, `.visual-node` y `.visual-caption`, ninguna con CSS. La etiqueta y el detalle de cada nodo salen pegados («Primer Barroco y TransiciónDominio de…») y el esquema se lee como un párrafo.
- **Móvil (≤650 px).**
  - `.sidebar` conserva `position: sticky; top: 0` de `static/css/base.css`, y `responsive.css` solo cambia la altura a `auto`.
  - El menú entero (marca, espacio, cuatro enlaces, nota y ajustes) ocupa unos 600 de los 844 px de alto: llena la primera pantalla y se queda pegado al hacer scroll, tapando el contenido.
  - Las referencias `tests/ui_baseline/movil-*.png` registran ese estado como correcto.
- **Enlace de salto.** `.skip` («Saltar al contenido») solo tiene regla en `print.css`, así que se ve siempre arriba a la izquierda.
- **Pie.** `.page-footer` no tiene CSS y se lee «ARKHÉFuentes propias. Criterio docente.»
- **Propuesta abierta** (`vistas/propuestas.js`, `componentes/documentos.js`):
  - Encima de la tarjeta se repite la cabecera del listado («TALLER DOCENTE», «De las fuentes a la clase.» y «Nueva propuesta»).
  - Ocho acciones en cuatro filas con tres estilos distintos. La papelera, solo icono, queda pegada a «Regenerar».
  - Eliminar usa el `confirm()` nativo del navegador, como otras cuatro acciones del JS.

## Tareas

1. **Auditoría reproducible.**
   - `scripts/auditar_clases_css.py` lista las clases que usan el JS e `index.html` (`class="…"`, `className`, `classList.add/toggle/remove`) y no aparecen en ningún selector de `static/style.css` ni de `static/css/`.
   - Los ganchos de JS sin estilo intencionado van en una constante del script, cada uno con su motivo en una línea.
   - Las clases dinámicas (`source-visual-${type}`, `priority-${…}`) se tratan como prefijo.
   - `tests/test_css_clases.py` falla si aparece una clase sin regla que no esté en esa lista.
2. **Estilos que faltan.** Añade la regla de cada clase visible de la auditoría en la hoja de su vista o en `components.css`. Usa los tokens de `tokens.css` (color, radio, espaciado, tipografía), sin valores sueltos. Orden:
   - estados: `spinner` (respetando `prefers-reduced-motion`), `initial-loading`, `job-tray`, `error-state`, `empty`, `status-badge`;
   - formularios: `form-*`, `field-hint`, `field-note`, `settings-grid`, `setting-row`, `input-small`;
   - tablas: `table-wrapper`, `table-container`, `coverage-table`, `analysis-table`, con desbordamiento horizontal en móvil;
   - el resto, vista por vista.
3. **Esquema documentado.**
   - `.visual-node`: la etiqueta en su propia línea y en negrita, y el detalle debajo.
   - `sequence`: pasos en fila con conector en escritorio y en columna en móvil.
   - `relationship`: rejilla de tarjetas.
   - `table`: dos columnas.
   - El mismo aspecto en la guía, en el material del alumnado (`material-alumnado.css`) y en impresión (`print.css`).
4. **Móvil (≤650 px).**
   - La barra lateral pasa a una barra superior compacta, de 64 px como máximo, con la marca y un botón «Menú» que despliega la navegación. Si prefieres navegación horizontal con iconos, justifícalo en el resumen.
   - `.workspace-label`, `.sidebar-note` y `.local-note` no aparecen en la barra; pueden ir dentro del menú desplegado.
   - El menú desplegado no se queda pegado al hacer scroll.
   - El botón lleva `aria-expanded` y `aria-controls`. El menú se cierra con Escape y al navegar, y el foco vuelve al botón.
   - Entre 650 y 900 px se mantiene el carril de 80 px actual.
5. **Enlace de salto.** Oculto visualmente hasta recibir el foco (patrón `clip-path`), y visible con contraste suficiente cuando lo recibe.
6. **Pie.** Separación entre «ARKHÉ» y el lema, y centrado en móvil.
7. **Propuesta abierta.**
   - Sin la cabecera del listado: solo «Volver a mis propuestas» y la tarjeta.
   - Una sola barra de acciones:
     - primarias: «Material para el alumnado» y «Proyectar»;
     - secundarias: «Guardar Markdown», «Copiar» y «Anexo documental»;
     - menú «Más»: «Ampliar», «Regenerar» y «Eliminar», este último separado y en color de peligro.
   - En móvil, solo las primarias y «Más».
   - Conserva los atributos `data-*` de las acciones, para no romper la delegación de `main.js` ni `tests/test_ui_actions.py`.
8. **Confirmaciones.** Añade a `componentes/dialogo.js` una función `confirmar({titulo, mensaje, accion, peligro})` que usa el `<dialog>` existente y devuelve una promesa. Sustituye con ella las cinco llamadas a `confirm()`.

## Tests

- `tests/test_css_clases.py` en verde, con la lista de ganchos justificada.
- Plantillas: `visualHTML` produce `.visual-node` con `strong` y `span`, y ambos tienen regla CSS.
- Acciones: eliminar una propuesta pasa por `confirmar`, y cancelar no llama a la API.
- Referencias visuales con `scripts/check_ui_local.py`:
  - Añade una vista de propuesta abierta con un esquema `sequence`, a partir de una propuesta sintética en `tests/fixtures/`, en escritorio y en móvil.
  - En móvil, añade una segunda captura después de hacer scroll, para que el menú pegado no pueda volver sin que falle una referencia.
  - Regenera con `--update-baseline` solo las referencias afectadas, después de revisarlas una por una. Documenta en `tests/ui_baseline/arkhe-diferencias.md` qué cambió en cada una y por qué, como en la revisión anterior.

## Entrega

- `uv run --locked pytest` en verde. Sin dependencias nuevas.
- Actualiza `README.md` (navegación en móvil) y `ARCHITECTURE.md` (auditoría de clases y su test).
- Resumen con las clases estilizadas, las que quedan como ganchos y las capturas regeneradas.
