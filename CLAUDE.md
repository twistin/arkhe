# Reglas permanentes para agentes

- El idioma del código, los comentarios, los mensajes y la documentación es el castellano, como en el resto del proyecto.
- Antes de terminar cualquier tarea, ejecutar `uv run --locked pytest` y comprobar que pasa la suite completa. Los tests no pueden hacer red real: respetar el bloqueo existente en `tests/conftest.py`.
- No añadir dependencias sin justificarlo en el resumen final. Si se añaden, actualizar `uv.lock` mediante `uv lock`.
- Nunca leer, imprimir ni mover datos de `data/`, `Conocimiento/` ni configuraciones reales de `config/*.yaml`. Utilizar únicamente `config/*.example.yaml` y fixtures temporales.
- No romper el contrato de citas verificadas: las referencias `quote_XXX` deben resolverse a subcadenas exactas. Mantener la separación entre fuentes documentales, material del profesor y texto generado por IA.
- Ningún agente ni script crea archivos de notación musical (MusicXML, MEI, krn, ly) de obras reales, ni escribe `verificado: true`. La verificación (`verificado: true`) solo puede asignarse desde la acción explícita de la UI del profesor, registrando `verificado_por` y `verificado_en` (timestamp ISO). El resolvedor ignora como no verificado cualquier ejemplo que carezca de estos dos campos.
- Los fixtures de tests van exclusivamente en `tests/fixtures/`, nunca en `data/`.
- Actualizar `README.md` y `ARCHITECTURE.md` cuando cambie el comportamiento visible de la aplicación.

## Producto y diseño
- Usuario y contexto: el profesor primero, después compañeros no técnicos (Windows). Tres momentos: preparar en portátil, proyectar en clase o tableta, anotar en el móvil.
- Idioma de la interfaz: castellano.
- Arquetipo: densidad y estructura tipo Linear con aspecto de instrumento oscuro (referencia: Field Atlas). Guía, material del alumnado, proyección e impresión van en superficie clara.
- Capacidad central: abrir Arkhé y tener la clase de hoy en pantalla (proyectar una sesión preparada en ≤ 2 toques y < 10 s; anotar una sesión en < 20 s).
- Navegación: Hoy · Clases · Biblioteca · Ajustes. Rutas antiguas como redirecciones (`state.js`).
- Poda (no reintroducir): antetítulos y titulares con serifa en las vistas, tarjeta «Hoy» repetida en cada vista, migas de pan, píldora de estado duplicada, notas decorativas de la barra lateral y pie.
- Breakpoints: 650 / 900 / 1280 (650 se mantiene mientras queden vistas heredadas; el objetivo es 900 / 1280).
- Colores y espaciado: tokens semánticos de `static/css/tokens.css`; cero `!important` fuera de la capa `legado`.
- Verificación de UI: `uv run --locked pytest tests/test_ui_smoke.py` con `DOCENTE_UI_CAPTURE_DIR` y revisar las capturas antes de cerrar un cambio visual.
