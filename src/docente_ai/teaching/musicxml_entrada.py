"""Lectura segura de partituras MusicXML enviadas desde la interfaz.

Admite MusicXML sin comprimir (texto) y MusicXML comprimido (.mxl, enviado en base64).
Los límites protegen al servidor de archivos desmesurados y de zips manipulados.
"""
from __future__ import annotations

import base64
import binascii
import io
import os
import zipfile
from xml.etree import ElementTree

MB = 1024 * 1024
LIMITE_PARTITURA_MB_DEFECTO = 10
# Un .mxl de 10 MB puede contener decenas de MB de XML: se acota el tamaño descomprimido.
LIMITE_DESCOMPRIMIDO = 60 * MB
LIMITE_ENTRADAS_MXL = 200
LIMITE_CONTENEDOR = 1 * MB


def limite_partitura_bytes() -> int:
    """Tamaño máximo del archivo de partitura; configurable con ARKHE_LIMITE_PARTITURA_MB."""
    valor = os.environ.get('ARKHE_LIMITE_PARTITURA_MB', '').strip()
    try:
        megas = float(valor) if valor else LIMITE_PARTITURA_MB_DEFECTO
    except ValueError:
        megas = LIMITE_PARTITURA_MB_DEFECTO
    if megas <= 0:
        megas = LIMITE_PARTITURA_MB_DEFECTO
    return int(megas * MB)


def limite_peticion_partitura_bytes() -> int:
    """Límite del cuerpo JSON: el archivo en base64 ocupa 4/3 de su tamaño, más los metadatos."""
    return limite_partitura_bytes() * 4 // 3 + MB


def describir_limite() -> str:
    megas = limite_partitura_bytes() / MB
    return f"{megas:g} MB"


class PartituraDemasiadoGrande(ValueError):
    """La partitura supera el límite configurado; la interfaz web responde con 413."""


def _demasiado_grande() -> ValueError:
    return PartituraDemasiadoGrande(f'La partitura supera el límite de {describir_limite()}. '
                      'Exporta solo los compases y las voces que vayas a usar.')


def _decodificar_xml(datos: bytes) -> str:
    if datos.startswith((b'\xff\xfe', b'\xfe\xff')):
        return datos.decode('utf-16')
    try:
        return datos.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('La partitura no está codificada en UTF-8 ni UTF-16.') from None


def _leer_entrada(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limite: int) -> bytes:
    if info.file_size > limite:
        raise _demasiado_grande()
    try:
        with zf.open(info) as origen:
            datos = origen.read(limite + 1)
    except (RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError, OSError):
        raise ValueError('No se puede leer el contenido del archivo .mxl (¿cifrado o dañado?).') from None
    if len(datos) > limite:
        raise _demasiado_grande()
    return datos


def _ruta_desde_contenedor(datos: bytes) -> str | None:
    try:
        raiz = ElementTree.fromstring(datos)
    except ElementTree.ParseError:
        return None
    for elemento in raiz.iter():
        if elemento.tag.rsplit('}', 1)[-1] == 'rootfile' and elemento.get('full-path'):
            return elemento.get('full-path')
    return None


def musicxml_desde_mxl(contenido: bytes) -> str:
    """Extrae el MusicXML principal de un archivo .mxl (zip con META-INF/container.xml)."""
    if len(contenido) > limite_partitura_bytes():
        raise _demasiado_grande()
    try:
        zf = zipfile.ZipFile(io.BytesIO(contenido))
    except (zipfile.BadZipFile, ValueError):
        raise ValueError('El archivo .mxl no es un MusicXML comprimido válido.') from None
    with zf:
        entradas = zf.infolist()
        if len(entradas) > LIMITE_ENTRADAS_MXL:
            raise ValueError('El archivo .mxl contiene demasiadas entradas.')
        por_nombre = {info.filename: info for info in entradas if not info.is_dir()}
        ruta = None
        contenedor = por_nombre.get('META-INF/container.xml')
        if contenedor is not None:
            ruta = _ruta_desde_contenedor(_leer_entrada(zf, contenedor, LIMITE_CONTENEDOR))
        if ruta is None:
            candidatos = [nombre for nombre in por_nombre
                          if not nombre.startswith('META-INF/') and nombre.lower().endswith(('.musicxml', '.xml'))]
            if len(candidatos) == 1:
                ruta = candidatos[0]
        if ruta is None or ruta not in por_nombre:
            raise ValueError('No se encuentra la partitura dentro del archivo .mxl.')
        return _decodificar_xml(_leer_entrada(zf, por_nombre[ruta], LIMITE_DESCOMPRIMIDO))


def musicxml_desde_peticion(data: dict) -> str:
    """Devuelve el texto MusicXML de una petición de importación (texto o .mxl en base64)."""
    codificado = data.get('mxl_base64')
    if codificado:
        if not isinstance(codificado, str):
            raise ValueError('El archivo .mxl recibido no es válido.')
        try:
            contenido = base64.b64decode(codificado, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError('El archivo .mxl recibido no es válido.') from None
        texto = musicxml_desde_mxl(contenido)
    else:
        texto = data.get('musicxml') or data.get('content') or ''
        if not isinstance(texto, str):
            raise ValueError('El contenido MusicXML recibido no es válido.')
        if len(texto.encode('utf-8')) > limite_partitura_bytes():
            raise _demasiado_grande()
    if not texto.strip():
        raise ValueError('No se ha recibido ninguna partitura: elige un archivo o pega el código MusicXML.')
    inicio = texto.lstrip()[:20000]
    if '<score-partwise' not in inicio and '<score-timewise' not in inicio:
        raise ValueError('El archivo no parece un MusicXML: falta <score-partwise> o <score-timewise>.')
    return texto
