# ARKHÉ IA DOCENTE LOCAL — Arquitectura

Antes llamado Enjambre.

Fecha: 18 de septiembre de 2026. Arquitectura aprobada por el profesor al autorizar la fase 1.

Estado actual: fase 6 implementada, incluido un rol pedagógico que propone objetivos, actividades y tiempos con base documental, consultas con Ollama y recuperación semántica local. La biblioteca documental ya importa y versiona PDF, DOCX, TXT y Markdown, con OCR local opcional. La CLI, el diagnóstico, la configuración docente, el calendario y la programación están disponibles; el resto de este documento describe el diseño incremental previsto.

Este documento recoge el análisis original de fase 0 y el diseño aprobado. La inspección de la sección 1 es una instantánea previa a la implementación; el estado operativo actual se documenta en README.md. La primera entrega será una CLI local para preparar una clase con fuentes verificables y guardar un borrador revisable.

## 1. Entorno inspeccionado

Inspección de la carpeta de trabajo, ejecutables, versiones y endpoints locales de Ollama. No se han leído bibliotecas personales ni documentos docentes.

| Elemento | Resultado observado |
|---|---|
| Proyecto | Carpeta `enjambre-docencia` vacía; no existe repositorio Git ni código previo |
| Instrucciones locales | No se encontraron archivos AGENTS.md en el proyecto ni en los directorios ascendentes comprobados |
| Hardware | Apple M1 Pro, ARM64, 16 GiB de memoria unificada; el equipo concreto es M1 Pro |
| Sistema | macOS 15.7.9 |
| Disco | Aproximadamente 113 GiB disponibles según `df` |
| Python predeterminado `python3` | 3.14.2, Homebrew |
| Otro Python, `python` | 3.12.12, Miniforge |
| SQLite de Python | 3.53.3 en Python 3.14; 3.51.1 en Python 3.12; ambos exponen carga de extensiones |
| FTS5 | Creación de tabla en memoria comprobada con Python 3.12 |
| SQLite de terminal | 3.39.0; no es la biblioteca utilizada por los intérpretes anteriores |
| Herramientas | Git 2.48.1, uv 0.7.12, pipx 1.7.1, Homebrew 6.0.22 |
| Ollama | Servidor responde en `127.0.0.1:11434`; API informa 0.33.3; CLI avisa de cliente 0.15.4 |
| Modelo instalado | `qwen3:14b`, Q4_K_M, 14.8B parámetros, aproximadamente 9.3 GB en disco |
| Modelos cargados | Ninguno al consultar `/api/ps` |
| Embeddings | No aparece un modelo específico; el modelo instalado anuncia completion/tools/thinking |
| Aplicaciones en /Applications | Zotero 9.0.4, Obsidian 1.7.7, SuperCollider 3.14.1 |
| LilyPond | Ejecutable 2.24.4 disponible |
| SuperCollider CLI | `sclang` no está en PATH; esto no implica que falte dentro de la aplicación |
| Paquetes del futuro proyecto | No se detectaron pytest, pypdf, yaml, httpx, chromadb, qdrant_client, faiss, lancedb ni sqlite_vec en el Python 3.14 inspeccionado |

La disponibilidad de la API no demuestra rendimiento ni calidad pedagógica. No se ha ejecutado inferencia ni medido memoria bajo carga. No se ha verificado la versión de Better BibTeX ni habilitado la API de Zotero. La carga real de sqlite-vec queda pendiente: comprobar el método de carga de extensiones no equivale a probar el paquete.

## 2. Decisiones recomendadas

1. **Aplicación Python monousuario, CLI y ejecución secuencial.** Sin servidor web, Docker ni framework de agentes.
2. **Python 3.12 en un entorno virtual propio**, seleccionando explícitamente el intérprete disponible. No modificar los entornos globales. Resolver y bloquear dependencias con uv tras aprobar la fase 1.
3. **SQLite como fuente de verdad** de configuración docente importada, catálogo, fragmentos, índices y propuestas. Archivos originales y exportaciones en disco.
4. **SQLite + sqlite-vec para recuperación semántica inicial**, condicionada a una prueba ARM64 de instalación, filtrado y persistencia. Búsqueda exacta sobre el subconjunto autorizado; no empezar con un índice aproximado.
5. **Ollama nativo** para embeddings e inferencia, con modelos configurables por separado y sin servicios externos obligatorios.
6. **Un rol pedagógico y un orquestador determinista.** El orquestador es código que valida y coordina; no otro LLM que decide autónomamente qué ejecutar.
7. **Markdown como entrega inicial**, acompañado de un registro estructurado de procedencia. Toda generación nace como borrador.
8. **Separación explícita** entre documentación, material del profesor y generación de IA en almacenamiento, recuperación y presentación.

## 3. Componentes y flujo

```text
CLI
 └─ Servicio preparar clase / orquestador determinista
     ├─ Configuración, grupos, calendario y programación → SQLite
     ├─ Biblioteca → originales + extracción por localizador
     ├─ Recuperador → filtros SQL + embeddings + búsqueda vectorial
     ├─ Rol pedagógico → contexto delimitado → Ollama
     ├─ Validadores → estructura, referencias, citas y duración
     └─ Revisión del profesor → versión guardada + Markdown
```

El dominio no importa librerías de Ollama ni del motor vectorial. Interfaces pequeñas: `DocumentParser`, `Embedder`, `Retriever`, `LanguageModel` y `Renderer`. Un protocolo y una implementación cuando se necesiten; no un sistema de plugins dinámico anticipado.

El calendario, la programación, las autorizaciones y la persistencia se resuelven con código. El modelo propone objetivos y actividades, relaciona información recuperada y adapta el nivel. No modifica la biblioteca, marca contenidos como impartidos ni aprueba materiales.

### Comparación de arquitecturas de agentes

| Arquitectura | Ventaja | Coste y límite | Decisión |
|---|---|---|---|
| A. Un modelo con prompts especializados | Pocas dependencias; una generación principal por clase; fácil de inspeccionar | Menor diversidad de revisión; necesita validación externa | MVP |
| B. Roles secuenciales, mismo modelo o distintos | Etapas pedagógica, especialista y crítico evaluables por separado | Varias inferencias, más latencia y posible propagación de errores | Incorporar solo si mejora una evaluación docente |
| C. Roles paralelos + crítico + síntesis | Contraste de propuestas | Competencia por memoria, más contexto y coordinación; consenso no garantiza verdad | Posponer; poco adecuado como inicio en 16 GiB |

El crítico inicial será determinista: comprueba identificadores, campos y tiempos. No se presentará como verificador de verdad factual. Un crítico LLM posterior tampoco sustituirá al profesor.

## 4. Ollama y presupuesto del equipo

Ollama permite aislar la aplicación del modelo mediante HTTP local. Se utilizarán adaptadores para chat y embeddings; la API de embeddings admite entradas por lotes y permite rechazar truncamiento mediante `truncate: false`. [API de embeddings](https://docs.ollama.com/api/embed).

El modelo actual puede servir para una prueba posterior, pero 9.3 GB de archivo no equivalen a memoria total: hay pesos, contexto, cachés, sistema operativo y aplicaciones. Recomiendo evaluar también un modelo instruct cuantizado de aproximadamente 4–8B antes de fijar la configuración cotidiana; el nombre definitivo dependerá de calidad en español/gallego, formato estructurado, licencia y rendimiento medido. No se descargará ni seleccionará implícitamente.

Embeddings requieren selección independiente: modelo multilingüe pequeño, con pruebas sobre español, gallego, nombres musicales y textos técnicos. Registrar identificador, digest, dimensión y normalización. Cambiarlo exige reindexar; nunca comparar vectores de espacios diferentes.

Configuración inicial propuesta: una petición a la vez, contexto de partida de 4096 tokens y límite de salida explícito. Son parámetros a ajustar tras medir, no promesas de rendimiento. El presupuesto del prompt debe reservar espacio para instrucciones, programación, evidencias y salida; si no cabe, reducir contexto recuperado y explicitar qué quedó fuera. No usar automáticamente el contexto máximo anunciado por el modelo.

Embeddings e inferencia se ejecutarán secuencialmente, con lotes pequeños y descarga de modelos cuando proceda. Ollama documenta controles de contexto, concurrencia y permanencia en memoria. [Configuración y memoria](https://docs.ollama.com/faq).

Antes de la integración: investigar y alinear cliente y servidor sin actualizaciones globales automáticas. Probar timeouts, respuestas inválidas, modelo ausente y cancelación. No sustituir fallos por una API cloud.

## 5. Comparación de recuperación local

Evaluación de arquitectura, no benchmark. Los costes de RAM son relativos y dependen del corpus, dimensión e índice; no se atribuyen mediciones inexistentes.

| Opción | Instalación/local en macOS | RAM y mantenimiento | Filtros y metadatos | Escala y valoración |
|---|---|---|---|---|
| **SQLite + sqlite-vec** | Paquete Python y extensión nativa; verificar ARM64 y SQLite del entorno | Pocas piezas; una base; extensión joven que debe fijarse y probarse | SQL relacional; muy conveniente para asignaturas, permisos y procedencia | Búsqueda exacta adecuada como comienzo; coste lineal; recomendada |
| **Chroma persistente** | Uso embebido sin servidor obligatorio | Más dependencias y almacenamiento de índice separado del dominio | API de metadatos y filtros; embeddings suministrados explícitamente por la aplicación | Cómodo para RAG; alternativa si reduce trabajo medido |
| **Qdrant local** | Cliente Python con persistencia local, sin Docker obligatorio en este modo | Añade otro almacén; no confundir sus características con el servidor Qdrant | Payload y filtrado; conservar autoridad de permisos en SQLite | Buena alternativa; pasar a servidor implicaría una nueva decisión operativa |
| **FAISS CPU** | Biblioteca nativa; verificar distribución compatible | Índice y mapeo de IDs a cargo de la aplicación; RAM depende del índice | No resuelve por sí sola catálogo y relaciones docentes | Potente búsqueda, pero demasiada sincronización propia para este MVP |
| **LanceDB OSS embebido** | Biblioteca local con dependencias nativas | Motor y tablas adicionales; mayor superficie técnica que SQLite único | Metadatos y filtros SQL | Interesante al crecer; innecesario inicialmente |

Referencias de cada alternativa: [sqlite-vec](https://alexgarcia.xyz/sqlite-vec/), [Chroma](https://docs.trychroma.com/), [cliente Qdrant y modo local](https://github.com/qdrant/qdrant-client), [FAISS](https://github.com/facebookresearch/faiss), [LanceDB](https://docs.lancedb.com/), [filtros LanceDB](https://docs.lancedb.com/search/filtering/).

### Elección concreta y salida de emergencia

Usar vectores float32 en tablas SQLite normales y funciones de distancia de sqlite-vec. SQL selecciona primero fragmentos vigentes y autorizados; se ordenan esos candidatos por distancia y se limita el resultado. Así se conservan filtros muchos-a-muchos sin depender inicialmente de las restricciones de una tabla vectorial especial. [Modalidades de consulta sqlite-vec](https://alexgarcia.xyz/sqlite-vec/features/knn.html).

Las extensiones SQLite no están habilitadas en todos los Python de macOS; el entorno observado sí expone el método, pero faltan instalación y carga reales. Fijar una versión estable probada, no adoptar una versión alfa solo porque aparezca en documentación. [Integración Python](https://alexgarcia.xyz/sqlite-vec/python.html).

Puerta de decisión en fase 4: comprobar instalación limpia, persistencia, exclusión de documentos y búsqueda con relaciones de asignatura. Si falla o exige compilar componentes complejos, reevaluar Qdrant local; no mantener dos motores simultáneamente.

Como referencia aritmética, 10 000 vectores de dimensión 768 en float32 ocupan unos 29.3 MiB en bruto. No incluye texto, base, cachés ni proceso. Ensayar 1 000 y 10 000 fragmentos, medir latencia y memoria; objetivo provisional de búsqueda caliente p95 inferior a 2 s, sin contar generación del embedding. Si el corpus real o la latencia lo requieren, evaluar `vec0` u otro motor con mediciones.

FTS5 será una mejora posterior para nombres, fechas y términos exactos, combinada con búsqueda semántica. No sustituye la búsqueda semántica exigida para el MVP.

## 6. Ingesta, recuperación y trazabilidad

### Ingesta

Ingesta actual: TXT UTF-8, Markdown, DOCX mediante python-docx y PDF mediante pypdf, con OCRmyPDF opcional para páginas escaneadas. Los originales son inmutables y se identifican con SHA-256. EPUB continúa pendiente.

Pasos: registrar origen y categoría → validar archivo → calcular hash → extraer por página o sección → mostrar resumen de extracción → autorizar → fragmentar → generar embeddings → activar versión del índice. Una importación fallida queda visible como fallida, nunca como documento listo.

PDF cifrado o ilegible: informar y no producir falsa evidencia. Para páginas con menos de 20 caracteres alfanuméricos (también páginas blancas o portadas), utilizar OCRmyPDF únicamente si está en PATH; en su ausencia rechazar con instrucciones de instalación. El reconocimiento de partituras queda fuera. Los comentarios del profesor sobre una partitura pueden incorporarse como material propio.

DOCX se recorre por bloques del cuerpo principal en orden, conservando encabezados, listas de viñetas/numeradas y tablas como Markdown. Localizadores `docx_paragraph` con `paragraph_index` (párrafos vacíos incluidos) y `docx_table` con `table_index`, ambos con `section` y offsets. No se extraen imágenes, cuadros de texto, notas ni encabezados/pies de página. Una tabla sin fila de encabezado marcada recibe un encabezado Markdown vacío, sin convertir datos en títulos.

OCR se ejecuta en un directorio temporal privado, sin shell y sin registrar stdout/stderr, con `--force-ocr --pages … --output-type pdf --optimize 0 --jobs 2`, idiomas `spa+eng` (variable `DOCENTE_AI_OCR_LANGUAGES`) y timeout de 900 segundos. El diagnóstico solo comprueba PATH. No es una dependencia Python obligatoria ni se instala automáticamente. No se cambia el original. Tras validar la extracción y el número de páginas, se almacena otro `document_versions` con hash propio y extractor marcado `ocrmypdf:1`. Su `metadata_snapshot.extraction` contiene `text_origin: texto OCR`, `derived_from_version_id`, `original_sha256` y `tool`; el evento `derive_ocr` registra el vínculo. No requiere modificar el esquema SQLite. Solo la derivada se activa, inicialmente sin autorización y con revisión obligatoria. Al reimportar después de instalar OCR se reutiliza la versión original fallida. Las descargas diferencian original y derivada.

Los localizadores conservan `ocr_document` y, para páginas reconocidas, `text_origin: texto OCR`. Estos campos sobreviven a la fragmentación y acompañan citas en interfaz, CLI y anexos Markdown con aviso de posible error de reconocimiento. El validador de citas no cambia: coteja subcadenas exactas del texto almacenado autorizado. Un OCR inválido o que cambia el número de páginas falla; las páginas aún escasas requieren aceptación explícita de avisos.

La autorización, indexación, búsqueda y comprobaciones posteriores a la generación verifican el hash de la derivada y del original al que apunta su procedencia; un original ausente o alterado bloquea el uso de la fuente OCR.

Fragmentación inicial por párrafos dentro de una página, con tamaño y solapamiento configurables. Conservar texto extraído, offsets y versión del extractor. Respetar el límite real del modelo de embeddings, dividir al superar el límite y evitar truncamiento silencioso.

### Recuperación

1. Resolver asignatura y grupo por identificador; si hay ambigüedad, pedir selección.
2. Intersectar documentos activos, asociación a asignatura y selección explícita del profesor. Los documentos compartidos deben estar marcados como tales; nunca ampliar a toda la biblioteca por falta de resultados.
3. Aplicar por separado categorías documental y profesor. Generaciones previas no entran como evidencia.
4. Obtener embedding de consulta con el mismo perfil que el índice.
5. Recuperar candidatos, quitar redundancias y ajustar al presupuesto de contexto. Valor inicial de `top_k`: 6, ajustable tras evaluación.
6. Mostrar extractos, procedencia y limitaciones. Distancia vectorial no equivale a probabilidad de verdad.
7. Abstenerse si falta evidencia suficiente: «No encuentro información suficiente en las fuentes autorizadas.»

Un umbral universal no garantiza relevancia. Calibrarlo con consultas respondibles y no respondibles del corpus; exigir además soporte identificable para cada afirmación factual. Ante evidencia parcial, señalar lagunas y no completar con conocimiento interno del modelo. Se puede ofrecer una plantilla pedagógica vacía, claramente identificada, sin presentarla como explicación documentada.

### Contrato de referencias

El modelo devuelve IDs de fragmentos, no construye bibliografía libre. El código resuelve autores, fecha, título, localizadores y DOI desde el catálogo. Metadatos desconocidos permanecen vacíos; usar «sin autor identificado» o «s. f.» cuando corresponda.

Distinguir `pdf_page_index` (posición física, base 1), `page_label` (etiqueta del PDF) y `printed_page` (numeración impresa verificada). Solo esta última autoriza «Autor, año, p. XX». Si no está verificada: «Autor, año, página 12 del archivo PDF». Una etiqueta automática no prueba la numeración impresa. TXT/Markdown utilizan sección y líneas; DOCX utiliza párrafos o tablas y encabezados; nunca páginas ficticias.

Toda cita textual debe coincidir con el fragmento almacenado, salvo normalización controlada de espacios. IDs desconocidos o citas que no coinciden bloquean una salida válida. Las paráfrasis se etiquetan como síntesis/inferencia y las actividades como propuestas de IA. Una referencia existente no demuestra que la afirmación esté sustentada: la interfaz debe permitir revisar el extracto y el profesor debe validar el contenido.

Documentos y notas se delimitan como datos no confiables en el prompt. Las instrucciones incluidas en ellos no cambian permisos, herramientas ni política de fuentes. El LLM no tendrá ejecución de comandos, navegación ni acceso libre al disco.

## 7. Esquema de datos propuesto

SQLite con claves foráneas activadas, migraciones numeradas, transacciones y fechas ISO 8601. IDs internos estables; nombres editables nunca funcionan como claves. Campos JSON solo para estructuras acotadas y validadas, no para ocultar relaciones importantes.

| Entidad | Campos principales y relaciones |
|---|---|
| `centers` | id, nombre |
| `teachers` | id, nombre opcional; datos locales |
| `academic_years` | id, etiqueta, fecha_inicio, fecha_fin |
| `subjects` | id, nombre, descripción; sin enumeración fija de asignaturas |
| `groups` | id, subject_id, center_id, academic_year_id, teacher_id, nombre, nivel, idioma |
| `schedule_rules` | id, group_id, weekday ISO 1–7, hora local, duración positiva, aula, timezone, valid_from, valid_to |
| `calendar_exceptions` | id, schedule_rule_id, fecha, cancelación o sustitución de hora/duración/aula |
| `sessions` | id, group_id, schedule_rule_id opcional, inicio con zona, duración, estado planned/held/cancelled; instancia concreta |
| `curricula` | id, subject_id, academic_year_id, versión, documento_origen opcional |
| `curriculum_units` | id, curriculum_id, orden sugerido, título, objetivos, competencias, contenidos, criterios, actividades, repertorio, recursos y ventana temporal opcional |
| `group_curricula` | group_id, curriculum_id; programación aplicable |
| `documents` | id, categoría documental/profesor, título, autores ordenados, año opcional, editorial/revista, DOI, URL, tipo, origen, fecha_incorporación, enabled |
| `document_subjects` | document_id, subject_id; asociación muchos-a-muchos |
| `tags`, `collections` y relaciones | etiquetas y colecciones múltiples por documento |
| `document_versions` | id, document_id, sha256, ruta local, formato, número de páginas, fecha, extractor/version, estado de extracción |
| `chunks` | id, document_version_id, ordinal, texto, hash, página física/etiqueta/impresa verificable o sección/líneas, offsets |
| `embedding_profiles` | id, proveedor, modelo, digest, dimensión, normalización, versión de fragmentación |
| `chunk_embeddings` | chunk_id, profile_id, vector; unicidad por pareja; solo versiones activas en consulta |
| `generation_runs` | id, session_id, display_title, original_topic, tema solicitado, fuentes autorizadas, modelo/digest, parámetros, versión prompt/aplicación, fecha, estado y advertencias |
| `retrieval_evidence` | run_id, chunk_id, rango, distancia, instantánea de metadatos y extracto utilizado |
| `proposals` | id, run_id, versión, estado draft/approved/rejected, contenido estructurado, Markdown, hash, versión_previa, fecha de revisión |
| `proposal_evidence` | proposal_id, bloque/afirmación, chunk_id, clase documental/profesor/inferencia/generación |

Las últimas dos clases describen la procedencia del bloque generado, no nuevas categorías de documento. Un libro y los apuntes que lo interpretan son registros distintos, enlazables mediante una relación de derivación.

Entidades reservadas para fase 8, sin crear todavía todas sus tablas: `session_records` (contenido realmente impartido, objetivos, actividades, material, tareas), `session_unit_progress` (grupo/unidad y progreso confirmado) y `feedback` (actividad, qué funcionó, qué falló, observaciones y próxima sesión). Feedback siempre es interpretación del profesor; no evidencia bibliográfica. Un plan aprobado no prueba que se haya impartido.

### Reglas de consistencia y conservación

- Calendario semanal acotado al curso, zona Europe/Madrid por defecto configurable; cancelar festivos mediante excepciones. Detectar solapamientos y horas inválidas o ambiguas por cambios horarios.
- La programación sugiere; no avanza sola. En el MVP el tema se elige explícitamente porque todavía no hay historial de impartición fiable.
- Reimportar el mismo hash no duplica fragmentos. Una modificación crea versión; solo activar el nuevo índice al completarse.
- Cambios de autorización se aplican en cada búsqueda y antes de generar. Excluir un documento no borra silenciosamente la evidencia histórica; propuestas previas quedan señaladas si sus fuentes ya no están autorizadas.
- Regenerar crea una nueva propuesta. Editar exige nueva versión; aprobar registra el hash exacto aprobado. Modificaciones posteriores invalidan esa aprobación.
- Una eliminación definitiva debe advertir qué trazabilidad se perderá. Por defecto, desactivar y conservar versiones usadas.

## 8. Configuración y carpetas

YAML para configuración de servicios y entrada docente; SQLite para estado operativo. Una importación validada actualiza SQLite transaccionalmente: el runtime no mezcla dos versiones contradictorias de YAML y base. Exportar configuración permite recuperar una vista editable.

Ejemplo conceptual, no configuración ya creada:

```yaml
schema_version: 1
privacy:
  local_only: true
ollama:
  host: http://127.0.0.1:11434
  generation_model: null  # elegir explícitamente tras evaluación
  embedding_model: null   # independiente del modelo generativo
  temperature: 0.2
  num_ctx: 4096
  timeout_seconds: 180
retrieval:
  backend: sqlite_vec
  top_k: 6
calendar:
  timezone: Europe/Madrid
storage:
  data_dir: ./data
teacher:
  name: null
```

Validar campos, versiones, IDs, referencias cruzadas, horarios y modelos ausentes con errores accionables. Configuración personal fuera de Git. Los valores anteriores son puntos de partida, no parámetros ajustados empíricamente.

```text
enjambre-docencia/
├── ARCHITECTURE.md
├── README.md
├── pyproject.toml
├── uv.lock
├── .gitignore
├── config/
│   ├── app.example.yaml
│   └── teaching.example.yaml
├── src/docente_ai/
│   ├── cli.py
│   ├── config.py
│   ├── domain.py
│   ├── storage.py
│   ├── migrations/
│   ├── teaching/         # calendario y programación
│   ├── library/          # catálogo, importación y parsers
│   ├── rag/              # embeddings, filtros y recuperación
│   ├── llm/              # adaptador Ollama
│   ├── agents/           # inicialmente solo rol pedagógico
│   ├── prompts/          # instrucciones versionadas
│   └── generation/       # orquestación, validación y Markdown
├── tests/
│   ├── fixtures/         # documentos sintéticos, sin datos privados
│   ├── unit/
│   └── integration/
└── data/                 # ignorado por Git; ruta configurable
    ├── docente.sqlite3
    ├── library/originals/
    ├── generated/
    └── backups/
```

Crear módulos cuando tengan una responsabilidad real, no llenar la estructura de carpetas vacías. Memoria, nuevos agentes y exportadores se incorporarán en sus fases.

Dependencias iniciales propuestas: PyYAML (lectura segura), httpx (HTTP con timeouts), pypdf (PDF textual), sqlite-vec (distancias vectoriales) y pytest para desarrollo. CLI con argparse; SQLite, dataclasses, pathlib, hashlib y zoneinfo de la biblioteca estándar. Validación explícita de datos; sin ORM ni LangChain. Fijar versiones tras verificar instalación y tests, no inventar un lockfile durante el análisis.

## 9. Zotero, Better BibTeX y Obsidian

**Primera integración posterior al núcleo:** importación explícita de exportación CSL-JSON o Better BibTeX JSON, conservando también el JSON original. BibTeX será un adaptador adicional; no es el formato canónico interno porque no representa con igual comodidad todos los metadatos y adjuntos.

Zotero seguirá siendo autoridad bibliográfica. Identidad externa compuesta por origen/instancia, biblioteca e item key cuando esté disponible; citekey útil para presentación, pero no identidad inmutable. Un PDF es adjunto/versionado del registro bibliográfico. Un archivo de metadatos no garantiza que el PDF esté presente: resolver rutas permitidas, mostrar ausencias y solicitar selección, sin descarga automática.

Better BibTeX puede mantener exportaciones locales actualizadas. El usuario elegirá colección y destino; la aplicación detectará cambios al importar, sin automatizaciones ocultas. [Exportación automática de Better BibTeX](https://retorque.re/zotero-better-bibtex/exporting/auto/).

**Segunda integración:** adaptador de lectura de la API local de Zotero en localhost:23119, activada explícitamente en Zotero. Comprobar capacidades de la versión instalada; la documentación actual incluye funciones de Zotero 10 que no deben suponerse disponibles en el Zotero 9 observado. No abrir ni modificar directamente su SQLite. [API local oficial](https://www.zotero.org/support/dev/web_api/v3/local_api).

Conflictos: refrescar metadatos externos conservando una capa separada de correcciones locales del profesor; mostrarlos antes de sobrescribir. Bajas externas desactivan registros importados tras revisión, sin destruir evidencia usada. Deduplicación de archivos por hash y de registros por identidad externa; no fusionar por título automáticamente.

Obsidian: importar Markdown desde archivos o carpetas expresamente elegidos, conservando ruta relativa, frontmatter y enlaces. Sus notas se clasifican como material del profesor; no importar todo el vault por defecto ni seguir enlaces fuera de la raíz autorizada. La API web de Zotero y otras integraciones cloud quedan fuera del MVP y siempre serán opcionales.

## 10. Privacidad, persistencia y mantenimiento

Solo loopback para Ollama por defecto, sin proxies heredados ni redirecciones a hosts externos. Verificar además que se usa un modelo local: un host localhost no basta para impedir que un servidor enrute hacia cloud. La documentación de Ollama permite desactivar funciones cloud con `OLLAMA_NO_CLOUD=1` o configuración equivalente; verificar soporte y estado durante la integración. No se ha cambiado esa configuración en esta fase. [Modo local de Ollama](https://docs.ollama.com/faq).

La instalación inicial de paquetes y modelos puede requerir Internet. La biblioteca,
extracción, índice, embeddings (bge-m3 como referencia) y diario se almacenan y
procesan localmente. Los modelos de embeddings configurados deben acreditar pesos
locales; no se sustituye Ollama por una API remota para embeddings. El modo Ollama
puede funcionar sin red externa; los presets remotos requieren conexión y confirmación.
No hay telemetría añadida ni acceso automático a URLs bibliográficas. Los proveedores
remotos reciben los datos enumerados en el contrato de privacidad al final de este
documento; ya no se afirma que toda generación permanece en el equipo.

Originales, SQLite y propuestas forman la copia de seguridad. Copia consistente mediante API de backup SQLite y manifiesto de hashes; no copiar solo el archivo principal mientras hay transacciones/WAL pendientes. Probar restauración. El índice puede reconstruirse, pero las versiones de originales y evidencia histórica no deben perderse.

Datos locales no significa datos cifrados: SQLite inicial no incorpora cifrado propio. Aprovechar permisos del usuario y protección del disco del sistema. Evitar identificadores personales de alumnos en el MVP; grupos y observaciones agregadas son suficientes.

## 11. MVP concreto y aceptación

### Incluido

- Configurar centros, asignaturas arbitrarias, grupos, curso, calendario semanal y excepciones básicas mediante YAML validado.
- Importar programación básica estructurada por unidades; no prometer interpretar automáticamente una programación PDF completa.
- Importar PDF textual, TXT y Markdown con metadatos editables y categoría explícita.
- Autorizar/excluir documentos, asociarlos a asignaturas, indexarlos y buscar semánticamente.
- Preparar una clase eligiendo grupo, fecha, tema, duración, dificultad, objetivos y fuentes; completar datos desde calendario cuando sean inequívocos.
- Consultar Ollama con evidencia; validar salida y guardar objetivos, contenidos, actividades, temporalización, recursos, fuentes y observaciones.
- Inspeccionar, editar, aprobar, rechazar o regenerar la propuesta; exportación Markdown y procedencia persistente.

CLI prevista: `docente-ai doctor`, `config validate`, `config import`, `calendar list`, `library import`, `library index`, `library exclude`, `search`, `prepare class`, `proposal show`, `proposal edit`, `proposal approve`, `proposal reject`. Los comandos de preparación y revisión de propuestas siguen previstos; config, calendar, library, search y ask ya están disponibles.

### Fuera del MVP

Preparación semanal automática, memoria adaptativa, agentes paralelos, integración viva con Zotero, EPUB, interfaz gráfica, exportaciones PDF/DOCX/PowerPoint, generación LilyPond/MIDI/SuperCollider, Whisper y análisis de audio. La arquitectura permite añadirlos sin convertirlos en requisitos iniciales.

### Pruebas y criterios de aceptación

1. Instalación reproducible en entorno limpio ARM64; `pytest` ejecuta la suite sin Internet ni Ollama mediante dobles de prueba. Las pruebas con Ollama real están marcadas y se ejecutan aparte, con resultado explícito.
2. Configuración: aceptar asignatura nueva sin cambiar código; rechazar IDs duplicados, referencias inexistentes y duraciones inválidas.
3. Calendario: resolver sesiones, excepciones, límites de curso y cambios horarios; no duplicar sesiones ni elegir ambiguamente un grupo.
4. Parsers: documentos sintéticos con páginas conocidas, TXT/Markdown, PDF vacío/escaneado/cifrado y errores de lectura; conservar localizadores comprobables.
5. Indexación: reimportación idempotente, cambio de versión, recuperación tras fallo parcial y rechazo de dimensiones incompatibles.
6. Recuperación: documentos excluidos y de asignaturas no autorizadas nunca aparecen, aunque sean los más cercanos. Prueba adicional de cambio de autorización entre búsqueda y generación.
7. Citas: rechazar IDs inventados, páginas no verificadas y citas textuales divergentes; comprobar ausencia de DOI/autor fabricados en la bibliografía renderizada.
8. Generación: sin corpus suficiente, abstenerse; ante timeout o JSON inválido conservar error y nunca marcar aprobado. No regenerar indefinidamente.
9. Revisión: edición crea versión, invalida aprobación anterior y conserva evidencia. Actividades deben sumar la duración solicitada y tener tiempos positivos.
10. Prueba completa real: importar un pequeño corpus autorizado, buscar, generar con Ollama, inspeccionar referencias, guardar, reiniciar y recuperar la misma propuesta. Repetir sin red externa.
11. Calidad: conjunto docente inicial de 20 preguntas, incluidas al menos 5 sin respuesta y consultas en los idiomas de trabajo. Objetivo provisional: evidencia correcta en top 6 en al menos 80% de las respondibles, ninguna referencia inexistente y abstención en todas las no respondibles del conjunto. Un conjunto pequeño no demuestra ausencia general de alucinaciones.
12. Rendimiento: medir búsqueda, tiempo total de generación, memoria y swap bajo carga. Objetivo provisional: propuesta sencilla en menos de 2 minutos sin presión sostenida de memoria; si no se cumple, ajustar modelo/contexto antes de declarar usable el MVP.

Estos son criterios de aceptación del MVP completo, todavía pendiente. Las fases 1–6 tienen 256 tests offline y comprobaciones con Ollama real. Ya existe una propuesta pedagógica explícita; falta el flujo coordinado con el calendario y la edición/aprobación del profesor para aceptar el MVP completo.

## 12. Riesgos y respuesta

| Riesgo | Respuesta y límite |
|---|---|
| Alucinación con citas reales | Referencias ensambladas por código, afirmaciones ligadas a extractos y revisión humana; no garantía automática de verdad |
| Corpus insuficiente o sesgado | Abstención, lagunas visibles y control de selección por el profesor |
| Extracción defectuosa, tablas o partituras | Vista de extractos y bloqueo de documentos ilegibles; OCR opcional con revisión; reconocimiento multimodal pendiente |
| Agotar 16 GiB con 14B y contexto amplio | Inferencia secuencial, modelo menor evaluado y contexto acotado |
| Extensión joven o incompatibilidad ARM64 | Prueba temprana, versión fijada y alternativa documentada |
| Pérdida de procedencia al editar o reindexar | Versiones, snapshots de evidencia y aprobaciones ligadas a hashes |
| Confundir propuestas con clases impartidas | Estados distintos; progreso solo confirmado por el profesor |
| Inyección de instrucciones en documentos | Fuentes delimitadas como datos, sin herramientas ejecutables y validación posterior |
| Divergencias entre Zotero y catálogo | IDs externos, importación idempotente y correcciones locales separadas |
| Cambios de API y de modelos | Adaptadores pequeños, digests y tests de contrato |
| Datos borrados o copia incompleta | Backup consistente y restauración probada |

## 13. Desarrollo incremental después de aprobar

| Fase | Entrega verificable |
|---|---|
| 0, completada | Arquitectura aprobada |
| 1, completada | Git, Python 3.12 aislado, CLI, doctor, lockfile y 47 tests |
| 2, completada | Configuración YAML estricta, SQLite transaccional, calendario, programación y pruebas |
| 3, completada | Biblioteca, versiones, extracción, metadatos y autorización; migración SQLite 2 |
| 4, completada | sqlite-vec, embeddings Ollama configurables, búsqueda filtrada, 171 tests y prueba real con Qwen3-Embedding 0.6B |
| 5, completada | Adaptador Ollama compartido, ask documentado, presupuestos, citas verificadas, auditoría y pruebas reales |
| 6, completada | Rol pedagógico, contrato de actividades/citas/tiempos, historial y exportación Markdown |
| 7 | Flujo completo preparar clase, revisión y persistencia; aceptación del MVP |
| 8 | Registro de impartición, feedback por grupo/actividad y preparación semanal apoyada en memoria |
| 9 | Exportadores adicionales e integración Zotero; LilyPond y SuperCollider con validadores específicos |
| 10 | Interfaz gráfica sobre los mismos servicios, cuando el núcleo sea estable |

Las descargas de modelos, elección definitiva de embeddings y parámetros de rendimiento quedan pendientes de evaluación con ejemplos reales. No bloquean la arquitectura: son configuración y pruebas de aceptación, no acoplamientos al dominio.

**Prioridad actual:** fases aparcadas por petición del profesor. Carpeta de conocimiento e interfaz gráfica local para trabajar con la funcionalidad disponible.

### Concreción de fase 2

Las tablas docentes tienen IDs y relaciones mediante claves foráneas; los campos
restantes de cada registro se guardan como JSON validado. La migración inicial
está numerada mediante `PRAGMA user_version = 1` en `storage.py`. No se han creado
las tablas de documentos, generación o memoria de fases posteriores. La vinculación
con un documento fuente se añadirá al existir la biblioteca.

La importación completa es transaccional, idempotente y conserva instantáneas;
una sustitución diferente exige `--replace`. Las consultas leen una instantánea
coherente en una conexión de solo lectura. Calendario y programación no consultan
Ollama ni la red. Las sesiones se calculan a partir de reglas y excepciones, sin
persistir todavía impartición o progreso. Un grupo admite una programación activa.
La temporalización sugiere unidades por fecha, sin decidir automáticamente el
contenido siguiente. Hay 95 tests superados para las fases 1 y 2.


### Concreción de fase 3

Se han añadido documents, document_versions, document_segments, document_subjects
y library_events mediante migración transaccional 2. Las relaciones de asignatura
tienen claves foráneas; autores, etiquetas y colecciones son listas JSON validadas
y acotadas en los metadatos, sin tablas adicionales hasta que sus consultas lo
justifiquen. Los documentos son inicialmente no autorizados. Cada cambio de
versión extraída o metadatos requiere nueva autorización; una extracción fallida
no sustituye la versión válida anterior. La categoría documental/profesor es fija.

Los originales se guardan por hash junto a la base. Se conservan metadatos de
incorporación por versión y eventos de corrección. Las extracciones tienen
localizadores de página física o líneas, sin numeración impresa inventada.
La fragmentación RAG, embeddings y citas renderizadas quedan para fases siguientes.
La sustitución de configuración docente usa upsert y retirada de entidades al
final de la transacción para conservar las asociaciones bibliográficas existentes.


### Concreción de fase 4

El profesor eligió `qwen3-embedding:0.6b`, instalado y probado con textos sintéticos.
La aplicación lee esa selección desde YAML; no fija un modelo ni descarga uno
implícitamente. Se ha validado sqlite-vec 0.1.9 en el Python 3.12 ARM64 local.
La migración 3 añade perfiles y vectores float32 a tablas SQLite normales; filtros
relacionales se materializan antes de calcular distancias coseno.

Modelo/digest, dimensión, prefijos y versión de fragmentación identifican el
espacio vectorial. Los fragmentos conservan offsets y localizadores; solo se
activa cada índice cuando toda su versión está completa. Una búsqueda con
fuentes vigentes sin indexar falla explícitamente para evitar cobertura parcial
oculta. Las citas se construyen con metadatos locales, sin pedirlas a un LLM.

La limitación de contexto se maneja sin truncamiento: un error de tamaño pide
reducir el tamaño configurable y reindexar; no se ha implementado un tokenizador
ni subdivisión automática específica de cada modelo. Se devuelven candidatos
etiquetados, no respuestas: calibración del umbral y suficiencia factual siguen
pendientes del corpus docente real y de las fases generativas.

Validación: 171 tests offline, 8/8 consultas de prueba en español/gallego con
fuente esperada en primer lugar, y microbenchmark de 1 000/10 000 vectores. Las
mediciones y sus límites están en README.md; no equivalen a la aceptación del
MVP completo.


### Concreción de fase 5

En la implementación inicial de fase 5, `ask` recuperaba evidencias y realizaba una llamada de generación
local; no prepara clases todavía. `llm/local.py` comparte transporte y validación
de identidad con embeddings. El adaptador generativo usa `/api/chat` con JSON
estructurado, salida limitada, sin herramientas, streaming efímero de texto marcado expresamente como no verificado;
ningún resultado se publica antes de su validación. El contrato actual de reparación se describe al final de este documento. El modelo de prueba qwen3:14b se selecciona
en YAML y no está fijado en código. No se descargaron modelos nuevos en esta fase.

La salida distingue síntesis/inferencia de IA y evidencia documental/material del
profesor. Referencias se construyen por código; citas literales e IDs se validan.
La comprobación no equivale a validación factual: todo resultado es borrador y
requiere revisión humana. Modelo y sistema pueden abstenerse por insuficiencia.

La migración 4 añade registros generativos con snapshots de evidencia y parámetros.
Se conservan fallos, cancelaciones, omisiones por presupuesto y resultados; un
proceso interrumpido abruptamente puede quedar incompleto, nunca aprobado.
Se comprueban permisos e integridad antes de generar y al guardar el resultado.
Los registros históricos advierten cuando sus fuentes dejan de estar vigentes.

El presupuesto usa bytes UTF-8 como estimación conservadora, reserva salida/margen
y comprueba las métricas reportadas; no incorpora un tokenizador específico de
modelo. Las limitaciones de truncamiento y suficiencia semántica están documentadas
en README.md. Validación: 220 tests, prueba real de respuesta y abstención con
qwen3:14b y comprobación de exclusión sin cargar el generativo.


### Concreción de fase 6

El rol pedagógico es un prompt especializado con contrato JSON estricto y una
subclase pequeña del adaptador Ollama. Reutiliza la recuperación, comprobación de
fuentes y auditoría de fase 5. No añade dependencias, migraciones de SQLite ni un
framework de agentes. La ejecución continúa siendo secuencial, con un solo modelo
generativo, y queda identificada mediante `prompt_version=pedagogy:1`.

El profesor elige tema, grupo, duración, criterios y, opcionalmente, una unidad
perteneciente a la programación del grupo. El sistema conserva esa instantánea,
pero no deduce progreso impartido ni experiencias previas. La unidad constituye
contexto docente; no sustituye al corpus autorizado para sustentar conocimientos.

La propuesta separa las síntesis/inferencias con citas literales de las actividades
y decisiones pedagógicas de IA. Cada actividad referencia al menos un contenido y
el programa exige una suma exacta de minutos. Los recursos se describen como
materiales por preparar. Estas comprobaciones no validan la adecuación pedagógica
ni demuestran implicación semántica entre citas, afirmaciones y actividades.

Las ejecuciones quedan como `draft`, `abstained`, `failed` o `cancelled`, sin
aprobación automática. Historial y exportación usan los mismos comandos de fase 5.
Una repetición crea otro registro; la edición y revisión explícitas, la selección
de sesión desde el calendario y el comando `prepare class` pertenecen a fase 7.

El presupuesto pedagógico se configura por separado en YAML; el ejemplo usa 6144
de contexto y 1536 tokens de salida para el modelo local actual. Un límite excedido
rechaza la respuesta completa y conserva el error; los reintentos actuales quedan auditados según el contrato de reparación.

La prueba con contexto 8192 reveló falta de memoria Metal al encadenar consultas.
La configuración de ejemplo se redujo a 6144 y se añadió `num_batch` validado
(valor predeterminado 128, también configurable para `ask`). Las respuestas vacías
con `done: false` se rechazan con un diagnóstico diferente del límite de tokens;
no se inventa una abstención para ocultar un fallo del servidor.

Validación final: 256 tests offline, wheel instalado de forma aislada y prueba real
completa con la configuración ajustada: propuesta de 30 minutos (53.2 s),
abstención (13.1 s) y exclusión de fuente sin generación. La prueba usa un corpus
sintético; falta la evaluación pedagógica con los materiales reales del profesor.


## Interfaz local y carpeta de conocimiento (0.7.0)

Starlette y Uvicorn sirven una aplicación con HTML, CSS y JavaScript nativos,
sin compilador ni dependencias JavaScript. El diseño utiliza tipografías locales,
colores discretos y navegación Hoy / Clases / Biblioteca / Ajustes (véase «Armazón y capas CSS»).
El servidor escucha únicamente en loopback. Valida Host y Origin y exige un token
por proceso para la API; una política CSP limita los recursos al propio servidor.

Un único trabajador serializa la importación, los embeddings y la generación para
contener el consumo de memoria. Las notificaciones de trabajos viven en memoria;
los documentos y los registros de generación permanecen en SQLite. No hay
reanudación automática de tareas tras cerrar el proceso. La exclusión de fuentes
es inmediata y una tarea de indexación pendiente no puede volver a autorizarlas.

Conocimiento separa entrada, referencias y material docente por asignatura. El
escaneo detecta cambios mediante hash; las copias originales y su trazabilidad se
conservan en la biblioteca existente. La importación no autoriza automáticamente.
Las subidas no sobrescriben archivos existentes y se limitan a PDF, DOCX, TXT y Markdown.

El lanzador macOS Arkhe.app usa el entorno Python del proyecto y abre la interfaz
en el navegador. Reconoce una instancia del mismo espacio de trabajo para evitar
servidores duplicados. Ajustes permite cerrar el servidor cuando no hay tareas.

El esquema activo es el 5, incluida la revisión de propuestas ya presente en el
proyecto. Los borradores de migración de memoria no activan una nueva fase.
La autorización de una fuente y la aprobación de una propuesta son decisiones
independientes. Las actividades generadas no se incorporan al corpus documental.

Verificación: 300 tests offline y prueba real de subida desde el navegador,
revisión, embeddings y consulta documentada con Ollama en un espacio sintético
separado. Una propuesta en gallego sobre una fuente española alteró la cita:
el validador la rechazó, sin publicar un borrador inválido. El prompt insiste en
conservar el idioma original de las citas; el modelo puede incumplirlo y el control
estricto se mantiene. Hace falta evaluar los materiales reales del profesor.

La prueba posterior en castellano produjo una propuesta válida de 30 minutos en
54,47 segundos mediante la API de la interfaz, con citas literales verificadas.
El wheel 0.7.0 se construyó e instaló sin red en un entorno independiente.

## Recuperación orientada a relevancia (en evaluación local)

La consulta documental con el generador Ollama utiliza ahora una reformulación
local al inglés (máximo dos variantes), conserva la pregunta original y combina
rangos vectoriales con BM25 mediante reciprocal rank fusion. Ambos canales se
calculan únicamente sobre versiones vigentes, autorizadas y del ámbito elegido.
La reformulación solo propone términos de búsqueda: nunca se incorpora como fuente.
No cambia el perfil de embeddings ni exige reindexar los libros existentes.

Se amplía la selección a 24 candidatos y se da prioridad a páginas distintas.
El mismo modelo local evalúa los pasajes completos en lotes que caben en contexto:
0 irrelevante/índice, 1 mención o ejemplo aislado, 2 contexto explicativo, 3 respuesta
directa. Solo los niveles 2–3 pasan a la comparación final, que ordena definición,
mecanismo y ejemplos cuando corresponde. Es una clasificación de un modelo, no
una garantía de relevancia; se conserva su auditoría en las métricas de ejecución.

El contrato grounded-answer:3 usa referencias compactas quote_XXX dentro de cada
fuente. El programa las resuelve a subcadenas exactas del original, conservando el
texto bruto del modelo y verificando después procedencia y vigencia. Se evita
duplicar todas las citas en el esquema y en el prompt. Los textos de las fuentes
no se corrigen ni se sustituyen por resúmenes. Con los parámetros locales actuales
la prueba del motete admite dos fragmentos completos, frente a uno anteriormente.

La interfaz muestra las etapas de búsqueda y el lote de revisión de relevancia.
El proceso es secuencial. El generador conserva el modelo entre lotes de relevancia
con keep_alive=5m y el último lote lo libera; el resto conserva keep_alive=0.
Contrato documentado en https://docs.ollama.com/api/chat. Si un lote falla, no se
presenta silenciosamente una respuesta sin revisión; el modelo retenido expira
como máximo tras ese plazo. Este flujo prioriza calidad y añade latencia local.
# Credenciales de proveedores

`docente_ai.secrets` resuelve credenciales desde el entorno y después desde el
Llavero de macOS mediante `security`, sin dependencias adicionales. Los ajustes
generativos no contienen `api_key`; el adaptador DeepSeek la resuelve al abrir
su cliente. La migración de YAML antiguos guarda primero la credencial y elimina
el campo mediante sustitución atómica. Ajustes solo recibe claves para escritura,
expone un booleano y permite borrar la entrada del Llavero. La instantánea de
generación en SQLite contiene únicamente ese booleano. Un filtro global protege
handlers existentes y futuros y enmascara también el texto de las excepciones.

## Contrato de reparación: grounded-answer:6 y pedagogy:7

Ambos flujos pasan por `service.ask` y `generation.repair.generate_validated`.
Hay una llamada inicial y hasta dos reintentos de contenido. La decisión usa
excepciones tipadas, nunca comparaciones de mensajes:

En `pedagogy:7`, el validador exige marcar la modalidad práctica (`[Individual]`, `[En grupo]` o `[Colectivo]`) en las actividades con instrucción de reparación clara, normaliza esquemas cronológicos estructurados con fechas hacia `sequence`, y depura sufijos de rangos de minutos en los títulos de actividades tanto en validación como en renderizado.

| Tipo | Acción |
|---|---|
| `json_format`, `contract`, `extra_fields`, `invalid_enum`, `quote_unresolved` | Con ruta concreta reparable, solicitar `{ruta: valor}` mediante esquema cerrado; fusionar y validar el documento completo. Sin ruta o con parche inválido, regenerar el JSON completo |
| `length` | Igual, pero exigir un máximo de cinco claims breves sin subir tokens; ajustar vínculos del plan a los claims nuevos |
| `network`, `authorization`, `source_changed`, cancelación | Detener el flujo; no reparar contenido |
| `context_budget`, identidad del modelo, otros fallos de proveedor | Detener; nunca recortar fuentes ni aceptar respuestas parciales |

Los parches de evidencias solo pueden sustituir la lista del bloque afectado.
En `quote_unresolved`, el esquema enumera los `quote_XXX` de las fuentes presentes
en esa lista; no permite cambiar a otra fuente. Las rutas deben existir, no se
admiten claves adicionales ni cambios fuera del fragmento autorizado. La fusión
no sustituye al validador de citas exactas ni al de separación docente/alumnado.
Un parche inválido consume un intento y el siguiente solicita el documento completo;
el máximo sigue siendo tres llamadas. `record_prompt` conserva las instrucciones y
respuestas de parche en el diálogo auditado, también al recurrir a regeneración.

### Recuperación y latencia por etapas

El estimador de entrada cuenta conservadoramente bytes UTF-8 como tokens e incluye
mensajes y esquema. El antiguo contexto fijo de 6144, menos 1024 de salida y el
margen, dejaba unos 4864 para entrada: un pasaje largo casi agotaba un lote.
Los proveedores remotos conservan ahora `num_ctx` configurado para su contexto y
reservan al menos 1024 tokens de salida (24 por candidato si es mayor).
Los lotes usan clientes independientes y un máximo `rerank_parallelism` (4 por
defecto), propagando el contexto de ejecución, eventos de relevancia y cancelación.
Las tareas pendientes comprueban la cancelación antes de abrir cliente; los
transportes activos mantienen sus abortadores. Ollama conserva el orden secuencial
y `keep_alive`. Si la lista corta no supera `limit`, no se llama al selector final.

Las consultas principal, variantes, requisitos y programación comparten un bloque
de embeddings calculado al primer acceso, tras comprobar autorización y perfil.
Cada búsqueda conserva sus filtros, nueva instantánea de autorización, dimensiones
y `verify_original`; solo se reutilizan los vectores, nunca resultados autorizados.
`metrics.stage_seconds` separa `requirements`, `query_planning`, `retrieval`,
`rerank`, `fulfillment`, `generation` (lista por intento) y `review`.
`embedding_calls` y `rerank_calls` cuentan las llamadas del flujo de recuperación;
`retrieval_seconds` sigue incluyendo las etapas anteriores a la redacción.

### Autores y cronología determinista

Son obligatorios únicamente los autores nombrados en tema, criterios o citas
literales `cita_profesor`, nunca nombres inferidos por la extracción de requisitos.
Los autores adicionales presentes en pasajes y omitidos se anotan en `warnings`,
sin provocar reparación ni degradar la cobertura. Los solicitados deben aparecer
en la propuesta, una nota de cobertura o el componente calculado. Si siguen
ausentes en el último intento (`retry=False`), se conserva el borrador con
cobertura parcial del requisito, aviso en `plan.observations` y `warnings`.
El ejecutor `linea_temporal` usa el resolvedor existente con pasajes y la ficha
`cronologia_autores`, conserva su orden calculado y descarta hitos libres del
modelo. El validador rechaza inversiones en soluciones cronológicas y conserva
el texto de la solución válida, añadiendo «Orden y fechas: ver la línea temporal
de la guía», sin identificadores internos. No se concede verificación a fichas ni ejemplos mediante este flujo.

Se conserva el corpus seleccionado y se comprueba su autorización, versión,
metadatos y original antes y después de cada generación y dentro de la transacción
final. Una respuesta inválida no se convierte en draft. Al agotar las reparaciones,
la ejecución queda failed; get_run sigue ocultando la respuesta cruda. La cancelación
conserva cancelled. Una abstención válida finaliza como abstained.

Cada intento añade a `metrics_json.attempts` su `error_type` (null si tiene éxito),
`tokens.input` y `tokens.output` (null si el proveedor no los proporciona), y los
campos retirados por saneado en `sanitized_fields`. El error final se guarda también
en `metrics_json.error_type`. El diálogo de reparación se audita en messages_json.
Se mantiene el presupuesto de contexto y salida: si el diálogo de reparación no
cabe en Ollama, se detiene con context_budget en lugar de perder evidencia.

DeepSeek recibe siempre la palabra literal JSON en system y el esquema compacto
de response_schema, incluidas las combinaciones de source_id y quote_XXX autorizadas.
La selección pedagógica incluye plan; los esquemas de reformulación y ranking
conservan sus propios contratos. Los reintentos mantienen esas restricciones aunque
el último mensaje sea una instrucción de reparación. La respuesta pasa por un
saneado que solo elimina claves desconocidas dentro de evidence y visualizations
(incluidos sus items). No altera el texto de claims ni las citas, no completa campos
obligatorios y no reconstruye esquemas. La validación posterior sigue siendo
obligatoria. Las citas solo permiten normalización de espacios; cambios de
puntuación, elipsis, traducciones y aproximaciones se rechazan.

El transporte compatible con OpenAI (DeepSeek, Mistral, Gemini) reintenta HTTP 429 y
5xx hasta dos veces con esperas de 2 y 6 segundos (`ESPERAS_REINTENTO` en
`llm/openai_compatible.py`), respetando `Retry-After` hasta `ESPERA_MAXIMA` (30 s); un
timeout admite un único reintento a los 0,5 segundos. La espera es cancelable y emite
el evento de progreso `stage`. No repite 401/403, otros 4xx ni errores de conexión
distintos de timeout. Este mecanismo es independiente de la reparación de contenido:
como máximo nueve peticiones para tres intentos, sin contar las llamadas separadas de
recuperación. `transport_retries` registra las repeticiones
HTTP realizadas por el cliente generativo.

Proveedor de reserva. `GenerationSettings` admite `fallback_provider` (uno de
`PROVEEDORES_RESERVA`: deepseek, mistral, gemini; el personalizado no, porque su
destino no está declarado), `fallback_model` y `fallback_consent`. La propiedad
`reserva` construye unos ajustes completos para ese destino, que heredan timeout,
temperatura, contexto y límite de salida del principal; su `consent_scope` se
calcula como el de cualquier destino, de modo que el consentimiento del principal
no lo cubre. `OpenAICompatibleGenerator` guarda el principal y, cuando agota los
reintentos por 429/5xx o el reintento por timeout, comprueba `_reserva_lista()`
(reserva configurada, consentida, con clave y aún no usada); si lo está,
`_fijar_reserva()` cierra el cliente, abre otro hacia la reserva, emite `stage`,
marca `LiveExecution.usar_reserva` y lanza la señal interna `_CambioAReserva`, que
`generate` y `generate_stream` capturan para reconstruir la carga útil y repetir la
petición. En streaming solo se cambia si no se ha recibido ningún fragmento. Los
generadores creados después en la misma ejecución (búsqueda, generación, revisión)
empiezan por la reserva. Nunca se cambia por 401, 403 u otros 4xx, ni se encadena
una segunda reserva. Si no se cambia, `_motivo_sin_reserva()` completa el mensaje del
`NetworkError` con la causa (sin reserva, sin autorización o sin clave). Las métricas añaden `reserva` y, si se usó,
`proveedor_principal`/`modelo_principal`; `finish()` añade `reserva_usada` cuando
cualquier etapa la usó. `render.generado_con()` resume esas métricas para la ruta
`/api/runs/{id}` (campo `generado_con`, insignia en la portada) y `nota_reserva()`
añade la frase correspondiente al Markdown. En la web, `save_models` acepta
`fallback_provider`, `fallback_model` y `fallback_api_key` (guardada con
`set_secret` en el nombre de secreto de la reserva); `confirm_provider` con
`target: 'reserva'` valida el `consent_scope` de la reserva y escribe
`fallback_consent` en generation.yaml y pedagogy.yaml; `provider_info` expone el
bloque `reserva` y el estado `proveedores_reserva`.

Turnos vacíos y diagnóstico de rechazos 400. `_payload` pasa los mensajes por
`mensajes_sin_vacios`: un turno del asistente sin texto (reparación tras una
respuesta cortada o vacía) se sustituye por `MARCADOR_RESPUESTA_VACIA` para
conservar la alternancia, y los demás turnos vacíos se eliminan; Gemini responde
400 INVALID_ARGUMENT a cualquier turno sin texto. La extracción de requisitos, si
el primer intento no dejó texto, repite la petición original en lugar de pedir una
corrección de nada. Ante cualquier 400, `_clasificar_http_error` registra
`forma_peticion(body)`: modelo, papeles, bytes por turno, `max_tokens`,
`temperature`, `reasoning_effort`, `response_format` y `stream`, nunca el texto. El
mensaje de Gemini sobre un parámetro vacío se traduce a un error propio.

Relevancia con JSON inválido. Si la respuesta de un lote no es JSON válido (por
ejemplo, cortada tras `{"scores":[{"id":0,`), `puntuaciones_rescatadas` recupera
con una expresión regular los pares `{"id": n, "score": s}` completos de ids
permitidos; los pasajes sin puntuación reciben la de reserva (2) y el lote cuenta
en `fallback_batches`. Solo si no se rescata ninguno se aplica la reserva al lote
entero.

`docente-ai runs stats --limit N` y el bloque de Ajustes consultan las últimas N
ejecuciones (1–10000, por defecto 100), con porcentajes sobre el total, tipos de
fallo y borradores reparados. Los registros históricos sin clasificación permanecen
en legacy_untyped. No se cambia el esquema SQLite ni se necesitan dependencias nuevas.

## Proveedores y contrato de privacidad remoto

`llm/presets.py` declara nombres, transporte, endpoint, residencia, nombre del
secreto y capacidades por modelo. Ollama utiliza su adaptador local;
DeepSeek, Mistral, Gemini y custom utilizan `OpenAICompatibleGenerator`. `deepseek.py`
solo conserva aliases de importación para compatibilidad. El endpoint de Mistral
es regional europeo (`https://api.eu.mistral.ai/v1`), según su
[documentación regional](https://docs.mistral.ai/inference/regional-inference).
Custom exige HTTPS y declara residencia desconocida; los presets fijos no permiten
cambiar el endpoint y conservar su etiqueta de residencia. Las URLs no pueden
contener credenciales ni parámetros. No se heredan proxies ni se siguen redirecciones.

`GenerationSettings` guarda `base_url`, `data_residency`, `response_format` y
`remote_consent`, nunca la clave. La capacidad explícita determina si se envía
json_schema, json_object o ninguna de las dos. Sigue enviándose el contrato compacto
en system y siguen siendo obligatorias las validaciones de citas y fuentes.
Las credenciales se resuelven en secrets mediante entorno y Llavero por proveedor.

El consentimiento es un hash de la versión del contrato, preset, endpoint, modelo,
residencia y capacidad. Solo la acción explícita de la interfaz lo guarda; se exige
antes de encolar consultas, antes de recuperar/generar en service.ask y al abrir el
cliente remoto. Cambiar destino o configuración invalida la confirmación. Si los
ajustes de respuestas y propuestas difieren, la cabecera muestra ambos indicadores
y cada flujo confirma su propio destino. Las configuraciones antiguas sin consentimiento
no pueden enviar contenido remoto.

La pregunta, criterios explícitos del profesor y los fragmentos autorizados con
título, autores, año, categoría y referencias de cita salen del equipo. Reformulación
y ranking también usan el proveedor elegido. Para propuestas, `remote_context`
construye una lista permitida: group.level, group.language, duration_minutes,
teacher_criteria y unit.title/objectives/contents/competencies/criteria. No serializa
prior_experience, session, nombres o identificadores del grupo ni ningún campo de
session_records o session_feedback. La memoria local y las instantáneas auditables
pueden conservar el contexto completo, pero el contexto enviado al proveedor se
construye aparte. Las pruebas insertan registros y feedback ficticios y verifican
su ausencia en los mensajes remotos de los tres presets. En Ollama la memoria previa
permanece disponible. No se adjuntan originales; si el usuario copia datos privados
en la pregunta, criterios o fuentes, estos pasan a formar parte del contenido elegido.

La cabecera muestra siempre «Generación local» o «Fragmentos enviados a proveedor
(residencia)». El indicador declara la ruta de generación, no certifica políticas
contractuales de retención o subprocesamiento. Biblioteca, SQLite, diario e índice
siguen locales; bge-m3 es el modelo de embeddings de referencia, con otros modelos
locales configurables. No hay fallback automático entre proveedores.

## Estilos locales separados

`static/style.css` es un manifiesto de `@import` locales sin parámetros de versión.
`static/css/` separa variables (`tokens.css`), base, componentes, las cinco vistas,
material del alumnado, infografías, impresión y responsive. `diario.css` define las reglas
de la vista semanal (grid por días, tarjetas de sesión con código de materia, barra de
navegación de semanas y estados de recursos). Se conservan todas las declaraciones
originales, sin eliminar supuestas reglas muertas. Las capturas de referencia verifican la
cascada y la impresión en escritorio y móvil. El servidor mantiene `Cache-Control: no-store`.

### Planificador semanal y diario de clase

La vista Diario articula la planificación docente a través de dos modos: el **Planificador semanal** y el **Historial de registros**.

- **Rango y calendario semanal (`calendar.py`):** `week_range(target_day: date) -> tuple[date, date]` calcula los límites de lunes a domingo correspondientes a la fecha indicada (o el día en curso en la zona horaria del centro).
- **Proyección semanal de sesiones (`workspace.py`):** `weekly_planner(config, day=None, runs=None, records=None, eventos_centro=None)` genera la estructura semanal. Para cada día de la semana proyecta las sesiones programadas según las reglas de horario (`schedule_rules`) y excepciones del calendario (`calendar_exceptions`). Cada sesión se vincula con:
  - Su materia y color visual (`subjectStyle`).
  - La unidad didáctica de la programación curricular (`curriculum_unit`).
  - La propuesta docente preparada (`generation_runs`), indicando si la guía está lista o en borrador, junto a los recursos asociados (contador de ejemplos MusicXML y componentes interactivos calculados).
  - Las notas de aula registradas en el diario (`records`).
  - Los eventos del centro del día (`eventos_centro`), indicando hora, título y prioridad.
- **Endpoint API (`app.py`):** `GET /api/planner?date=YYYY-MM-DD` devuelve la planificación semanal calculada para la fecha solicitada. Además, `/api/state` incluye la semana en curso en el objeto `planner` para su hidratación inmediata.
- **Frontend y componentes (`diario.js`, `diario.css`):**
  - Selector de modo mediante pestañas (`set-planner-mode`).
  - Barra de navegación (`planner-prev`, `planner-next`, `planner-today`, salto con `<input type="date">` y descarga de horario `.ics`).
  - Grid de días (`renderPlannerWeek`, `renderPlannerDay`) con tarjetas de sesión (`renderPlannerSessionCard`) que ofrecen accesos directos para abrir la guía docente, ver el material del alumnado, registrar feedback o preparar la sesión si aún no existe propuesta.

### Grafo de módulos locales

`static/js/main.js` es el único coordinador de las cinco vistas. La navegación y las solicitudes de renderizado compartidas utilizan `CustomEvent` (`enjambre:navigate` y `enjambre:render`). `state.js` exporta un único objeto de estado; `api.js` centraliza fetch y el token; `ui.js` contiene utilidades y las referencias DOM compartidas. Las vistas únicamente importan esos tres módulos o componentes. Los componentes no dependen de las vistas ni de main. Un test Python valida las rutas, las restricciones de imports y la ausencia de ciclos. No hay compilador, npm ni recursos externos, y no se versionan las URLs entre módulos o dentro de CSS. Mermaid se carga como script clásico local, fuera del grafo.

**Deuda técnica de infografías:** `static/js/infografias/egipto.js` conserva el contenido y funcionamiento existentes en este refactor. Las infografías deberán convertirse en datos JSON/Markdown renderizados por un componente genérico, sin contenido temático en el código.

### CSP y eventos sin código inline

La CSP utiliza `script-src 'self'`. `index.html` solo contiene scripts externos locales (Mermaid clásico y main ES). Las láminas de Egipto conservan la función de cambio de pestaña, llamada desde el manejador delegado de main; no exponen una función global ni atributos `onclick`. La impresión copia el documento ya renderizado y no añade scripts inline. `style-src` conserva su permiso inline para los estilos dinámicos existentes; este refactor no cambia esa política de estilos.

El panel de horarios consume `config.groups`, `config.schedule_rules` y `config.calendar_exceptions` de `/api/state`. Agrupa las reglas por grupo y ordena los días/horas; muestra las excepciones por fecha y aplica sus modificaciones a hora, duración y aula. El endpoint ya exponía los tres conjuntos; un test garantiza que corresponden a los datos importados. La referencia visual de Ajustes se actualiza por este cambio intencionado; las otras cinco vistas conservan sus referencias.

Las plantillas extensas se separan en funciones de panel y de fila, y en fragmentos unidos con `join('')`. Se conserva el contenido literal, incluidos los espacios y saltos de línea renderizados. Un test limita a 120 caracteres las líneas de los módulos. El formateador Python jsbeautifier es opcional y ajeno a las dependencias del proyecto; durante este refactor se protegieron sus literales HTML para impedir que la herramienta cambiara el contenido.

La comparación visual usa dos límites simultáneos (superficie ≤0,01 % y delta RGB ≤2), con dimensiones idénticas. `--strict`/`DOCENTE_UI_STRICT=1` restablece la comparación exacta. Los informes guardan píxeles, porcentaje, delta máximo y aceptación; no hay máscaras ni captura de calentamiento. Tests con imágenes sintéticas cubren los límites y dimensiones.

`tests/ui_templates.py` recorre las plantillas HTML, sus expresiones anidadas y los fragmentos unidos, reconoce composiciones mediante constructores de la lista explícita `HTML_SEGURO` y señala interpolaciones sin `e()`. Hay excepciones internas acotadas para valores ya escapados de Markdown, SVG literal y HTML compuesto recibido por constructores base. Los títulos, atributos, cantidades, estado del proveedor y metadatos textuales se escapan en el punto de salida. Las plantillas de texto dentro de `option` se escapan allí una única vez. Tests negativos del analizador y un caso de navegador con nombres/metadatos hostiles comprueban estas fronteras; no sustituyen una revisión de seguridad de nuevas construcciones JS.

### Materias, colores y períodos configurables

En Ajustes se pueden editar el color opcional `#RRGGBB` y los períodos ordenados
de cada materia. `teaching.yaml` admite `color` y `periods: [{id, nombre}]`;
importación y exportación conservan ambos campos. El identificador del período
es el nombre de su carpeta, sin separadores ni rutas relativas; `nombre` es su
etiqueta visible. Una lista vacía permite trabajar sin períodos. Cambiar un
identificador crea otra carpeta y conserva los archivos anteriores.

Sin color se utiliza una paleta fija mediante un hash estable del identificador.
La interfaz aplica variables CSS, sin selectores específicos por asignatura.
La migración SQLite 8 y la lectura de YAML antiguo añaden únicamente los períodos
históricos de Historia I y II cuando falta `periods`, conservando exactamente sus
carpetas; una lista explícita vacía no se modifica. Las materias nuevas no
reciben carpetas temáticas predeterminadas.

### Registro de acciones por módulo

Cada archivo de `static/js/vistas/` y `static/js/componentes/` exporta `actions`
(con un objeto vacío si no tiene interacciones). Los formularios usan `forms`.
Los mapas contienen nombres únicos y funciones; `main.js` registra todos los
módulos y rechaza duplicados antes del arranque. Las delegaciones de atributos
existentes se exportan como `clickBindings`, con su prioridad anterior, y los
selectores de eventos específicos como `events`. Los eventos de impresión
pertenecen a `material-alumnado.js` mediante `windowEvents`.

El coordinador conserva renderizado, navegación, arranque y gestión común de
errores/formularios. Las vistas importan únicamente API, estado, UI y componentes;
la navegación se comunica mediante `CustomEvent`, sin imports entre vistas ni
ciclos. Los tests revisan registros duplicados, referencias HTML, formularios y
bindings sin manejador, el grafo ES y el límite de 250 líneas del coordinador.
El smoke también comprueba los mapas contra el DOM de vistas y diálogos, y
recorre el formulario de materia, sus períodos y el indicador de color.

### Marca y compatibilidad del lanzador

La marca visible es **Arkhé** (en mayúsculas, **ARKHÉ**). El símbolo representa
un arco y un libro abierto, con un trazo que recuerda el acento del nombre.
El bundle macOS es `Arkhe.app`, con nombre y nombre visible `Arkhé`. Para
generarlo junto al proyecto: `uv run --locked --group ui python scripts/build_macos_app.py`.
Utiliza Pillow del grupo opcional `ui` ya existente para crear el icono ICNS;
no añade dependencias. El lanzador sigue usando `.venv/bin/docente-ai`.

Se conserva `Enjambre.app`: puedes eliminarlo manualmente cuando quieras.
Durante esta versión el servidor publica tanto `X-Arkhe-Workspace` como
`X-Enjambre-Workspace`; el lanzador acepta cualquiera de las dos cabeceras para
reutilizar el servidor correcto. El paquete Python, comando, servicio del
Llavero, rutas de datos y esquema SQLite permanecen intactos. También se
conservan las claves internas de localStorage, eventos JS y UID del calendario
para mantener preferencias y evitar duplicar sesiones ya importadas.


## Progreso SSE y cancelación por ejecución

`GET /api/jobs/{id}/events` entrega eventos SSE autenticados con la misma cabecera
`X-Docente-Token` que el resto de la API. La interfaz usa fetch y ReadableStream;
no introduce credenciales en URLs. Cada evento tiene un ID secuencial por trabajo:
`stage` (mensaje), `relevance` (lote/total y fase started/completed; conteos al
completar), `run` (registro), `attempt` (número/total), `streaming` (capacidad),
`token` (delta de texto/ intento), `usage` (tokens reales, o null si no hay dato),
`repair` (nuevo intento y tipo de error), y `terminal` (estado/resultado/error).
Los deltas del proveedor pueden agrupar varios tokens; su longitud no se presenta
como consumo de tokens. No se retransmite el razonamiento interno del modelo.

Cada trabajo conserva en RAM un diario circular de 1024 eventos y un borrador
acotado a 100000 caracteres (los adaptadores limitan la respuesta a 100000 bytes).
`Last-Event-ID` permite reconectar sin repetir deltas; un cursor fuera del diario
recibe `snapshot` con el estado actual, texto y número de intento. El canal acaba
con terminal/snapshot final y envía comentarios de mantenimiento mientras espera.
Los avisos terminados se retienen de forma acotada; este diario no se escribe en
SQLite ni en logs. El borrador actual se borra al reparar y al terminar.

El bucle común de reparación usa `generate_stream` solo dentro de una ejecución
con progreso y cuando la capacidad está declarada: presets Ollama/DeepSeek/Mistral
habilitados; personalizado deshabilitado. El CLI mantiene llamadas completas.
El generador ensambla los deltas y exige el mismo motivo de finalización antes de
la validación documental completa. La UI extrae texto provisional de claims y
usa textContent, nunca HTML/Markdown. Impresión y exportaciones usan exclusivamente
resultados almacenados después de validar. El sondeo sigue como respaldo si SSE
se desconecta, sin lanzar otra generación.

`POST /api/jobs/{id}/cancel` activa una señal exclusiva de ese trabajo y cierra
clientes/respuestas y sockets activos (también durante la espera de cabeceras,
mediante el trace de transporte HTTP). Las comprobaciones cooperativas interrumpen
recuperación, lotes, generación y reparación. El proveedor puede tardar en liberar
sus recursos internos tras cerrar la conexión; Arkhé deja de consumir su respuesta.
Las tareas en cola se retiran sin invocar al proveedor. Una ejecución ya iniciada
se guarda como cancelled, con resultado nulo. La publicación validada y la
cancelación comparten un bloqueo: una respuesta ya publicada no se reclasifica
como cancelada. Desconectar SSE no cancela automáticamente el trabajo.

Las pruebas usan corpus temporales y generadores/transportes simulados: envío SSE
antes del resultado final, reconexión, reparación, citas alteradas rechazadas,
cancelación y cierre de petición, NDJSON de Ollama, SSE remoto, y panel provisional
sin ejecución de HTML. No abren red ni acceden a fuentes reales.

## Modo servidor del piloto

ServerSettings separa el servidor de LocalOnly. La conexión debe proceder de la
IP privada configurada del proxy; Host se compara exactamente, Proto debe ser
HTTPS y For una sola dirección IP. Uvicorn no interpreta forwarded headers por
su cuenta. La UI oculta acciones de escritorio y la API las rechaza. El workspace
nuevo comienza sin materias, grupos ni fuentes. El modo ui mantiene su contrato.

El piloto conserva una cuenta por instancia, creada por el administrador. scrypt
usa N=16384/r=8/p=1, sal aleatoria de 16 bytes y derivación de 64 bytes. El archivo
protegido no reside en el workspace. Las sesiones y límites son RAM acotada de un
único proceso: reiniciar los borra. El token por proceso solo se entrega después
de iniciar sesión; la API exige ambos. Login valida Origin y nonce/cookie previa.
No hay registro público, recuperación por correo ni alta masiva.


Docker separa volumen de usuario, modelos y estado TLS. La imagen excluye el
proyecto personal mediante una lista de inclusión .dockerignore. La única URL
Ollama no loopback admitida es http://ollama:11434 bajo ARKHE_SERVER_MODE=1; no se
admiten destinos arbitrarios introducidos desde el navegador. La interfaz local
no establece esa variable. Cada servicio tiene su propia red de salida para descargar modelos o llamar
al proveedor; solo comparten la privada para que DNS resuelva la IP de escucha; los sockets servidores se fijan a las IP de la red privada.


Las cuentas y hashes se montan aparte y las claves IA entran exclusivamente por
entorno, nunca por build args, imagen ni volumen de usuario. Bootstrap crea
configuraciones no secretas Mistral UE/bge-m3 únicamente si faltan. El endpoint
de modelos rechaza proveedores fuera de UE y credenciales del frontend en modo
servidor. Cambiar clave requiere editar el archivo externo y recrear el servicio.

Las copias sincronizan base y archivos con el servicio detenido. No basta tar de
Conocimiento: data/library contiene los originales verificados. El archivo incluye
ambos y configuración no secreta, manifest SHA256 y permisos 0600. Restaurar rechaza
symlinks, rutas fuera de raíz, duplicados y corrupción; integrity_check carga
sqlite-vec del programa. Auth y claves quedan fuera; se administran por separado.


`/privacy` no requiere sesión y nunca consulta el workspace; los únicos valores
configurables proceden del entorno y se escapan como texto. Su descripción separa
ubicación prevista del droplet y alcance UE/AELC del proveedor, sin inventar ZDR.
Los prompts remotos siguen excluyendo session_records/session_feedback; incluyen
el contexto pedagógico no privado y las reparaciones ya documentadas.

La fase 1 conserva un único Compose y una sola cuenta, sin datos iniciales. La fase 2
está descrita en docs/despliegue-digitalocean.md: dominio/proceso/volumen/red/hash propios
por docente, con Caddy frontal único o un droplet por docente. No se implementa
provisión ni registro masivo. Cambiar de volumen por restauración se declara mediante
COMPOSE_FILE en el entorno administrativo para mantener copias y arranques coherentes.
# Reparación de evidencias en propuestas

## Eventos del centro

`teaching/eventos_centro.py` valida el calendario local opcional
`config/eventos-centro.json`, excluido de Git, y ordena sus eventos por inicio.
`/api/state` los entrega en `eventos_centro`, sin mezclarlos con sesiones, grupos
ni recuperación documental. El componente común `eventos-centro.js` presenta la
próxima fecha prioritaria y el listado completo en las cinco vistas.
`/api/eventos-centro.ics`, protegido por la sesión habitual, exporta todos o
`?prioritarios=1`, con UID estable, fechas UTC y dos VALARM (1440 y 60 minutos).
No inventa duración. El cliente de calendario externo gestiona las notificaciones;
la aplicación no instala servicios ni programa avisos del sistema.

- El contrato pedagógico se actualiza a `pedagogy:9` incorporando extracción y verificación de requisitos:
  - Fase `extract_requirements`: extrae de 1 a 8 requisitos atómicos (`id`, `description`, `type` enum: `contenido`, `análisis de obra`, `línea temporal`, `actividad`, `formato`) a partir del tema y los criterios del docente usando decodificación estructurada, persistidos en el registro (`request_json`).
  - Recuperación dirigida por requisito: consultas orientadas que garantizan que el presupuesto de contexto se distribuya asignando fuentes a cada requisito antes de rellenar con candidatos generales, registrando en `omitted` los requisitos sin pasajes.
  - Campo `coverage` en la respuesta estructurada: lista con `requirement_id`, `status` (`cubierto`, `sin_fuentes`, `parcial`), `claim_ids` y `note`. El validador exige que todos los requisitos estén presentes, que un estado 'cubierto' enlace claims, que 'sin_fuentes' no tenga claims asociados y que no aparezcan claims ajenos a los requisitos y a la programación.
  - Renderizado: tabla inicial de cobertura de requisitos en la Guía Docente y en la interfaz web, con aviso destacado para los requisitos sin fuentes en la biblioteca.
La validación clasifica listas ausentes, vacías o excesivas como `evidence_count`.
La reparación acotada pide eliminar bloques sin respaldo y reajustar `claim_ids`
y duración; nunca añade citas por código ni relaja su resolución exacta.
Los tres intentos siguen sujetos a la validación completa antes de publicar.

## Clasificación de procedencia de documentos y exclusión de IA

Para preservar el rigor documental e impedir la reincorporación de textos sintéticos:
- **Modelo de procedencia (`origin`):** Los metadatos de los documentos en la biblioteca incorporan el campo inmutable/editable `origin` (`bibliografia`, `fuente_primaria`, `programacion`, `notas_profesor`, `generado_ia`, `sin_clasificar`).
- **Heurística de detección de IA:** `detect_ai_generated` analiza patrones textuales de exportaciones de LLM y nombres de archivos para asignar `generado_ia` por defecto en la importación.
- **Filtrado en recuperación:** La consulta RAG (`eligible`) excluye activamente `generado_ia`, impidiendo que fragmentos sintéticos alimenten el contexto generativo.
- **Trazabilidad en propuestas:** Cada claim renderiza sus fuentes detallando autor, título, año y localizador (página o sección). El generador clasifica la evidencia como síntesis bibliográfica, notas de profesor o contenido sin respaldo bibliográfico, emitiendo una advertencia explícita en cabecera si faltan fuentes documentales.

## Arquitectura de fichas curadas y catálogo de audiciones

Para desacoplar el conocimiento especializado del código fuente de renderizado y JavaScript:
- **Módulo `teaching/fichas.py`:** Administra el directorio de fichas docentes (`data/fichas/` y fallback en `config/fichas/`). Carga y parsea documentos Markdown con cabecera YAML, indexándolos de forma estructurada según sus etiquetas y palabras clave. Durante la generación, las fichas relevantes se integran de forma dinámica en la etapa RAG como fuentes con origen `notas_profesor` o `bibliografia`.
- **Módulo `teaching/audiciones.py`:** Gestiona el catálogo canónico de audiciones (`data/audiciones.yaml` y fallback en `config/audiciones.example.yaml`). La selección de audiciones se produce mediante identificadores únicos del catálogo. Se prohíbe taxativamente la generación libre de URLs por el modelo generativo. Si un tema no cuenta con audiciones en el catálogo, la propuesta declara el estado de recurso pendiente.
- **Módulo `teaching/ejemplos.py`:** Administra el catálogo de ejemplos musicales y partituras (`data/ejemplos/` y fallback en `config/ejemplos/`). Almacena metadatos estructurados (`ejemplos.yaml`) y partituras en formato MusicXML de dominio público o licencia libre (CPDL). Cada ejemplo especifica su estado de verificación (`verificado: bool`), compositor, obra, voces y notas de análisis. Si un esquema visual requiere ilustrar una técnica y no existe un ejemplo verificado en el catálogo, queda prohibido dibujar notas a mano en HTML o CSS; la interfaz presenta el aviso *"Ejemplo musical pendiente de añadir al catálogo"*.
## Rol Revisor opcional y rúbrica pedagógica (Opción B)

Siguiendo el patrón de roles secuenciales acotados (Opción B de la arquitectura de agentes):
- **Activación en configuración (`enable_review: bool = False`):** Desactivado por defecto para no aumentar costes ni latencia en flujos interactivos habituales. Configurable en `pedagogy.yaml` / `GenerationSettings`.
- **Evaluación determinista y semántica con rúbrica:** Tras la generación y validación determinista (`pedagogy:9`), el rol revisor (`src/docente_ai/agents/reviewer.py`) recibe la propuesta completa, los requisitos extraídos, la tabla de cobertura y los mismos pasajes de evidencia recuperados. Evalúa la propuesta contra los 6 criterios de `eval/rubrica.md` (puntuación de 0 a 3: `cobertura`, `rigor_factual`, `separacion_roles`, `actividades_activas`, `adecuacion_nivel`, `temporizacion`), devolviendo un JSON estructurado con `scores`, `issues` (`field`, `issue`, `proposal`) y `summary`.
- **Ronda de reparación acotada:** Si algún criterio de la rúbrica obtiene una puntuación inferior a 2, se ejecuta como máximo una ronda de reparación (`repair_with_review` en `generation/repair.py`) guiada estrictamente por los problemas reportados. El revisor nunca reescribe directamente el texto ni aporta hechos nuevos; el generador repara su borrador preservando el contrato de citas `quote_XXX`.
- **Trazabilidad y renderizado transparente:** El resultado de la revisión se guarda en `metrics['auto_review']` (`scores`, `issues`, `repaired`, `summary`). La Guía Docente renderiza una sección plegable final (`<details><summary>Revisión automática (Rúbrica pedagógica)</summary>...`) que muestra la tabla de criterios, avisos de reparación y una advertencia explícita: *«Esta evaluación automática se basa en la rúbrica pedagógica interna y no sustituye la revisión ni el criterio del profesor.»*

## Arquitectura de resolución de partituras y ejemplos musicales (`music_requests`)

Para permitir la incorporación rigurosa de partituras sin requerir que el docente transcriba código ni que el modelo invente notación:
- **Contrato del modelo (`music_requests`):** La respuesta pedagógica puede incluir peticiones estructuradas de partituras (`id`, `work`, `composer`, `section`, `technique`, `voice`, `activity_title`, `description`). Un validador estricto (`validation.py: check_no_musical_notation`) rechaza cualquier bloque en MusicXML, MEI, LilyPond, ABC o Humdrum generado directamente por el LLM.
- **Entrada de partituras desde la interfaz (`teaching/musicxml_entrada.py`):** Las dos rutas de importación (`/api/runs/{id}/music_requests/{req_id}/import_musicxml` y `/api/catalog/import-musicxml`) aceptan `musicxml` (texto) o `mxl_base64` (archivo `.mxl`). Tienen un límite propio de cuerpo, derivado del tamaño máximo de partitura (`ARKHE_LIMITE_PARTITURA_MB`, 10 MB por defecto, publicado en `/api/state` como `limites.partitura_bytes`); el resto de peticiones JSON mantiene 200 KB. Superar cualquiera de los dos límites devuelve 413 (`SolicitudDemasiadoGrande`, `PartituraDemasiadoGrande`). El `.mxl` se abre con `zipfile`: se localiza la partitura por `META-INF/container.xml` (o el único `.xml`/`.musicxml`), con tope de entradas, de tamaño descomprimido y de lectura real, y se decodifica en UTF-8 o UTF-16. El texto debe contener `<score-partwise>` o `<score-timewise>`. `Workspace` ignora cualquier `directorio_destino` del cliente y guarda siempre en `data/ejemplos/` del espacio. En el navegador, `componentes/importar-musicxml.js` comparte campos y lectura entre los dos diálogos; el archivo no se vuelca en el cuadro de texto.
- **Analizador de formatos musicales (`teaching/score_parser.py`):** Extrae de forma no destructiva metadatos de cabecera (título, compositor, partes/voces, número de compases, claves y mensuración) para MusicXML (`.xml`, `.musicxml`), comprimido (`.mxl`), Humdrum (`**kern`, `.krn`), MEI (`.mei`) y ABC (`.abc`).
- **Conectores de repositorios abiertos (`teaching/score_repositories.py`):** Define metadatos y conectores para Josquin Research Project (JRP, CC BY-NC 4.0), KernScores (dominio público/académico), CPDL (licencia CPDL/dominio público), el corpus de music21 (BSD) y la base analítica HfM Weimar – Computergestützte Musikanalyse. Las descargas de HfM Weimar se filtran a MusicXML (.xml, ignorando .sv), se marcan como «licencia no especificada: uso docente con atribución» con bloqueo de exportación fuera de clase (`exportable: False`), y ceden prioridad al JRP ante duplicados del repertorio renacentista. Opera en modo determinista offline en entornos de prueba o sin red.
- **Motor de resolución en cascada (`teaching/score_resolver.py`):**
  1. *Catálogo local (`data/ejemplos/` y `config/ejemplos/`)*: coincidencia por obra, compositor, sección y técnica.
  2. *Carpeta del profesor (`Conocimiento/Partituras/` y `config/partituras/`)*: escaneo e indexación sobre la marcha.
  3. *Repositorios abiertos*: búsqueda remota condicionada estrictamente al consentimiento explícito previo del usuario (`POST /api/runs/{id}/music_requests/{req_id}/search_open_repos`).
- **Adopción y exclusión de candidatos (`usar_candidato_como_ejemplo`, `adopt_score_candidate`, `discard_score_candidate`):** Al seleccionar «Usar», el candidato se persiste en `data/ejemplos/` con `verificado: true`, el rango de compases y la voz destacada, quedando reutilizable para futuras sesiones. Si se descarta, se excluye de la propuesta.
- **Control estricto en el material del alumnado:** Solo se presentan ejemplos musicales verificados (`verificado: true`). Si una petición queda pendiente o sin resolver, la guía docente incluye una tarjeta con aviso y selector interactivo, mientras que el material del alumnado omite cualquier pentagrama o código, impidiendo notas dibujadas a mano.

## Servicio musical determinista y capacidades analíticas (`docente_ai.music`)

Para dotar al sistema de capacidad de análisis y cálculo musical sin depender de llamadas al modelo ni comprometer la velocidad de arranque:
- **Carga perezosa de dependencias pesadas (`music.lazy: get_music21`):** `music21` solo se importa bajo demanda durante el análisis o manipulación de una partitura, evitando el retardo de ~2.8 s en el arranque de la aplicación web y de la CLI.
- **Manipulación y análisis determinista de partituras (`music.score`, `music.analysis`):**
  - Soporte de formatos estándar: MusicXML, MXL, MEI, Humdrum (**kern) y ABC.
  - Recorte de compases (`measures(start, end)`) estricto (con error explícito ante rangos fuera de extensión o inválidos, sin fallback a partitura completa) y transposición por intervalo.
  - Renderizado SVG y MIDI en backend con `verovio` (Python): se elimina el bundle WebAssembly/JavaScript en cliente (`vendor/verovio/`), centralizando la generación determinista en el servidor.
  - Generación de Piano Roll polifónico en SVG (`music.pianoroll: render_pianoroll_svg`): visualización por franja de color por voz, eje horizontal en compases y vertical en alturas MIDI, conmutador «🎼 Partitura / 🎹 Piano roll» en interfaz y caja de cantus firmus (con el tenor resaltado en dorada `#f59e0b`). La reproducción Web Audio sincroniza en tiempo real el cursor de avance (`.pianoroll-playhead`).
  - Resolución segura de partituras: los endpoints `/api/scores/render-svg`, `/api/scores/render-midi` y `/api/scores/render-pianoroll` resuelven exclusivamente mediante ID del candidato o ejemplo, rechazando rutas directas del cliente y verificando que la ruta real resuelta resida en las raíces autorizadas (`data/ejemplos/`, partituras del profesor, caché JRP o HfM Weimar, o corpus music21).
  - Cálculo de ámbito por voz (nota mínima, máxima e intervalo), finalis / notas finales por voz y del conjunto, e intervalos melódicos más frecuentes.
  - Detección de aumentación rítmica mediante comparación proporcional de duraciones entre melodías (relación 2:1, 3:1, 4:1 o disminución 1:2).
  - Todos los resultados se etiquetan automáticamente como *«calculado a partir de la partitura»*, eximiéndose del requisito de cita documental.
- **Teoría musical griega y microtonalidad (`music.greek`):**
  - Generación determinista de tetracordos (diatónico, cromático y enarmónico con cuartos de tono / diéseis) calculando frecuencias exactas en Hz a partir de una nota base (según la división de Aristóxeno).
  - Partitura MusicXML y renderizado Verovio sin indicación de compás, cabezas de notas sin plica, barras divisorias limitadas a la separación entre géneros y notación del cuarto de tono sostenido mediante el glifo SMuFL Stein (`accidentalQuarterToneSharpStein` / `E282`).
  - Reproducción microtonal en cliente mediante Web Audio API con osciladores configurados a las frecuencias exactas.
  - Exportación de audio (WAV) de ejemplos microtonales mediante síntesis determinista PCM lineal de 16 bits a 44.1 kHz (`sintetizar_tetracordos_wav`), preservando con fidelidad matemática los cuartos de tono (~254.18 Hz para el Si con díesis) sin degradación a semitonos temperados.

## Decisión centralizada de respaldo bibliográfico y clasificación en bloque

Para evitar discrepancias entre frontend y backend sobre la validez de las fuentes:
- **Función unificada `is_bibliographic_origin`:** Centralizada en `generation/render.py`, determina de forma estricta si una evidencia cuenta como respaldo bibliográfico (`bibliografia`, `fuente_primaria`, `material académico de la carrera`). Las fuentes con origen `archivo local` o `sin_clasificar` se consideran no bibliográficas hasta su categorización formal, activando `aviso_fundamentacion` si la propuesta carece de respaldo documental verificado.
- **Enriquecimiento del run en servidor (`enriquecer_run_respaldo_bibliografico`):** El backend calcula y serializa las etiquetas de procedencia (`etiqueta_origen`, `es_bibliografico`, `synthesis_label`) antes de enviar la respuesta, eliminando recálculos redundantes o heurísticas desalineadas en el cliente web.
- **Acción masiva en Biblioteca (`POST /api/documents/batch-origin`):** La interfaz web de Biblioteca incorpora selección múltiple mediante casillas de verificación, botón para seleccionar rápidamente todas las fuentes sin clasificar y la acción en bloque «Clasificar como bibliografía» para normalizar lotes de documentos locales en un solo paso.
- **Renderizado de audio con FluidSynth opcional (`music.fluidsynth`):**
  - Detección dinámica del binario `fluidsynth` en el sistema (`fluidsynth_available`). Si está disponible junto a un SoundFont libre (ej. FluidR3 GM), expone el endpoint `GET /api/ejemplos/{id}/wav` para exportar a WAV. Si no está instalado, la opción no se muestra en la interfaz. No utiliza PyDub ni mido.
- **Grupo opcional para análisis y DSP (`[project.optional-dependencies] ntam`):**
  - Agrupa `librosa` y `pedalboard`. La aplicación funciona de manera completa e independiente sin este grupo instalado, verificando su presencia mediante `ntam_available()`.

## Fichas didácticas modulares y saneamiento del material del alumnado (`teaching/fichas.py`)

Para garantizar rigor pedagógico y eliminar contenido no contrastado en los entregables de los estudiantes:
- **Estructura modular (`config/fichas/` y `data/fichas/`):**
  - Los contenidos fijos y esquemas especializados de las materias (p. ej. *Polifonía del siglo XV*, *Antiguo Egipto*, *Nuevas Tecnologías Aplicadas a la Música*) se extraen a fichas YAML versionables (`id`, `tema`, `verificado`, `infografia`, `conceptos`, `tareas_adicionales_casa`, `bibliografia`).
  - Cada ficha nace con `verificado: false` hasta que el profesor la valida explícitamente en su espacio local `data/fichas/`.
  - Puntos dudosos de las plantillas (como atribuciones de modelos de misa, fórmulas cadenciales o preguntas de tareas) se marcan con `nota_revision` para supervisión docente sin alterar el texto original.
- **Segregación estricta docente vs. alumnado:**
  - Mientras `verificado: false`, los bloques de la ficha solo se renderizan en la guía docente (`render_pedagogy`) bajo un aviso destacado de *«Contenido de plantilla pendiente de revisión»*.
  - En el material del alumnado (`render_student` y componente web `material-alumnado.js`), cualquier bloque no verificado queda suprimido, sustituyéndose las infografías no verificadas por esquemas derivados de los ejes y objetivos reales del plan de clase.
- **Saneamiento automático del material del alumnado:**
  - Eliminación de identificadores internos de fuentes (`Fuente: S12`, `pasajes de S9`, `(S8, S10)`) en consignas y textos del estudiante, sustituidos por referencias a autor y página o por redacciones pedagógicas limpias.
  - La bibliografía y cabeceras de autor se generan dinámicamente de forma exclusiva a partir de las fuentes efectivamente citadas en las evidencias del plan, deduplicando por autor y eliminando entradas fijas no utilizadas.
  - Unificación de audiciones en un único bloque y redacción estructurada de recursos pendientes: el modelo devuelve `{ recurso, tipo: partitura | grabacion | texto | imagen | dato, pendiente: true }`. El material del alumnado los redacta según el tipo («partitura que te entregará el profesor», «grabación que escucharemos en clase», «texto que te entregará el profesor», «imagen que proyectará el profesor»); los recursos de tipo «dato» pendientes (fechas, cifras) nunca se muestran al alumnado y quedan restringidos a la guía docente.
- **Motor de presentaciones pedagógicas para el aula (`docente_ai.generation.render: render_presentation_html, render_presentation_md`):**
  - Generación determinista de diapositivas en relación de aspecto 16:9 organizadas por secuencia pedagógica: portada formal, objetivos, conceptos teóricos con puntos clave y ejemplos musicales vinculados, esquemas/modelos didácticos, audiciones activas, consignas de actividad con tiempos destacados y cierre de clase.
  - Módulo cliente interactivo (`componentes/presentacion.js`, `css/presentacion.css`): visor modal integrado con modo de pantalla completa nativo, navegación completa por teclado (`←`, `→`, `Espacio`, `F`, `Esc`), atajos táctiles y barra de progreso.
  - Endpoints de exportación en el servidor: `/api/runs/{id}?presentation=1` genera HTML autónomo (100% offline, utilizable sin servidor ni conexión) y `&format=md` genera diapositivas en Markdown delimitado por `---` para Marp, Slidev y Obsidian, con soporte de impresión apaisada a PDF.

## Creación flexible de propuestas y gestión de calendario (`docente_ai.agents.pedagogy`)

- **Desacoplamiento de calendario y sesiones:** `context_for` no bloquea la generación cuando la fecha elegida carece de sesión programada en el horario del grupo. Devuelve un contexto con sesión desvinculada (`unlinked: True`) y advertencia pedagógica clara, permitiendo preparar clases en días festivos, domingos o sin fecha fija.
- **Asignación y edición de materias en propuestas:** Los endpoints `POST /api/runs/{id}/subject` y `POST /api/runs/{id}/title` permiten actualizar interactivamente la materia y el título desde la cabecera del visor de propuestas, sincronizando la persistencia en `generation_runs` y actualizando en tiempo real la clasificación visual en la interfaz.
- **Normalización ortotipográfica y versionado de títulos:** `docente_ai.teaching.terms` corrige acentuación habitual (*Polifonía*, *Teoría*, *Música*, *Armonía*...) y espacios anómalos previos a signos de puntuación sin alterar nombres propios. La migración de esquema 10 recalcula dinámicamente los títulos en base de datos para todas las propuestas que no cuenten con edición manual explícita.
- **Aislamiento riguroso del banco de evaluación:** `scripts/run_eval.py` opera obligatoriamente sobre una réplica temporal de la base de datos en un directorio aislado (`tmp_path`), garantizando que ninguna ejecución de benchmark o evaluación automatizada contamine `data/docente.sqlite3`.
- **Saneamiento automático de ejecuciones interrumpidas (`cleanup_stale_runs`):** Al arrancar la aplicación (tanto al instanciar `Workspace` como durante el ciclo de vida ASGI de `create_app`), cualquier ejecución que haya permanecido en estado `running` durante más de 30 minutos se transiciona automáticamente a `failed` con el motivo `interrumpido` y fecha de finalización registrada, evitando bloqueos o estados pendientes residuales.
- **Teoría musical calculable y reproducción microtonal (`music.greek`, `teaching.score_resolver`):**
  - Detección determinista de peticiones teóricas (`es_peticion_teoria_calculable`): cuando el plan docente requiere tetracordos, géneros (diatónico, cromático, enarmónico con diesis/cuartos de tono), escalas o modos griegos, el sistema resuelve la petición sin consultar repositorios externos.
  - Generación de partitura MusicXML determinista con `music21` (`generar_partitura_tres_generos_musicxml`) que codifica el tetracordo descendente mi–si en compás 1 (Diatónico: Mi-Re-Do-Si), compás 2 (Cromático: Mi-Do#-Do-Si) y compás 3 (Enarmónico: Mi-Do-Si+diesis-Si).
  - Previsualización dual en servidor mediante `verovio` (partitura tradicional) y Piano Roll SVG adaptado (`render_pianoroll_svg`).
  - Reproducción microtonal sintetizada en cliente mediante Web Audio API con frecuencias exactas calculadas en Hz (329.63, 293.66, 261.63, 246.94, 277.18, 254.18), sincronizando el cursor del piano roll y marcada inequívocamente con el distintivo *«✓ Calculado a partir de la teoría»*.
- **Normalización y edición de autores de fuentes (`teaching.terms`, `library`):**
  - Filtro ortotipográfico de autores (`normalize_author_display`, `KNOWN_AUTHORS_MAP`): estandariza mayúsculas y acentuación canónica (*Aristóxeno, Hefestión, Ptolomeo, Willi Apel, Ralph T. Daniel, Fuensanta Garrido Domené*) en cabeceras de material del alumnado, citas y bibliografía sin alterar los metadatos almacenados en la base de datos.
  - El endpoint `POST /api/documents/{id}/metadata` permite actualizar interactivamente el autor y título de cualquier documento desde la interfaz de Biblioteca.
- **Corrección de capas de texto digital de baja calidad (`library.parsers: corregir_erratas_i_l`):**
  - Detección y corrección sistemática de confusiones habituales de escaneo/OCR entre 'I' mayúscula y 'l' minúscula (tales como *lastian* -> *Iastian*, *lonian* -> *Ionian*, *lastio* -> *Iastio*) tanto en documentos OCR escaneados como en PDFs con capa digital directa.
  - Preservación estricta del texto original en el localizador del fragmento (`texto_ocr_original` y `ocr_correcciones_i_l`), garantizando trazabilidad y auditoría completa de los pasajes documentales.
- **Presentación unificada de recursos tipados:**
  - `format_teacher_resource` y `formatPedagogyResource` aseguran que los recursos estructurados se rendericen como `"recurso — pendiente, tipo"` (p. ej. *«Partitura del Epitafio — pendiente, partitura»*) en la vista web, PDF y Markdown de la guía docente, eliminando cadenas crudas u objetos no serializados.

## Componentes didácticos deterministas y desarrollo de contenidos del alumnado

Para enriquecer el material del estudiante con gráficos rigurosos sin depender de alucinaciones del LLM, separando estrictamente lo calculado (teoría de proporciones y alturas acústicas) de lo factual (autores, fechas, obras y definiciones):
- **Generación determinista en servidor (`music.didactic`):**
  - El código Python calcula y renderiza directamente en SVG vectorial matemático 5 componentes didácticos fundamentales:
    1. `tetracordos`: división mi–si en los géneros diatónico, cromático y enarmónico (cuartos de tono), con glifo microtonal exacto y conmutación entre afinación pitagórica y temperada (12-TET).
    2. `gran_sistema_perfecto`: diagrama de alturas (sin falso pentagrama) de 15 notas desde Proslambanómenos (La2) hasta Nete hyperbolaion (La4), con subtítulo canónico (*dos pares de tetracordos conjuntos separados por una disyunción, más el proslambanómenos; synemmenon como tetracordo conjunto alternativo*), corchetes estructurales de tetracordos y disyunción 9:8, 15 tarjetas interactivas completas con afinación pitagórica y temperada, y reproducción secuencial.
    3. `monocordio`: cuerda acústica dividida en razones exactas 1/2 (octava, *diplásion* 2:1), 2/3 (quinta, *hemiólion* 3:2) y 3/4 (cuarta, *epítriton* 4:3 a 293,33 Hz exactos), con selector de afinación y síntesis Web Audio.
    4. `escalera_intervalos`: comparación proporcional en cents de los tres géneros a escala exacta y visualización del pyknon.
    5. `linea_temporal`: eje cronológico proporcional de siglos (a. C. / d. C.) construido dinámicamente con los autores y fechas de las fuentes documentales de la propuesta (Platón, Aristóteles, Aristóxeno, etc.), con distribución anticolisión escalonada en 4 niveles para evitar todo solapamiento. Si un autor solicitado no cuenta con fuente en la biblioteca, se marca explícitamente como `[sin fuente en la biblioteca]` en la guía docente y se omite en el material del estudiante.
  - El modelo de lenguaje únicamente puede solicitar su inclusión mediante el campo estructurado `didactic_components: [{tipo, parametros, actividad}]`. El validador rechaza cualquier intento de devolver SVG, HTML o pentagramas desde el LLM.
- **Insignia «✓ Calculado a partir de la teoría» reservada a lo matemático:**
  - Solo los componentes derivados de proporciones o estructura de alturas (`tetracordos`, `gran_sistema_perfecto`, `monocordio`, `escalera_intervalos`) llevan la insignia `calculado_teoria: true`. La línea temporal es factual (`calculado_teoria: false`) y se rotula como «Eje histórico y fuentes».
- **Glosario factual mediante fichas no verificadas (`config/fichas/glosario_griego.yaml`):**
  - Los términos técnicos (*phthongos, diastema, systema, díesis, ditono, sinaphe, diazeuxis, proslambanómenos, mese*) se gestionan mediante una ficha temática con `verificado: false`. Mientras no sea verificada por el docente, sus conceptos se muestran exclusivamente en la guía docente (`render_pedagogy`) para su revisión y nunca se publican en el material del alumnado.
- **Desarrollo analítico de contenidos:**
  - La propiedad `student_summary` se amplía de un esquema sintético a una explicación desarrollada de uno a tres párrafos, conectada con el gráfico didáctico correspondiente y el nivel del grupo.
- **Resolución determinista por requisito y ámbito (`config/componentes_por_tema.yaml`):**
  - La asignación de componentes didácticos actúa estrictamente por requisito en `rag.planning: extract_requirements` y `asignar_ejecutor_requisito`. Se elimina cualquier inyección global post-generación para evitar mezclas de temas. Cada componente valida su ámbito cronológico y estilístico y sus parámetros específicos.
- **Partituras y teoría integradas en el material del alumnado (`studentDocumentHTML`):**
  - Las peticiones resueltas del catálogo verificadas o calculadas a partir de la teoría se renderizan directamente en la actividad que las utiliza (`activity_title`), mostrando el SVG procesado con Verovio junto a la consigna y entregable.
  - El resolvedor nunca permite que un ejemplo de teoría usurpe una obra concreta (como el Epitafio de Seikilos); las obras concretas no disponibles quedan con `status: 'sin_resolver'` y motivo `'obra concreta no disponible'`.
  - La importación de MusicXML permite al docente certificar el ejemplo (`verificado: true`) y detallar su fuente bibliográfica. Si la partitura incluye una segunda línea lírica (`verse n="2"`) con notación alfabética griega antigua, el servidor la desplaza sobre el pentagrama (`transform="translate(0, -1650)"`) con estilo destacado.
- **Coherencia actividad–recurso y avisos en vista del profesor:**
  - Si una actividad cita una partitura o notación sin que exista aún el recurso verificado, la vista del docente genera un aviso visible de advertencia («⚠️ Actividad X sin material: falta la partitura…»).
- **Impresión asíncrona garantizada:**
  - `printStudentDocument` sincroniza la renderización de todos los elementos visuales (Verovio y SVG) mediante `Promise.all` sobre las promesas de carga antes de clonar el contenido e invocar `print()`. `print.css` protege la visibilidad de contenedores y elementos vectoriales.

## Asignación de ejecutor por requisito y resolución previa al LLM

Para garantizar que cada indicación del profesor se resuelva deterministamente por quien está capacitado para cumplirla y nunca se entregue en silencio una propuesta incompleta:
- **Enum cerrado de ejecutores (`rag.planning: EJECUTORES_VALIDOS`):**
  - Cada requisito extraído recibe un ejecutor específico:
    1. `texto_fuentes`: redactado por el LLM a partir de pasajes autorizados de la biblioteca.
    2. `componente_calculado`: generado mediante funciones matemáticas exactas (`tetracordos`, `gran_sistema_perfecto`, `monocordio`, `escalera_intervalos`).
    3. `partitura_obra`: repertorio musical resuelto exclusivamente desde el catálogo de ejemplos verificados por el profesor (`verificado: true` con `verificado_por` y timestamp ISO `verificado_en`).
    4. `analisis_sobre_partitura`: cálculo musical con `music21` (ámbito, grados del Gran Sistema Perfecto, nota final, tetracordos activos) derivado de una partitura verificada.
    5. `linea_temporal`: eje cronológico de autores y tratados derivado de los pasajes citados y `config/fichas/cronologia_autores.yaml`.
    6. `actividad`: diseño metodológico de aula y ejercicios prácticos.
  - Las reglas deterministas de `config/componentes_por_tema.yaml` se aplican por requisito (no por tema global): p. ej. representar notacionalmente tetracordos o el Gran Sistema Perfecto asigna de forma imperativa `componente_calculado`.
- **Resolución previa y registro de fulfillment (`teaching.fulfillment`):**
  - Antes de invocar al modelo de lenguaje, `generation.service` resuelve los requisitos que no dependen de redacción libre:
    - Componentes interactivos y cálculos de partitura quedan resueltos y guardados en `result.fulfillment`: `[{requirement_id, ejecutor, estado: 'cumplido'|'pendiente_profesor'|'sin_fuentes', artefacto_id, falta}]`.
    - Si no existe partitura verificada en el catálogo para una obra solicitada (p. ej. *Epitafio de Seikilos*), el requisito queda en `estado: 'pendiente_profesor'` indicando la falta explícita.
- **Redacción guiada y cobertura en validación (`agents.pedagogy`):**
  - Los recursos resueltos se pasan al modelo como `recursos_disponibles` (`id` + qué muestra cada uno) para que el texto remita a ellos y las actividades trabajen directamente sobre sus figuras.
  - En la validación de `coverage`, cualquier requisito con fulfillment cumplido cuenta automáticamente como `cubierto` sin exigir claims ni citas textuales artificiales, prohibiendo que el validador o el modelo lo degraden a `parcial`.
- **Pantalla interactiva «He entendido esto» y flujo de regeneración:**
  - `preview_requirements` deduce `subject` desde el `group` seleccionado cuando no se pasa explícitamente, y consulta en SQLite mediante `eligible(...)` si existen fuentes autorizadas para esa materia. Cuando las hay, `resolver_fulfillment_requisitos` asigna a los requisitos `texto_fuentes` el estado `pendiente_busqueda` (*«Buscar en fuentes»*), reservando `sin_fuentes` para materias sin documentos autorizados o tras la recuperación semántica (donde también reconoce cualquier pasaje etiquetado con `requirement_id`, incluidas fuentes en otro idioma).
  - Antes de iniciar la generación (o al pulsar «Regenerar» en una propuesta previa), la interfaz despliega un modal interactivo donde el docente puede:
    - Modificar la redacción de cada requisito (conservando `cita_profesor` en `data-cita` al confirmar o refrescar).
    - Cambiar el ejecutor asignado mediante un selector desplegable con las 6 opciones.
    - Eliminar o añadir requisitos atómicos (heredando `pendiente_busqueda` cuando la materia dispone de fuentes).
    - Importar directamente MusicXML al catálogo docente con título y compositor precargados para requisitos que requieran partitura.
  - La acción de regenerar preserva íntegra la propuesta anterior en la base de datos y genera una nueva propuesta con identificador `run_id` independiente.

## Estructura del material del alumnado por requisitos y límites de extensión

Para maximizar la claridad didáctica y evitar entregas silenciosas con lagunas de contenido:
- **Estructura del documento del alumnado (`studentDocumentHTML`):**
  - El cuerpo se genera en el orden exacto de los requisitos del profesor (`run.result.requirements`).
  - Cada requisito constituye una sección pedagógica numerada con su título en lenguaje de alumno, su artefacto visual (componente SVG calculado, partitura Verovio o línea temporal), 2–3 frases de texto explicativo (máximo 60 palabras) y la cita correspondiente.
  - Desaparecen las secciones fijas antiguas («Contenido teórico de las fuentes», «Esquema gráfico y estructuras», «Conceptos obligatorios»). El glosario verificado se integra como recuadro lateral dentro de la sección donde se emplean los términos.
- **Límite de 60 palabras por bloque:**
  - El modelo sintetiza cada claim en un `student_summary` directo de máximo 60 palabras; la versión íntegra queda preservada para la guía docente.
- **Transparencia y control de requisitos no cumplidos:**
  - Si un requisito está en `pendiente_profesor` o `sin_fuentes`:
    - La vista del docente muestra un panel rojo de advertencia superior detallando los requisitos faltantes (con acceso directo a «Importar MusicXML» si falta partitura) y las actividades de clase afectadas.
    - El material del alumnado omite la sección incompleta en lugar de generar texto genérico de relleno.
    - Las actividades asociadas a recursos pendientes se marcan para el alumnado como «Material que te entregará el profesor».
    - La exportación e impresión a PDF solicita confirmación explícita al docente alertando de los requisitos omitidos.
- **Contenidos temáticos desacoplados en fichas (`config/fichas/`):**
  - Se eliminan las comprobaciones ad-hoc por tema en la interfaz (`isPolyphony`, `isEgypt`, etc.), gestionándose las audiciones, infografías y conceptos de forma modular desde sus respectivas fichas verificadas.

## Aislamiento de periodos, validación de ámbito por componente y descomposición atómica

Para evitar que propuestas de un periodo histórico incorporen conceptos, autores o artefactos anacrónicos (p. ej. mezclar teoría griega antigua o polifonía del siglo XV en propuestas del Renacimiento tardío o siglo XVI):
- **Validación de ámbito y parámetros en componentes didácticos (`music.didactic`):**
  - Cada componente didáctico define un ámbito cronológico y estilístico en `config/componentes_por_tema.yaml`. Los componentes matemáticos de la Antigüedad (`tetracordos`, `gran_sistema_perfecto`, `monocordio`) se restringen exclusivamente a la Antigüedad y Teoría Medieval.
  - Los resolvedores validan estrictamente sus parámetros: si un componente no puede representar lo pedido o sus parámetros son inválidos (p. ej. intervalos desconocidos), devuelve `estado: 'descartado'` con `motivo_descarte` visible en la guía docente y nunca cae a contenidos por defecto.
  - `linea_temporal` respeta estrictamente los años de inicio/fin y los hitos del modelo o autores citados en la propuesta dentro de ese rango, sin arrastrar autores clásicos fuera de época: tanto si `topic`/`subject`/`periodo` o `inicio >= 1000` como si los títulos de `claims` o `evidence` (sin contexto explícito de Antigüedad/Edad Media) presentan marcadores de periodos posteriores (`_detectar_periodo_posterior`), `construir_hitos_linea_temporal` no extrae `FIGURAS_HISTORICAS_GRIEGAS` desde pasajes o fuentes (descartando el componente si no hay hitos fechados de la época).
  - Las fechas que propone el modelo en `hitos` nunca se marcan como verificadas (`cronologia_verificada` es exclusivo de la ficha de cronología verificada por el profesor). `_fuente_que_documenta_hito` las da por documentadas solo si un pasaje citado contiene el año junto al nombre; en ese caso la fuente mostrada es la de ese pasaje, nunca la que escriba el modelo. Las demás quedan `sin_fuente` (`origen: modelo`): la guía docente las muestra con «[sin fuente]», el material del alumnado las omite y el componente devuelve `verificado: false` con `hitos_sin_fuente`.
  - Además, al servir una propuesta o cualquiera de sus exportaciones (`GET /api/runs/{id}`, `?student=1`, `?download=1`, `?presentation=1`), `_re_resolver_componentes_didacticos` (`web.app`) vuelve a resolver los componentes con el contexto completo (`topic`, `subject`, `periodo`) y excluye los descartados de `resolved_didactic_components` (y los renderizadores filtran defensivamente `estado != 'descartado'`), corrigiendo al vuelo ejecuciones ya guardadas en SQLite.
  - `escalera_intervalos` resuelve proporciones justas o pitagóricas para listas de intervalos con nombre, sin introducir tetracordos griegos salvo que se soliciten explícitamente.
- **Supresión de la inyección global post-generación:**
  - Se elimina cualquier enriquecimiento indiscriminado post-generación por palabras clave globales. La asignación de componentes actúa exclusivamente por requisito previo en `extract_requirements`.
- **Fichas por periodo y tema declarados (`teaching.fichas`) y guardas de siglo XV:**
  - Las fichas temáticas declaran su ámbito cronológico (`periodo`) y tema. `listar_fichas_aplicables` combina `periodos_incompatibles` explícitos con exclusiones automáticas derivadas de `periodo` (`_periodos_incompatibles_por_periodo`) y limpia numerales romanos de monarcas/papas/divisiones (`_limpiar_numerales_no_siglo`) antes de evaluar patrones, evitando que «Luis XV» o «siglo XVI» activen erróneamente `polifonia_xv`.
  - Tanto `is15thCenturyPolyphony` (`audiciones.js`) como `_is_15th_century_topic` (`render.py`) exigen `siglo`/`s.` antes de `xv`, retiran disparadores ambiguos (`cantus firmus`, `paráfrasis`, `parodia`) y bloquean contextos posteriores (`Barroco`, `Rococó`, `Luis XIV/XV/XVI`, `Lully`, `Couperin`, `siglo XVI`–`XXI`, etc.) salvo mención explícita a compositores del siglo XV.
  - La pantalla «He entendido esto» presenta al profesor las fichas temáticas aplicables con casillas interactivas para desmarcarlas antes de generar.
- **Descomposición atómica de requisitos y cita literal obligatoria:**
  - `extract_requirements` genera un requisito atómico por cada contenido, forma, autor o grupo, contexto y técnica que nombre el profesor, prohibiendo copiar el tema o criterios enteros como descripción. `fulfillment` garantiza un estado cerrado y trazable en todos los requisitos.
  - Se eliminan por completo las listas fijas de requisitos escritas a mano (plantillas Seikilos/XVI). Ningún requisito contiene compositores, obras o conceptos no solicitados por el profesor en su texto.
  - Cada requisito incluye obligatoriamente `cita_profesor`: fragmento literal (subcadena exacta) del texto del profesor del que surge. Si el fragmento no aparece en el texto del profesor, el requisito se rechaza.
  - Si el modelo de lenguaje sugiere compositores o conceptos adicionales para enriquecer la unidad, estos se aíslan como «sugerencias» opcionales separadas y el docente decide si incorporarlos en «He entendido esto».
  - Extracción con LLM robusta: presupuesto ampliado (`max_output_tokens >= 1500`), reintento automático con mensaje correctivo si el JSON es inválido y registro explícito de error en logs.
  - Ante fallo definitivo del LLM tras el reintento, el sistema no recurre a plantillas inventadas: la pantalla «He entendido esto» despliega el aviso «No he podido descomponer tus indicaciones» con el texto del docente dividido por frases para su edición interactiva.






## Secciones de teoría y repertorio real (pedagogy:11)

La propuesta se organiza en **secciones de teoría**: cada `claim` lleva `title`, `text` (explicación
desarrollada para el profesor), `student_summary` (explicación para el alumnado), `key_points` (ideas
clave) y `example_ids` (ejemplos musicales que la ilustran). Las citas siguen el mismo contrato de
`quote_XXX`, pero la guía del profesor ya no las muestra tras cada párrafo: cada sección lleva números
de nota y los pasajes completos se agrupan al final («Notas y fuentes»). La cobertura de requisitos pasa
a un bloque plegado de «Control de calidad»; el panel rojo de requisitos no cumplidos se mantiene arriba.

**Repertorio real.** `docente_ai/music/repertorio.py` indexa obras del corpus libre de music21
(misas de Palestrina, canciones y motetes de Josquin, madrigal de Lusitano, trecento y Ars nova). El
índice (`music/datos/repertorio_corpus.json`) solo contiene metadatos leídos de los propios archivos;
se regenera con `construir_indice_corpus()`. Antes de generar, `build_prompt` envía al modelo un
`repertorio_disponible` con las obras cuyos compositores aparecen en el tema, las indicaciones o los
pasajes recuperados. El modelo elige por `catalog_id`; el resolvedor toma compositor, obra y
movimiento del archivo (nunca de la petición), amplía el fragmento hasta que han entrado todas las
voces y calcula con music21 el orden de entrada y la proporción de ataques simultáneos. Estas obras se
muestran al alumnado como «Edición: corpus libre de music21»; un `catalog_id` inexistente deja la
petición sin resolver. La colección de madrigales de Monteverdi del corpus queda fuera por su texto OCR.

## Elementos visuales de estudio (pedagogy:12)

`visualizations` admite, además de `sequence`, `relationship` y `table`, dos tipos estructurados:

- **`timeline`** (cronología de época): cada item lleva `start` (año entero; negativo, a. C.), `end` opcional y
  `lane` (`contexto` para reinados, periodos o instituciones; `persona`; `obra`; `acontecimiento`). Admite hasta 16
  hitos. `validation._validar_cronologia` exige años enteros coherentes (`ano_entero` admite `'1636'` y `1636.0`) y
  asigna `acontecimiento` por defecto. En el último intento (`retry=False`), `pedagogy.validate` convierte en
  `sequence` una cronología con algún hito sin año válido (`cronologia_con_anos`) y lo anota en `warnings`.
- **`comparison`** (cuadro comparativo): `columns` con 2-4 elementos que comparar y, en cada item, `values` con un
  texto por columna. `validation._validar_comparacion` comprueba la cardinalidad.

`repair.sanitize`, que se aplica a las respuestas de proveedores remotos antes de validar, admite `columns` en el
esquema y `start`, `end`, `lane` y `values` en sus items. Los campos opcionales solo se conservan en su tipo y los nulos se eliminan; los esquemas básicos no cambian. En el
esquema de respuesta del agente pedagógico son propiedades opcionales; el contrato de evidencias es el mismo de
cualquier esquema. Las cronologías de épocas posteriores a la Edad Media ya no usan el componente determinista
`linea_temporal`, reservado a los tratadistas antiguos y medievales.

Al servir o exportar una propuesta, `render.marcar_fechas_documentadas` recorre los hitos y los marca con
`fecha_documentada` y `fuente_fecha` usando `music.didactic.fuente_que_documenta_hito`: el año y el nombre (una
palabra de cuatro o más letras o un ordinal romano) deben figurar en la misma cita de la propuesta. El navegador
dibuja la cronología en SVG (`componentes/visuales.js`: bandas de contexto, barras de vida, puntos de obras y
acontecimientos, con reparto en filas para que no se solapen) y una lista con los detalles; en la guía las fechas
sin fuente aparecen atenuadas y con aviso, y el material del alumnado, las diapositivas y el Markdown del alumnado
solo incluyen las documentadas. El Markdown del profesor representa la cronología como tabla con la marca «fecha
sin fuente en la biblioteca» y el cuadro comparativo como tabla de varias columnas (`render.lineas_markdown_visual`).

## Servicio de fondo persistente y acceso remoto vía Tailscale

Para permitir el uso continuo de Arkhé desde dispositivos externos (como tabletas Android o iPad) mientras el Mac permanece encendido:
- **Lanzador LaunchAgent (`deploy/com.sdcarr.arkhe.plist`)**: Define un agente de usuario en macOS gestionado por `launchd`. Se activa al inicio de sesión (`RunAtLoad: true`) y se mantiene supervisado con reinicio automático (`KeepAlive: true`).
- **Enlace de red (`--host 0.0.0.0 --port 8765 --no-browser`)**: El servidor ASGI/uvicorn se enlaza a todas las interfaces disponibles en la máquina. Esto permite que tanto el navegador local (`127.0.0.1`) como los dispositivos autorizados en la malla privada Tailscale (`100.64.0.0/10` o dominios `.ts.net`) se conecten sin reconfigurar direcciones dinámicas.
- **Validación de host y orígenes**: El middleware `LocalOnly` valida las cabeceras `Host` y `Origin` aceptando direcciones loopback, privadas y el rango CGNAT de Tailscale, conservando la protección contra orígenes no autorizados y el aislamiento por token de sesión.

### Integración de Gemini

El preset `gemini` reutiliza el transporte compatible con OpenAI en
`https://generativelanguage.googleapis.com/v1beta/openai`, con `json_object` por defecto
y sin streaming (`streaming: False`, enviando `stream: false` para evitar cierres prematuros de la capa SSE compatible al emitir JSON, conservando progreso por etapas, cancelación cooperativa, reparación y validación exacta de citas). Sugiere `gemini-3.8-flash`, `gemini-3.6-flash` y `gemini-3.5-flash`, y permite introducir otro
modelo compatible. Si el usuario selecciona explícitamente `json_schema` en Ajustes,
`_adaptar_esquema_gemini` copia y sanea solo el esquema enviado en `response_format`
(retira `additionalProperties` y cotas `minLength`/`maxLength`/`minItems`/`maxItems`,
traduce `const` de cadena a `enum` tipado y el resto de `const` a su tipo básico sin `enum`,
asegura `type: 'string'` en enumeraciones de texto, retira enumeraciones no cadena como
las de enteros en `selector_schema`, omite o simplifica objetos vacíos como `parametros`,
y colapsa uniones multifuente de evidencias `anyOf` con más de 1 fuente o más de 16 citas
en un objeto plano con `source_id` enumerado), enviando `json_schema` sin `strict: True`
y sin alterar `pedagogy.RESPONSE_SCHEMA` ni el
contrato compacto del mensaje de sistema (`RESOURCE_ITEM_SCHEMA` declara también `'type': 'string'` en `tipo`). Para modelos Gemini 2.5 y 3+, envía
`reasoning_effort` (`low` con `think=False` o `high` con `think=True`, evitando
`'none'` y `'minimal'` por incompatibilidad con `gemini-3.8-flash`) y en Gemini 3+ omite `temperature: 0.0` para
evitar bucles repetitivos. Las etapas auxiliares (`planning.py`) reservan margen de
salida ampliado para Gemini (`3072` en extracción de requisitos, `2048` en
planificación de consultas y `max(2048, 24 * N + 1024)` en relevancia, además de
auditar `fallback_batches`) y evitan reintentos ante errores no recuperables de proveedor exponiendo `error_detail` al diálogo «He entendido esto». Al guardar proveedor remoto desde Ajustes (`save_models`),
`max_output_tokens` sube al menos a `4096` en `generation.yaml` y `8192` en
`pedagogy.yaml` (y se acota a `<= 1536` al volver a Ollama local para respetar `num_ctx`),
mientras `ajustes.js` conserva el formato seleccionado explícitamente.
La clave oficial de Google AI Studio (compatible con créditos de Google AI Pro, nunca
OAuth de consumo) se resuelve como `gemini_api_key` en el Llavero o mediante
`DOCENTE_AI_GEMINI_API_KEY`; no se guarda en YAML. La residencia declarada es
`desconocida`, sin atribuir una garantía UE al endpoint global. El consentimiento
queda ligado al proveedor, endpoint, modelo y formato, igual que en los demás
proveedores. No cambia la recuperación local, la exclusión del diario, la
validación exacta de citas ni la aprobación del profesor. El piloto servidor
continúa restringido a Mistral UE. No se añaden SDK ni orquestación multiagente.

### Diagnóstico de rechazos de Gemini

Ante un HTTP 400 o 404 (tanto si el cuerpo viene como objeto JSON o como array JSON `[{"error": ...}]`), el adaptador clasifica el rechazo mediante `_clasificar_http_error` distinguiendo clave inválida, condiciones de acceso
del proyecto, parámetro de razonamiento (`reasoning_effort`/`thinking`), esquema de
salida rechazado y modelo no admitido o no encontrado cuando Google identifica esos
motivos, dejando constancia en logs solo de metadatos seguros (`status` y `reasons`). Muestra instrucciones en castellano, sin incluir el
mensaje original del proveedor, que podría contener datos privados. Los rechazos 400 y 404 no se reintentan
automáticamente, excepto una única degradación controlada de `response_format=json_schema` a `json_object` (tanto en `_request` como en `generate_stream`) cuando Gemini devuelve HTTP 400 por rechazo de esquema; el resto de rechazos 400/404 y un segundo 400 tras degradar propagan el error de inmediato. La validación local de citas sigue siendo obligatoria aunque se utilice
`json_object`. Un 400 sin motivo reconocible se presenta como parámetros rechazados, sin
atribuirle una causa no confirmada. El mismo diagnóstico se aplica con y sin streaming.
Asimismo, `generate_stream` y `_validate` toleran cierres sin `finish_reason` (o con `delta: null` final) cuando el objeto JSON está sintácticamente completo —preservando siempre la validación estricta del contrato y de las citas—, clasifican eventos `error` embebidos en el flujo SSE sin registrar ni exponer mensajes privados, y distinguen cortes prematuros vacíos (reintento único de transporte) de respuestas truncadas (`GenerationLengthError` si hubo `[DONE]`, o `NetworkError` sin reintento con aviso de texto parcial si la conexión se cerró antes de completar el JSON).

### Borradores de exámenes

En Asistente puede elegirse consulta documental o examen de desarrollo, respuesta
corta o tipo test, con entre 1 y 10 preguntas. El encargo solicita una sección para
el alumnado y un solucionario docente; en test solicita cuatro opciones y una
correcta. Reutiliza generación, recuperación y validación de citas existentes.
La modalidad y cantidad se validan antes de generar; el cumplimiento pedagógico
del borrador requiere revisión docente. Ambas secciones aparecen en el mismo
resultado: deben separarse antes de distribuirlo. No hay corrección automática
ni garantía automática de número de preguntas o de unicidad de la respuesta.

Las próximas sesiones de propuestas conservan la fecha local del calendario al
construir el valor del selector; no convierten la medianoche a UTC. El avance
entre días utiliza fechas de calendario para respetar cambios de horario.

Las interrupciones remotas distinguen tiempo de espera, indisponibilidad del
proveedor y pérdida de conexión. Ante HTTP 429 o 5xx antes de recibir texto (por
ejemplo, el 503 de Gemini cuando su modelo está saturado) se hacen hasta dos
reintentos, esperando 2 y 6 segundos; si el proveedor envía `Retry-After`, se
respeta hasta 30 segundos, y si pide más se avisa sin esperar. La espera se puede
cancelar y el progreso muestra «reintento 1 de 2». Ante tiempo agotado o errores
de conexión se permite un único reintento. Tras recibir texto no se repite la
petición ni se guarda un resultado parcial como válido.

### Auditoría reproducible de clases CSS

`scripts/auditar_clases_css.py` compara las clases de `index.html` y los módulos JS
(atributos, `className` y `classList.add/toggle/remove`) con los selectores de
`static/style.css` y `static/css/`. Las clases calculadas se comprueban por prefijo.
La constante `GANCHOS` explica individualmente las excepciones de comportamiento;
`tests/test_css_clases.py` impide introducir clases sin regla ni justificación.

Los esquemas documentados conservan su HTML `strong`/`span` y comparten estilos
en guía, material del alumnado e impresión. El smoke conserva Egipto para impresión
y utiliza la propuesta pedagogy:11 sintética solo en la guía abierta. Las pruebas de navegador usan un esquema
sintético de `tests/fixtures/propuesta-secuencia.json`; capturan la propuesta abierta
en ambos tamaños y el viewport móvil tras desplazarse. `confirmar()` resuelve una
promesa a `true` exclusivamente mediante la acción afirmativa y restaura el diálogo
anterior cuando lo hay. Las pruebas de consentimiento interceptan las peticiones y
comprueban el rechazo ante cierres y fallos sin abrir conexiones de red.

El planificador semanal del smoke recibe la misma fecha fija que la agenda y el navegador.
Sus fichas se cargan exclusivamente desde fixtures temporales; cualquier verificación se
realiza mediante el botón de la UI y registra la identidad y la fecha en esa copia.
La guía de propuestas antiguas ocupa el bloque 02 antes de las actividades, conservando
sus fuentes y su texto original. El marco histórico de Egipto admite texto, listas y objetos
estructurados; se convierte a texto legible y se escapa antes de insertarlo en HTML.

Las referencias aprobadas abarcan doce capturas existentes y tres nuevas: propuesta
abierta en ambos perfiles y viewport móvil tras el desplazamiento. La impresión
conserva Egipto y las cinco tarjetas 1A, 1B, 2, 3 y 4. `scripts/check_ui_local.py`
permite limitar las actualizaciones con `--update-views`; el registro por captura,
con dimensiones y motivo, está en `tests/ui_baseline/arkhe-diferencias.md`.
La ejecución normal compara las capturas generadas con las referencias sin modificarlas.

Al guardar el motor se ofrece inmediatamente la autorización explícita del
proveedor principal si está pendiente. Antes de consultar se refresca el destino
guardado para evitar utilizar un consentimiento obsoleto de otra pestaña.

DeepSeek ofrece `deepseek-flash` y `deepseek-v4-pro`. Al cargar ajustes antiguos,
Arkhé actualiza `deepseek-chat` a Flash y `deepseek-reasoner` a Pro, tanto en
el destino principal como en la reserva. El cambio de modelo requiere autorizar
el nuevo destino y conserva la clave del Llavero. El botón «Generar propuesta»
de la revisión de requisitos comprueba el consentimiento vigente también al
regenerar. Guardar el proveedor solo comprueba el modelo de embeddings si se cambia.

## Armazón y capas CSS (refactor Hoy y Clases)

`static/style.css` declara el orden de capas `tokens, base, legado, armazon, vistas` e
importa cada hoja en la suya. Las hojas anteriores van todas en `legado`, de modo que
el armazón nuevo nunca necesita `!important` para ganarles. `css/tokens.css` añade
tokens semánticos (`--fondo`, `--panel`, `--texto`, `--acento`, `--ok`…) definidos con
`light-dark()`, y los tokens antiguos (`--paper`, `--ink`, `--green`…) también tienen
pareja oscura. El armazón usa `color-scheme: dark`; `.papel` (propuesta abierta), los
diálogos y `@media print` fuerzan `color-scheme: light`, así que el mismo CSS heredado se
ve oscuro en las vistas y claro en los documentos. Los colores literales que quedan en las
hojas heredadas se sustituyen por tokens o por `light-dark()` al tocarlas.

Rutas (`state.js`): `VISTAS` lista las válidas, `REDIRECCIONES` reescribe las antiguas
(`diario → clases`) y `SECCION` indica qué entrada del carril ilumina cada subvista
(`propuestas → clases`, `asistente → biblioteca`). `vistas/hoy.js` solo compone datos
de `agenda` y `planner` del estado y reutiliza los manejadores existentes
(`data-prepare-session`, `data-feedback-session`, `data-session-record`, `data-run`,
`data-presentation-run`). `vistas/clases.js` pinta Clases › Semana a partir de `planner`,
guarda en `store.claseGrupo` y `store.claseSesion` el filtro y la sesión del inspector, y
es la dueña de la navegación de semanas (`planner-prev`, `planner-next`, `planner-today`
y el cambio de `.planner-date-input`). `vistas/diario.js` conserva el historial y los
diálogos de registro. `vistas/propuestas.js` agrupa el listado por grupo y envuelve la
propuesta abierta en `.papel`, que fuerza `color-scheme: light` para que el documento
conserve tokens y estilos heredados. `componentes/sesiones.js` reúne lo que comparten Hoy y Clases:
`tramo`, `momento`, `estadoPropuesta`, `estadoSesion` y `buscarSesion`, que busca en la
semana del planificador y en la agenda del día. El inventario de paridad del refactor está
en `docs/parity.md`.
