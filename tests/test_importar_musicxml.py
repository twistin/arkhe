"""Importación de MusicXML desde la interfaz: límites de tamaño, .mxl y destino fijo."""
import base64
import io
import json
import re
import zipfile
from pathlib import Path

import pytest

from docente_ai.teaching import musicxml_entrada
from docente_ai.teaching.musicxml_entrada import (
    limite_partitura_bytes, musicxml_desde_mxl, musicxml_desde_peticion,
)

FIXTURE = Path(__file__).parent / 'fixtures' / 'musicxml-sintetico.musicxml'
CONTAINER = ('<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
             '<rootfile full-path="partitura/ejercicio.musicxml"/></rootfiles></container>')


def xml_sintetico() -> str:
    return FIXTURE.read_text(encoding='utf-8')


def xml_de_tamano(bytes_objetivo: int) -> str:
    """Amplía la fixture con un comentario hasta el tamaño pedido."""
    base = xml_sintetico()
    relleno = max(0, bytes_objetivo - len(base.encode('utf-8')) - 10)
    return base.replace('</score-partwise>', '<!--' + 'x' * relleno + '--></score-partwise>')


def mxl(entradas: dict[str, str | bytes]) -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, 'w', zipfile.ZIP_DEFLATED) as zf:
        for nombre, contenido in entradas.items():
            zf.writestr(nombre, contenido)
    return salida.getvalue()


def mxl_valido() -> bytes:
    return mxl({'META-INF/container.xml': CONTAINER, 'partitura/ejercicio.musicxml': xml_sintetico()})


@pytest.fixture
def cliente(tmp_path):
    from starlette.testclient import TestClient
    from docente_ai.config import load
    from docente_ai.storage import import_config
    from docente_ai.web.app import create_app
    from docente_ai.web.workspace import Workspace
    from test_generation import FakeEmbedder, EXAMPLE

    db_path = tmp_path / 'data/docente.sqlite3'
    db_path.parent.mkdir(parents=True)
    import_config(db_path, load(EXAMPLE))
    config = tmp_path / 'config'
    config.mkdir()
    (config / 'rag.yaml').write_text('schema_version: 1\nembeddings:\n  model: embed:1\n')
    (config / 'generation.yaml').write_text('schema_version: 1\ngeneration:\n  model: gen:1\n')
    (config / 'pedagogy.yaml').write_text('schema_version: 1\ngeneration:\n  model: gen:1\n')
    app = create_app(tmp_path, workspace=Workspace(tmp_path, embedder_factory=FakeEmbedder))
    with TestClient(app, base_url='http://127.0.0.1:8765') as client:
        token = re.search(r'name="docente-token" content="([^"]+)"', client.get('/').text).group(1)
        client.headers['X-Docente-Token'] = token
        yield client, tmp_path


def importar(client, **campos):
    datos = {'fuente': 'Ejercicio sintético del entorno de pruebas', 'titulo': 'Ejercicio sintético',
             'compositor': 'Entorno de pruebas', **campos}
    return client.post('/api/catalog/import-musicxml', json=datos)


def test_limite_por_defecto_es_10_mb(monkeypatch):
    monkeypatch.delenv('ARKHE_LIMITE_PARTITURA_MB', raising=False)
    assert limite_partitura_bytes() == 10 * 1024 * 1024
    monkeypatch.setenv('ARKHE_LIMITE_PARTITURA_MB', '25')
    assert limite_partitura_bytes() == 25 * 1024 * 1024
    monkeypatch.setenv('ARKHE_LIMITE_PARTITURA_MB', 'no-numérico')
    assert limite_partitura_bytes() == 10 * 1024 * 1024


def test_musicxml_de_un_mega_se_importa(cliente):
    client, raiz = cliente
    respuesta = importar(client, musicxml=xml_de_tamano(1024 * 1024))
    assert respuesta.status_code == 200, respuesta.text
    guardados = list((raiz / 'data/ejemplos').glob('*.musicxml'))
    assert len(guardados) == 1
    assert guardados[0].stat().st_size > 1_000_000


def test_el_limite_general_de_json_no_cambia(cliente):
    client, _ = cliente
    respuesta = client.post('/api/runs/x/title', json={'title': 'x' * 300_000})
    assert respuesta.status_code == 413


def test_partitura_por_encima_del_limite_devuelve_413(cliente, monkeypatch):
    client, raiz = cliente
    monkeypatch.setenv('ARKHE_LIMITE_PARTITURA_MB', '1')
    respuesta = importar(client, musicxml=xml_de_tamano(int(1.5 * 1024 * 1024)))
    assert respuesta.status_code == 413
    assert 'límite de 1 MB' in respuesta.json()['error']
    assert not (raiz / 'data/ejemplos').exists() or not list((raiz / 'data/ejemplos').glob('*.musicxml'))


def test_partitura_de_once_megas_con_limite_por_defecto(cliente, monkeypatch):
    client, _ = cliente
    monkeypatch.delenv('ARKHE_LIMITE_PARTITURA_MB', raising=False)
    respuesta = importar(client, musicxml=xml_de_tamano(11 * 1024 * 1024))
    assert respuesta.status_code == 413
    assert 'límite de 10 MB' in respuesta.json()['error']


def test_mxl_valido_se_importa(cliente):
    client, raiz = cliente
    respuesta = importar(client, mxl_base64=base64.b64encode(mxl_valido()).decode('ascii'))
    assert respuesta.status_code == 200, respuesta.text
    guardado = next((raiz / 'data/ejemplos').glob('*.musicxml'))
    assert '<score-partwise' in guardado.read_text(encoding='utf-8')


def test_mxl_sin_contenedor_con_un_solo_xml():
    assert '<score-partwise' in musicxml_desde_mxl(mxl({'ejercicio.musicxml': xml_sintetico()}))


def test_mxl_en_utf16():
    texto = musicxml_desde_mxl(mxl({'ejercicio.xml': xml_sintetico().encode('utf-16')}))
    assert '<score-partwise' in texto


@pytest.mark.parametrize('contenido, mensaje', [
    (b'esto no es un zip', 'no es un MusicXML comprimido'),
    (mxl({'META-INF/container.xml': CONTAINER}), 'No se encuentra la partitura'),
    (mxl({'a.xml': '<score-partwise/>', 'b.xml': '<score-partwise/>'}), 'No se encuentra la partitura'),
])
def test_mxl_invalidos(contenido, mensaje):
    with pytest.raises(ValueError, match=mensaje):
        musicxml_desde_mxl(contenido)


def test_mxl_con_demasiado_contenido_descomprimido(monkeypatch):
    monkeypatch.setattr(musicxml_entrada, 'LIMITE_DESCOMPRIMIDO', 2000)
    bomba = mxl({'ejercicio.musicxml': '<score-partwise>' + '0' * 50_000 + '</score-partwise>'})
    assert len(bomba) < 2000
    with pytest.raises(ValueError, match='supera el límite'):
        musicxml_desde_mxl(bomba)


def test_mxl_con_demasiadas_entradas(monkeypatch):
    monkeypatch.setattr(musicxml_entrada, 'LIMITE_ENTRADAS_MXL', 3)
    with pytest.raises(ValueError, match='demasiadas entradas'):
        musicxml_desde_mxl(mxl({f'{i}.txt': 'x' for i in range(5)}))


def test_base64_invalido_y_texto_que_no_es_musicxml():
    with pytest.raises(ValueError, match='no es válido'):
        musicxml_desde_peticion({'mxl_base64': '%%%no-base64%%%'})
    with pytest.raises(ValueError, match='no parece un MusicXML'):
        musicxml_desde_peticion({'musicxml': '<html><body>hola</body></html>'})
    with pytest.raises(ValueError, match='No se ha recibido'):
        musicxml_desde_peticion({'musicxml': '   '})


def test_directorio_destino_del_cliente_se_ignora(cliente):
    client, raiz = cliente
    fuera = raiz / 'fuera-del-espacio'
    respuesta = importar(client, musicxml=xml_sintetico(), directorio_destino=str(fuera))
    assert respuesta.status_code == 200, respuesta.text
    assert not fuera.exists()
    assert list((raiz / 'data/ejemplos').glob('*.musicxml'))


def test_estado_publica_el_limite(cliente, monkeypatch):
    client, _ = cliente
    monkeypatch.delenv('ARKHE_LIMITE_PARTITURA_MB', raising=False)
    estado = client.get('/api/state').json()
    assert estado['limites']['partitura_bytes'] == 10 * 1024 * 1024


def test_los_dialogos_usan_el_modulo_compartido():
    raiz = Path(__file__).resolve().parents[1] / 'src/docente_ai/web/static/js'
    for ruta in ('componentes/partituras.js', 'vistas/propuestas.js'):
        codigo = (raiz / ruta).read_text(encoding='utf-8')
        assert 'prepararArchivoMusicxml' in codigo and 'readAsText' not in codigo
    compartido = (raiz / 'componentes/importar-musicxml.js').read_text(encoding='utf-8')
    assert '.mxl' in compartido and 'mxl_base64' in compartido
