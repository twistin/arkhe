# Encargo 09 · Historia: más fuentes, ejemplos musicales y avisos que se puedan seguir

Lee `AGENTS.md` y cúmplelo. Este encargo parte del 01 (reparación por parche) y del 03 (perfiles): usa los límites del perfil `historia`. No cambies el contrato de citas ni la regla de notación: un ejemplo sin partitura verificada se muestra como texto y nunca se crea notación.

Rutas: `agents/`, `generation/`, `rag/`, `teaching/`, `library/`, `web/` y `config.py` cuelgan de `src/docente_ai/`; `vistas/` y `componentes/` cuelgan de `src/docente_ai/web/static/js/`. El resto (`config/`, `eval/`, `scripts/`, `tests/`) es relativo a la raíz del repositorio.

## Contexto

Propuesta real «Barroco musical en la Francia de Luis XIV y Luis XV» (Historia da Música II, 5º GP, 60 min, generada con Gemini):

- Las 12 notas proceden de una sola obra (Bukofzer, *Music in the Baroque Era*, 1947). Falta Rameau, aunque el título incluye a Luis XV. Faltan también la obertura francesa, la *tragédie en musique* y la música religiosa de la Chapelle Royale.
- No hay ningún ejemplo musical, aunque la sección se titula «Contenidos y ejemplos» y el prompt pide de 2 a 5. Las tres actividades consisten en leer y debatir «fragmentos» y «apuntes» que la propuesta no incluye.
- Aparece el «Aviso de fundamentación» genérico aunque las cuatro secciones llevan citas, y el profesor no puede saber a qué se refiere.
- Hay calcos de traducción de la fuente inglesa: «lautenists», «laúd-homenajes» (*tombeaux*), «metros mesurados» (*vers mesurés*), «estilo en cascada» (*style brisé*) y «clavecin».
- La materia está en gallego y la propuesta salió en castellano.

Causas en el código:

1. **Alcance de la biblioteca.**
   - `rag/service.py::eligible` solo admite documentos vinculados a la materia o con `shared=1`. Las obras generales (antologías, historias generales, diccionarios) están vinculadas a Historia I, así que Historia II no las ve.
   - La UI no permite compartir. `vistas/biblioteca.js` ofrece un único `<select>` de materia, y `web/app.py` (`/api/documents/{id}/metadata`) convierte ese valor en `subjects=[subject]` e ignora `shared`.
   - Solo la CLI (`docente-ai library update ID --subject … --shared`) lo permite, y si después se guarda la ficha desde la UI se borran las materias adicionales.
2. **Sin diversidad por documento.** `rag/service.py::search` (con o sin `ranking.hybrid`) y `rag/planning.py::rerank` cortan por puntuación sin límite por documento. Un libro con mucha densidad léxica sobre el tema llena todos los huecos.
3. **Ejemplos.**
   - `agents/pedagogy.py::validate` fija un máximo de `music_requests`, pero no un mínimo, así que una respuesta sin ejemplos pasa sin aviso. El encargo 03 introduce mínimos por perfil, pero solo como aviso.
   - Las peticiones sin resolver se agrupan al final en un bloque de pendientes (`componentes/documentos.js`), lejos de la sección que ilustran.
4. **Aviso de fundamentación.**
   - `generation/render.py::enriquecer_run_respaldo_bibliografico` activa `aviso_fundamentacion` si cualquier sección carece de respaldo bibliográfico, y `documentos.js` muestra un texto fijo.
   - `is_bibliographic_origin` no cuenta los orígenes `sin_clasificar` ni `archivo local`, y `sin_clasificar` es el valor por defecto de la ficha. Un libro sin clasificar dispara el aviso aunque esté citado en todas las secciones.
5. **Lengua.** `SYSTEM` pide «Responde en el idioma del grupo», pero nada lo comprueba.

## Tareas

1. **Compartir obras y asignar varias materias desde la UI.**
   - En la ficha del documento: casilla «Compartido con todas las materias» y selección múltiple de materias.
   - `/api/documents/{id}/metadata` acepta `subjects: [str]` y `shared: bool`. Si llega solo `subject` (clientes antiguos), lo añade a las materias existentes en lugar de sustituirlas.
   - Acción por lotes «Compartir seleccionados» en la Biblioteca, junto a la de origen que ya existe (`/api/documents/batch-origin`).
   - Mantén el flujo actual: tras editar, el documento vuelve a pedir autorización (`update_document` pone `enabled=0`), y la UI lo dice.
2. **Diversidad por documento.**
   - En la selección final de pasajes que llega al prompt, y también en `search`, aplica un tope de pasajes por documento.
   - Por defecto, la mitad redondeada hacia arriba del total cuando hay candidatos de otros documentos dentro del umbral de distancia. Si no los hay, no se recorta.
   - El tope es configurable junto a los demás parámetros de recuperación de la generación y en su `config/*.example.yaml`.
   - Las métricas de cada ejecución registran cuántos documentos distintos aportan pasajes.
3. **Aviso de fuente única.**
   - Si todas las evidencias citadas proceden de un solo documento, añade a `warnings` (sin reparación): «Toda la propuesta se apoya en *{título}*».
   - Si hay documentos autorizados de otras materias sin compartir, el aviso lo dice y enlaza a la Biblioteca.
4. **Ejemplos musicales en Historia.**
   - Con perfil `historia` y cero `music_requests`, pide un parche solo de `music_requests` con el mecanismo del encargo 01 (`generation/repair.py`), una vez. Si vuelve vacío, o el número queda por debajo del mínimo del perfil, se registra el aviso.
   - Cabecera de «Contenidos y ejemplos»: el subtítulo deja de prometer ejemplos cuando no los hay, y el aviso aparece ahí, no solo en la lista general.
   - Una petición sin partitura verificada se muestra dentro de su sección como «Audición sugerida · sin partitura verificada», con obra, autor, movimiento o pasaje y qué escuchar (`description`). Sin enlaces a grabaciones concretas que no vengan de un catálogo existente.
   - El bloque final de pendientes queda solo para peticiones no ligadas a ninguna sección.
   - Bloque del perfil `historia` en el prompt: al menos una actividad trabaja sobre un ejemplo musical (audición comentada o lectura de partitura), y la secuencia termina con un cierre breve. Si ninguna actividad tiene en `claim_ids` una sección con `example_ids`, se registra un aviso.
5. **Aviso de fundamentación localizable.**
   - Cada sección sin respaldo bibliográfico muestra su etiqueta junto al título («Sin respaldo bibliográfico», «Inferencia de IA», «Solo notas del profesor»), a partir de `claim_synthesis_label`.
   - El aviso general enumera las secciones afectadas.
   - Si la causa es un documento citado con origen `sin_clasificar` o `archivo local`, el aviso lo nombra («*{título}* está sin clasificar en la Biblioteca: clasifícalo como Bibliografía o Fuente primaria») y enlaza a su ficha.
   - Cuando exista el panel de Trazabilidad del encargo 05, el detalle va allí y bajo el título queda una sola línea.
6. **Terminología y lengua.**
   - Bloque del perfil `historia`: los términos técnicos de época se dejan en su lengua original, en cursiva y con una glosa breve la primera vez (*tombeau*, *style brisé*, *vers mesurés*, *agréments*, *notes inégales*), en vez de traducirlos palabra por palabra. Instrumentos, géneros y oficios van en la lengua del grupo (clavecín, laudistas).
   - Comprobación determinista tras generar, con una lista corta de términos ingleses frecuentes en fuentes musicológicas (lutenists, clavecinists, harpsichord…). Si alguno aparece en secciones, resúmenes, puntos clave o plan, se registra un aviso con los términos. Excluye los que también se usan en castellano o gallego (ballet, suite, consort). No pide reparación.
   - Comprobación de lengua: si el grupo tiene `language` (`gl` o `es`), un detector por frecuencia de palabras funcionales, sin dependencias, avisa cuando el texto de las secciones parece de la otra lengua. No pide reparación.
7. **Evaluación.**
   - `scripts/run_eval.py::CASE_SOURCES` admite una lista de textos por caso, y cada uno se importa como documento aparte.
   - Nuevo caso `eval/casos/07_barroco_frances.yaml`: Historia II, 5º GP, 60 min, tema y criterios en gallego. Tres fuentes sintéticas: una larga y densa sobre Lully y el clavecín, una sobre Rameau y la *Querelle des Bouffons* y una sobre el *grand motet*.
   - La rúbrica comprueba que se citan al menos dos documentos, que Rameau tiene sección propia y que hay al menos dos ejemplos musicales.

## Tests

- Biblioteca:
  - El endpoint guarda `subjects` múltiples y `shared`.
  - Una petición con solo `subject` conserva las demás materias.
  - El lote comparte los documentos seleccionados.
- Diversidad:
  - Con un documento de diez pasajes muy cercanos y otro de tres algo más lejanos dentro del umbral, el resultado incluye pasajes de ambos.
  - Con un solo documento no se recorta.
- Fuente única: el aviso se emite y nombra el título, y no aparece con dos documentos citados.
- Ejemplos:
  - Una propuesta `historia` sin `music_requests` provoca un único parche con un generador falso.
  - Si el parche devuelve dos peticiones, no hay aviso; si vuelve vacío, sí.
  - Una petición sin resolver se renderiza dentro de su sección con la etiqueta «Audición sugerida».
- Fundamentación: con evidencia de origen `sin_clasificar`, el aviso nombra el documento y la sección; con `bibliografia`, no hay aviso.
- Lengua y términos:
  - Detección de términos ingleses y de lengua con textos de ejemplo, sin falsos positivos con «ballet de cour» ni «suite».
  - Un grupo sin `language` no genera aviso.
- Compatibilidad: las propuestas antiguas se abren igual, y `test_pedagogy.py`, `test_rag.py`, `test_retrieval_quality.py` y `test_library.py` siguen en verde.

## Entrega

- `uv run --locked pytest` en verde y `--offline` de la evaluación sin errores. Sin dependencias nuevas.
- Actualiza `README.md` (cómo compartir obras entre materias y qué significa cada aviso) y `ARCHITECTURE.md` (tope por documento, avisos nuevos y `PROMPT_VERSION` si cambia el bloque de `historia`).
- Resumen con el texto final de los avisos y del bloque de terminología, para que el profesor lo revise.
