"""Lectura de una planilla de Excel (.xlsx o .xls) como filas de texto: la primera hoja o todas.

Algunos bancos mandan el extracto en Excel. Un .xlsx es un ZIP con XML: se lee con la biblioteca
estándar. El .xls viejo (formato binario de Excel 97-2003, el que baja el home banking del Banco
Nación) se lee con `xlrd`, que solo lee ese formato. Solo se toman los valores (no fórmulas ni
formatos). Los números se devuelven con punto decimal y redondeados a centavos cuando la
diferencia es de representación (por ejemplo, 8218720.8000000007); las fechas guardadas como
número quedan como número de serie y las interpreta `reglas.leer_filas`.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import io
import logging
import posixpath
import re
import zipfile
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree

import xlrd  # type: ignore[import-untyped]

from municipal.modules.bancos.domain.reglas import BancoInvalido

_NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
# Límite de lo descomprimido, para que un archivo armado a propósito no llene la memoria.
MAXIMO_DESCOMPRIMIDO = 30 * 1024 * 1024
MAXIMO_FILAS = 5000
MAXIMO_COLUMNAS = 40
MAXIMO_HOJAS = 15
_CELDA = re.compile(r"^([A-Z]{1,3})(\d+)$")
_CASI_CERO = Decimal("0.000001")
_CENTAVO = Decimal("0.01")
_VACIA = "La planilla está vacía."
_ILEGIBLE = "No se pudo leer el archivo de Excel. Guardalo como .xlsx o como CSV y probá de nuevo."
TAMANO_MAXIMO_XLS = 5 * 1024 * 1024
_FIRMA_XLS = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # archivo compuesto de Office (Excel 97-2003)

log = logging.getLogger(__name__)


def es_xlsx(datos: bytes) -> bool:
    return datos[:4] == b"PK\x03\x04"


def es_xls(datos: bytes) -> bool:
    return datos[:8] == _FIRMA_XLS


def leer_planilla(datos: bytes) -> list[list[str]]:
    """Filas de la primera hoja de un .xlsx o de un .xls, según lo que sea el archivo."""
    if es_xls(datos):
        return leer_xls(datos)
    return leer_xlsx(datos)


def leer_hojas(datos: bytes) -> list[list[list[str]]]:
    """Filas de cada hoja que tenga algo, en el orden del libro."""
    hojas = _hojas_xls(datos) if es_xls(datos) else _hojas_xlsx(datos)
    con_datos = [h for h in hojas if any(h)]
    if not con_datos:
        raise BancoInvalido(_VACIA)
    return con_datos


def leer_xls(datos: bytes) -> list[list[str]]:
    """Filas de la primera hoja de un .xls, con el mismo criterio que `leer_xlsx`: textos tal
    cual, números con punto decimal y fechas como número de serie de Excel."""
    filas = _hojas_xls(datos, maximo=1)[0]
    if not any(filas):
        raise BancoInvalido(_VACIA)
    return filas


def _hojas_xls(datos: bytes, maximo: int = MAXIMO_HOJAS) -> list[list[list[str]]]:
    if len(datos) > TAMANO_MAXIMO_XLS:
        raise BancoInvalido("La planilla es demasiado grande.")
    try:
        libro = xlrd.open_workbook(file_contents=datos, on_demand=True, logfile=io.StringIO())
        try:
            if libro.nsheets < 1:
                raise BancoInvalido(_VACIA)
            salida = [
                _filas_xls(libro.sheet_by_index(i)) for i in range(min(libro.nsheets, maximo))
            ]
        finally:
            libro.release_resources()
    except BancoInvalido:
        raise
    except Exception as exc:  # xlrd no tiene una sola excepción para un archivo roto
        log.warning("No se pudo leer un .xls: %s", type(exc).__name__)
        raise BancoInvalido(_ILEGIBLE) from exc
    return salida


def _filas_xls(hoja: xlrd.sheet.Sheet) -> list[list[str]]:
    if hoja.nrows > MAXIMO_FILAS:
        raise BancoInvalido(f"La planilla tiene más de {MAXIMO_FILAS} filas.")
    salida: list[list[str]] = []
    for r in range(hoja.nrows):
        fila: list[str] = []
        for c in range(min(hoja.ncols, MAXIMO_COLUMNAS)):
            celda = hoja.cell(r, c)
            if celda.ctype in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE):
                valor = _numero(repr(float(celda.value)))
            elif celda.ctype == xlrd.XL_CELL_TEXT:
                valor = str(celda.value)
            elif celda.ctype == xlrd.XL_CELL_BOOLEAN:
                valor = "VERDADERO" if celda.value else "FALSO"
            else:  # vacía, en blanco o error
                valor = ""
            fila.append(valor.strip())
        while fila and not fila[-1]:
            fila.pop()
        salida.append(fila)
    return salida


def _leer(z: zipfile.ZipFile, nombre: str) -> bytes:
    try:
        info = z.getinfo(nombre)
    except KeyError as exc:
        raise BancoInvalido(_ILEGIBLE) from exc
    if info.file_size > MAXIMO_DESCOMPRIMIDO:
        raise BancoInvalido("La planilla es demasiado grande.")
    return z.read(info)


def _columna(letras: str) -> int:
    n = 0
    for c in letras:
        n = n * 26 + (ord(c) - 64)
    return n - 1


def _numero(texto: str) -> str:
    try:
        d = Decimal(texto)
    except InvalidOperation:
        return texto
    if not d.is_finite():
        return texto
    q = d.quantize(_CENTAVO)
    return str(q) if abs(d - q) < _CASI_CERO else texto


def _texto(nodo: ElementTree.Element) -> str:
    return "".join(t.text or "" for t in nodo.iter(f"{{{_NS['m']}}}t"))


def leer_xlsx(datos: bytes) -> list[list[str]]:
    """Filas de la primera hoja, como listas de texto (celdas vacías como "")."""
    filas = _hojas_xlsx(datos, maximo=1)[0]
    if not filas:
        raise BancoInvalido(_VACIA)
    return filas


def _hojas_xlsx(datos: bytes, maximo: int = MAXIMO_HOJAS) -> list[list[list[str]]]:
    try:
        z = zipfile.ZipFile(io.BytesIO(datos))
    except zipfile.BadZipFile as exc:
        raise BancoInvalido(_ILEGIBLE) from exc
    with z:
        try:
            libro = ElementTree.fromstring(_leer(z, "xl/workbook.xml"))
            hojas = libro.findall("m:sheets/m:sheet", _NS)[:maximo]
            if not hojas:
                raise BancoInvalido(_ILEGIBLE)
            rels = ElementTree.fromstring(_leer(z, "xl/_rels/workbook.xml.rels"))
            destinos = {r.get("Id"): r.get("Target") for r in rels.findall("rel:Relationship", _NS)}
            compartidos: list[str] = []
            if "xl/sharedStrings.xml" in z.namelist():
                sst = ElementTree.fromstring(_leer(z, "xl/sharedStrings.xml"))
                compartidos = [_texto(si) for si in sst.findall("m:si", _NS)]
            datos_hojas = []
            for hoja in hojas:
                destino = destinos.get(hoja.get(f"{{{_NS['r']}}}id"))
                if not destino:
                    raise BancoInvalido(_ILEGIBLE)
                ruta = (
                    destino.lstrip("/")
                    if destino.startswith("/")
                    else posixpath.normpath(posixpath.join("xl", destino))
                )
                datos_hojas.append(ElementTree.fromstring(_leer(z, ruta)))
        except ElementTree.ParseError as exc:
            raise BancoInvalido(_ILEGIBLE) from exc
    return [_filas_xlsx(d, compartidos) for d in datos_hojas]


def _filas_xlsx(datos_hoja: ElementTree.Element, compartidos: list[str]) -> list[list[str]]:
    filas: dict[int, dict[int, str]] = {}
    for fila in datos_hoja.iterfind("m:sheetData/m:row", _NS):
        for c in fila.iterfind("m:c", _NS):
            m = _CELDA.match(c.get("r") or "")
            if not m:
                continue
            col, num = _columna(m.group(1)), int(m.group(2))
            if col >= MAXIMO_COLUMNAS:
                continue
            if num > MAXIMO_FILAS:
                raise BancoInvalido(f"La planilla tiene más de {MAXIMO_FILAS} filas.")
            tipo = c.get("t", "n")
            v = c.find("m:v", _NS)
            if tipo == "inlineStr":
                valor = _texto(c)
            elif v is None or v.text is None:
                continue
            elif tipo == "s":
                try:
                    valor = compartidos[int(v.text)]
                except (ValueError, IndexError) as exc:
                    raise BancoInvalido(_ILEGIBLE) from exc
            elif tipo == "n":
                valor = _numero(v.text)
            elif tipo == "b":
                valor = "VERDADERO" if v.text == "1" else "FALSO"
            else:  # str (resultado de fórmula), e (error)
                valor = v.text
            filas.setdefault(num, {})[col] = valor.strip()
    salida: list[list[str]] = []
    for num in range(1, max(filas, default=0) + 1):
        celdas = filas.get(num, {})
        ancho = max(celdas) + 1 if celdas else 0
        salida.append([celdas.get(i, "") for i in range(ancho)])
    return salida
