"""Auditar clases de las plantillas locales y sus selectores CSS, sin dependencias."""
from pathlib import Path
import re

RAIZ = Path(__file__).resolve().parents[1]
ESTATICOS = RAIZ / 'src/docente_ai/web/static'
# Solo ganchos de comportamiento; cada entrada explica por qué no necesita estilo.
GANCHOS = {
    'adopt-score-btn': 'Acción delegada de adopción; hereda el botón.',
    'discard-score-btn': 'Acción delegada de descarte; hereda el botón.',
    'descargar-ejemplos-ficha-btn': 'Selector de descarga; hereda el botón.',
    'ficha-checkbox': 'Selector de selección de fichas; control nativo.',
    'import-musicxml-catalog-form': 'Enlace del formulario con su manejador.',
    'import-musicxml-form': 'Enlace del formulario con su manejador.',
    'model-form': 'Selector de formulario para serialización.',
    'remote-only': 'Visibilidad condicional controlada por el proveedor.',
    'custom-only': 'Visibilidad condicional controlada por selección.',
    'fallback-only': 'Visibilidad condicional según haya proveedor de reserva elegido.',
    'student-button': 'Identificación de acción; hereda button primary.',
    'presentation-button': 'Identificación de acción; hereda button secondary.',
    'play-score-btn': 'Selector de reproducción; hereda button.',
    'play-genre-btn': 'Selector de reproducción; hereda button.',
    'play-gsp-all-btn': 'Selector de reproducción; hereda button.',
    'play-monocordio-btn': 'Selector de reproducción; hereda button.',
    'download-wav-btn': 'Selector de descarga de audio; hereda button.',
    'req-import-score-btn': 'Selector de importación; hereda button.',
    'req-remove-btn': 'Selector de eliminación de requisito; hereda button.',
    'open-repos-btn': 'Selector de repositorios; hereda button.',
    'mc-btn-hz': 'Selector de reproducción de frecuencia; hereda botón didáctico.',
    'gsp-hz-val': 'Valor actualizado por el controlador didáctico.',
    'tc-hz-val': 'Valor actualizado por el controlador didáctico.',
    'content-enter': 'Identificador del contenido reemplazado al navegar.',
}


def clases_usadas(texto):
    clases = set()
    # Consumir interpolaciones antes que comillas interiores de sus expresiones.
    patron = r"""(?:class\s*=\s*["']|className\s*=\s*["'`])((?:\$\{[^}]*\}|[^"'`])*?)["'`]"""
    fragmentos = re.findall(patron, texto)
    # className puede ser una expresión condicional en lugar de una cadena.
    for expresion in re.findall(r'className\s*=\s*([^;\n]+)', texto):
        fragmentos.extend(re.findall(r"""["'`]([^"'`]+)["'`]""", expresion))
    for llamada in re.findall(r'classList\.(?:add|toggle|remove)\(([^)]*)\)', texto):
        fragmentos.extend(re.findall(r'''["'`]([^"'`]+)["'`]''', llamada))
    for fragmento in fragmentos:
        for expresion in re.findall(r'\$\{([^}]+)\}', fragmento):
            # Las ramas literales de clases condicionales también necesitan CSS.
            if '?' in expresion:
                clases.update(re.findall(r"""['"]([a-zA-Z_][\w-]*)['"]""", expresion))
        fragmento = re.sub(r'\$\{.*?\}', '*', fragmento)
        for clase in fragmento.split():
            if re.fullmatch(r'[a-zA-Z_][\w-]*\*?', clase):
                clases.add(clase)
    return clases


def auditar():
    usadas = set()
    for ruta in [ESTATICOS / 'index.html', *(ESTATICOS / 'js').rglob('*.js')]:
        usadas.update(clases_usadas(ruta.read_text()))
    selectores = set()
    for ruta in [ESTATICOS / 'style.css', *(ESTATICOS / 'css').glob('*.css')]:
        texto = re.sub(r'/\*.*?\*/', '', ruta.read_text(), flags=re.S)
        for selector in re.findall(r'([^{}]+)\{', texto):
            selectores.update(re.findall(r'\.([a-zA-Z_][\w-]*)', selector))
    faltantes = {c for c in usadas if not any(s.startswith(c[:-1]) if c.endswith('*') else s == c for s in selectores)}
    return sorted(faltantes - GANCHOS.keys())


if __name__ == '__main__':
    faltantes = auditar()
    print('\n'.join(faltantes) if faltantes else 'Todas las clases tienen estilo o un motivo documentado.')
    raise SystemExit(bool(faltantes))
