# Resultado del encargo 01: latencia y reparación

Solo se ha trabajado en el encargo 01. Sin dependencias nuevas ni cambios en
`uv.lock`. No se ha ejecutado la evaluación real ni accedido a la biblioteca del
profesor o a configuraciones reales.

## Antes y después

La referencia real aportada en el encargo es de unos 108 s para Seikilos, con
53–68 s anteriores a redacción, 26–27 lotes y 2–3 generaciones completas. El tiempo
real posterior está **pendiente**: requiere que el profesor ejecute el banco con su
biblioteca y proveedor. La evaluación sin conexión no permite afirmar que ese
caso real haya reducido su tiempo a la mitad.

Se ha comparado el `rerank` anterior de la revisión `8a4095d` con el actual, usando
los mismos 40 pasajes de 2.850 caracteres, proveedor falso, contexto remoto de
65.536 y demora artificial de 20 ms por petición. No hay red ni datos reales.

| Medida sintética de relevancia | Antes | Después |
|---|---:|---:|
| Lotes | 40 | 2 |
| Llamadas, incluido selector | 41 | 3 |
| Tiempo observado | 1,0268 s | 0,0858 s |
| Pasajes seleccionados | 6 | 6 |

Es una comprobación del coste de coordinación y del número de peticiones, no una
predicción del rendimiento de Mistral o DeepSeek. La concurrencia se verifica con
una barrera entre trabajadores; la cancelación comprueba que los lotes pendientes
no abran clientes. Ollama conserva su prueba de orden secuencial y `keep_alive`.

## Causas y cambios

- El estimador cuenta bytes UTF-8 como tokens de manera conservadora. El contexto
  fijo de 6.144, menos 1.024 de salida y el margen, dejaba unos 4.864 para mensajes,
  esquema y pasajes: en la prueba anterior cabía un solo candidato por lote.
  Los lotes remotos usan ahora el contexto configurado, salida proporcional y
  concurrencia limitada mediante `rerank_parallelism` (4 por defecto).
- Las consultas principal, variantes, requisitos y programación comparten una
  petición de embeddings. Cada búsqueda sigue comprobando perfil, autorización,
  dimensiones e integridad del original; los vectores no sustituyen esos filtros.
- Los autores no pedidos no fuerzan ampliaciones ni regeneraciones: producen
  avisos. Solo tema, criterios y `cita_profesor` determinan los autores exigidos.
  Las pruebas antiguas que exigían todos los autores de los pasajes se han
  actualizado para comprobar esta regla y mantener cobertura sin degradaciones.
- La línea temporal reutiliza el resolvedor determinista de fuentes y ficha de
  cronología, sin aceptar hitos libres del modelo. Las soluciones con inversiones
  se rechazan; las válidas conservan el texto y añaden una remisión legible a la
  línea temporal de la guía, sin identificadores internos.
- Un error localizado permite un parche con esquema cerrado y revalidación total.
  Una cita solo permite cambiar la lista de evidencias afectada usando códigos
  autorizados de sus fuentes. Un parche inválido reserva la última llamada para
  regeneración completa; el diálogo queda auditado y se mantienen tres llamadas
  como máximo.
- El banco respeta preset, modelo, destino y capacidad JSON, incluido Mistral.
  En modo sin conexión se resuelve la programación de ejemplo, sin intentar usar
  identificadores de unidades de la biblioteca real. Solo dentro de su base
  temporal, las fuentes sintéticas se importan como `bibliografia` de tipo
  `texto_prueba`. Los cuatro casos recorren recuperación, relevancia y generación
  falsa hasta `draft`. La aplicación sigue excluyendo `generado_ia`.

## Métricas y validación

`metrics.stage_seconds` contiene `requirements`, `query_planning`, `retrieval`,
`rerank`, `fulfillment`, `generation` (lista por intento) y `review`.
`embedding_calls` cuenta peticiones de vectores; `rerank_calls`, llamadas de lotes
y selector. El informe resume las métricas en una columna y conserva
`retrieval_seconds` para comparación con registros anteriores.

La prueba de generación normal registra una petición de embeddings y un intento;
la prueba de reparación de `claims[4].evidence[4]` utiliza una generación inicial y
un único diálogo de parche, conservando los demás fragmentos. También se comprueba
la vuelta a regeneración completa ante claves adicionales en el parche.

Comprobaciones requeridas: `uv run --locked pytest` y
`uv run --locked python scripts/run_eval.py --offline`. Se mantiene el bloqueo de
red de `tests/conftest.py`; los casos opcionales de interfaz se omiten si falta su
entorno. `README.md` y `ARCHITECTURE.md` documentan el comportamiento nuevo.

## Correcciones de la revisión

1. El banco sin conexión importa bibliografía sintética únicamente en su base
   temporal. Activa la recuperación avanzada también con el generador falso,
   que responde a extracción, planificación de consultas, relevancia y generación.
   El test de integración comprueba los cuatro `draft`, evidencias bibliográficas,
   llamadas de embeddings, lotes de relevancia y generación completada. Se mantiene
   `test_generado_ia_never_eligible_for_rag`, que verifica que la aplicación sigue
   excluyendo ese origen. Los tests de aislamiento copian solo YAML de ejemplo.
2. Los autores solicitados ausentes siguen provocando reparación en los primeros
   intentos. En el último (`retry=False`) se conserva el borrador: cobertura del
   requisito en `parcial`, aviso en su nota, `plan.observations` y `warnings`.
   Una prueba realiza tres respuestas sin Platón y exige este resultado.
3. La solución cronológica correcta conserva todo su texto y añade al final
   «Orden y fechas: ver la línea temporal de la guía». No aparecen ids internos.
   La prueba comprueba la conservación exacta y el rechazo de Boecio antes de
   san Agustín.

La validación anterior de cuatro abstenciones no cumplía el criterio del banco;
queda sustituida por la ejecución completa de los cuatro casos con fuentes
bibliográficas de prueba. Los tiempos sintéticos no equivalen a una medición real.

Evaluación sin conexión tras la revisión: **4/4 casos en `draft`**, sin errores.
Informe: `eval/resultados/2026-11-10_140642/informe_evaluacion.md`.
Tiempos sintéticos: Seikilos 0,45 s; polifonía 0,25 s; NTAM 0,13 s; barroco 0,18 s.
Las 57 pruebas dirigidas de latencia, aislamiento del banco y RAG pasan, incluida
la exclusión de `generado_ia` en la aplicación. No se han añadido dependencias.

Suite completa tras la revisión: **687 pruebas correctas, 6 omitidas** por
entorno opcional de interfaz, en 43,47 s. `git diff --check` sin errores.
