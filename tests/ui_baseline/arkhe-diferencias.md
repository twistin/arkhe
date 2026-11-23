# Arkhé: revisión de las doce referencias visuales

Comparación antes/después del cambio de marca con Chromium 153.0.8010.12, escritorio 1440×1000 y móvil 390×844, datos sintéticos. Las dimensiones completas de cada vista permanecen iguales. La distribución del contenido fuera de las zonas de marca permanece igual.

| Perfil | Vista | Píxeles distintos | Porcentaje | Píxeles fuera de marca | Delta fuera de marca | Zonas autorizadas |
|---|---|---:|---:|---:|---:|---|
| escritorio | biblioteca | 3981 | 0.270507 | 0 | 0 | marca y logo, pie |
| escritorio | asistente | 3981 | 0.256217 | 0 | 0 | marca y logo, pie |
| escritorio | propuestas | 3981 | 0.270507 | 0 | 0 | marca y logo, pie |
| escritorio | diario | 3981 | 0.270507 | 0 | 0 | marca y logo, pie |
| escritorio | ajustes | 4370 | 0.156027 | 0 | 0 | marca y logo, pie, Cerrar Arkhé |
| escritorio | impresion | 3659 | 0.033893 | 0 | 0 | pastilla de marca |
| movil | biblioteca | 3981 | 0.516061 | 0 | 0 | marca y logo, pie |
| movil | asistente | 3985 | 0.586564 | 4 | 1 | marca y logo, pie |
| movil | propuestas | 3981 | 0.66848 | 0 | 0 | marca y logo, pie |
| movil | diario | 3981 | 0.581304 | 0 | 0 | marca y logo, pie |
| movil | ajustes | 4370 | 0.400756 | 0 | 0 | marca y logo, pie, Cerrar Arkhé |
| movil | impresion | 1995 | 0.023039 | 0 | 0 | pastilla de marca |

El libro y el arco sustituyen a los hexágonos del logo. «Arkhé» sustituye a «enjambre» en la marca; «ARKHÉ» sustituye a «ENJAMBRE» en el pie y el material del alumnado. Ajustes cambia «Cerrar Enjambre» por «Cerrar Arkhé». El acortamiento del nombre desplaza el texto contiguo dentro del propio pie/pastilla, sin alterar su posición o altura.

Fuera de esas regiones, escritorio coincide exactamente. En móvil únicamente permanecen 4 píxeles en Asistente, con un nivel de variación por canal: las mismas diferencias de rasterización ya aceptadas antes del cambio, dentro de la tolerancia por defecto (≤0,01 % y ≤2 niveles).

Las doce capturas se revisaron antes de reemplazar las referencias. Las pruebas funcionales del smoke no registran errores de consola, excepciones JavaScript ni solicitudes externas. Los títulos de ventanas, impresión, mensajes y nombres internos de familias tipográficas también se revisaron en código; no alteran el cuerpo de las vistas.

## Encargo 08 · Referencias aprobadas

Las siguientes quince capturas se revisaron por el profesor antes de autorizar su
actualización. Se sustituyen doce referencias existentes y se añaden tres nuevas.
Chromium 153.0.8010.12, escritorio 1440×1000 y móvil 390×844; capturas completas salvo
el viewport móvil tras el desplazamiento. Las dimensiones completas cambian cuando
la disposición, el espaciado o el contenido de la vista lo requieren.

| Referencia | Dimensiones anteriores | Dimensiones aprobadas | Cambio y motivo |
|---|---|---|---|
| `escritorio-biblioteca.png` | 1440×1022 | 1440×1000 | Enlace de salto oculto hasta el foco, pie separado y estilos de estados y formularios. |
| `movil-biblioteca.png` | 390×1978 | 390×1470 | Barra compacta; carpeta y pestañas completas; título y autor legibles en la fila del documento; pie centrado. |
| `escritorio-asistente.png` | 1440×1079 | 1440×1285 | Espaciado de formularios, campos y ayudas; pie separado y enlace de salto al foco. |
| `movil-asistente.png` | 390×1742 | 390×1436 | Barra compacta, disposición móvil de formularios y pie centrado. |
| `escritorio-propuestas.png` | 1440×1022 | 1440×1000 | Pie separado y enlace de salto al foco; estilos compartidos del listado. |
| `movil-propuestas.png` | 390×1527 | 390×934 | Barra compacta, cabecera apilada y pie centrado. |
| `escritorio-diario.png` | 1440×1304 | 1440×1366 | Planificador fijado a la semana del 7 al 11 de septiembre de 2026; tarjetas y barras con estilo. |
| `movil-diario.png` | 410×1917 | 390×1413 | Misma fecha fija, barra compacta y controles del planificador adaptados sin desbordamiento de página. |
| `escritorio-ajustes.png` | 1440×1945 | 1440×1719 | Máximo dos columnas; .ics dentro de la tarjeta; metadatos y horarios separados; singular «1 documento». |
| `movil-ajustes.png` | 390×2796 | 390×2588 | Una columna, barra compacta, campos y metadatos separados; singular «1 documento». |
| `escritorio-impresion.png` | 1440×3248 | 1440×3435 | Conserva Egipto, ambas láminas y las cinco tarjetas 1A, 1B, 2, 3 y 4; marco contextual legible sin [object Object]. |
| `movil-impresion.png` | 487×5826 | 390×6239 | Mismo material de Egipto y cinco tarjetas; adaptación al ancho móvil sin desbordamiento de página. |
| `escritorio-propuesta-abierta.png` | Nueva | 1440×2690 | Nueva: fixture pedagogy:11, esquema sequence, bloques 01–05 sin duplicados, barra única de acciones y actividades sin borde interior. Sin control de calidad cuando no hay indicaciones. |
| `movil-propuesta-abierta.png` | Nueva | 390×4290 | Nueva: mismo fixture, secuencia vertical y solo acciones primarias y Más; sin cabecera del listado ni agenda. |
| `movil-propuesta-desplazada.png` | Nueva | 390×844 | Nueva: viewport a 500 px de desplazamiento; comprueba que la barra móvil sale de pantalla. |

La propuesta sintética de formato `pedagogy:11` y su esquema `sequence` proceden de
`tests/fixtures/propuesta-secuencia.json` y se utilizan solo en la propuesta abierta.
La impresión conserva la propuesta de Egipto con las cinco tarjetas, incluida la
número 3, «Descarte metodológico razonado – Canto colectivo de labor»; el descarte
es contenido didáctico y no debe eliminarse del fixture.

`tests/fixtures/ficha-egipto.yaml` comienza sin verificar. Los directorios de fichas
del smoke se sustituyen por rutas temporales y su verificación se realiza mediante
el botón de la UI, con identidad y fecha registradas en la copia temporal.
El reloj del navegador, la agenda y el planificador ASGI comparten la fecha fija
del 7 de septiembre de 2026. Todas las peticiones se interceptan contra el servidor
ASGI en memoria: no se permite red real ni se usan datos personales.

La numeración de propuestas antiguas también sitúa la guía en el bloque 02, sin
alterar su texto ni sus citas. El control de calidad se muestra solo con indicaciones
y queda separado de «Aprobar propuesta». Los nodos mantienen su marcado strong/span.

Actualización selectiva aprobada:

```sh
uv run --locked python scripts/check_ui_local.py --update-baseline --update-views biblioteca asistente propuestas diario ajustes impresion propuesta-abierta propuesta-desplazada
```

Los manifiestos de ambos perfiles conservan el mismo navegador, plataforma y
viewport. El resumen de clases y ganchos está en `tmp/ui-smoke/auditoria-clases.txt`;
la lista de excepciones, con un motivo por entrada, reside en `GANCHOS` dentro de
`scripts/auditar_clases_css.py`. No se añaden dependencias.

La comparación con las copias previas a la actualización confirma que la propuesta
abierta de escritorio coincide píxel a píxel con la última ejecución previa de la
suite. En impresión de escritorio hay 14 píxeles de variación de rasterización
(0,000283 %, delta máximo de 1), dentro de la tolerancia existente; las dimensiones
y el contenido se conservan. Las otras trece imágenes conservan su huella exacta
respecto a las capturas aprobadas. El smoke de actualización pasa en ambos perfiles.
