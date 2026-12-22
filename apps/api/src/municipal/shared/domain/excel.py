"""Arma planillas .xlsx con la biblioteca estándar: un .xlsx es un ZIP con XML.

Los textos van siempre como texto, nunca como fórmula, aunque empiecen con «=».
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape, quoteattr

NORMAL, NEGRITA, FECHA, IMPORTE, IMPORTE_NEGRITA = range(5)
Celda = tuple[object, int]  # valor y estilo; con estilo 0, fechas e importes usan el suyo

_ESTILOS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/>\
<numFmt numFmtId="165" formatCode="#,##0.00"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>\
<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill>\
<fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="5">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="165" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>
</cellXfs>
</styleSheet>"""


_CABECERA = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
_HOJA_XML = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_RELACION = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PAQUETE = "http://schemas.openxmlformats.org/package/2006"
_TIPO = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_NO_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


@dataclass(frozen=True, slots=True)
class Hoja:
    nombre: str  # hasta 31 caracteres
    filas: Sequence[Sequence[Celda]]
    anchos: Sequence[int]  # uno por columna


def _celda(ref: str, valor: object, estilo: int) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, date):
        serie = (valor - date(1899, 12, 30)).days
        return f'<c r="{ref}" s="{estilo or FECHA}"><v>{serie}</v></c>'
    if isinstance(valor, Decimal):
        return f'<c r="{ref}" s="{estilo or IMPORTE}"><v>{valor:.2f}</v></c>'
    if isinstance(valor, int):
        return f'<c r="{ref}" s="{estilo}"><v>{valor}</v></c>'
    texto = escape(_NO_XML.sub("", str(valor)))
    return (
        f'<c r="{ref}" t="inlineStr" s="{estilo}"><is><t xml:space="preserve">{texto}</t></is></c>'
    )


def _hoja(hoja: Hoja) -> str:
    columnas = "".join(
        f'<col min="{i}" max="{i}" width="{ancho}" customWidth="1"/>'
        for i, ancho in enumerate(hoja.anchos, start=1)
    )
    filas = []
    for i, fila in enumerate(hoja.filas, start=1):
        celdas = "".join(
            _celda(f"{'ABCDEFGHIJKLMNOPQRSTUVWXYZ'[j]}{i}", v, e) for j, (v, e) in enumerate(fila)
        )
        filas.append(f'<row r="{i}">{celdas}</row>')
    return (
        f'{_CABECERA}<worksheet xmlns="{_HOJA_XML}"><cols>{columnas}</cols>'
        f"<sheetData>{''.join(filas)}</sheetData></worksheet>"
    )


def armar_xlsx(hojas: Sequence[Hoja]) -> bytes:
    n = len(hojas)
    archivos = {
        "[Content_Types].xml": (
            f'{_CABECERA}<Types xmlns="{_PAQUETE}/content-types"><Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{_TIPO}.sheet.main+xml"/>'
            + "".join(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                f'ContentType="{_TIPO}.worksheet+xml"/>'
                for i in range(1, n + 1)
            )
            + f'<Override PartName="/xl/styles.xml" ContentType="{_TIPO}.styles+xml"/></Types>'
        ),
        "_rels/.rels": (
            f'{_CABECERA}<Relationships xmlns="{_PAQUETE}/relationships"><Relationship Id="rId1" '
            f'Type="{_RELACION}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            f'{_CABECERA}<workbook xmlns="{_HOJA_XML}" xmlns:r="{_RELACION}"><sheets>'
            + "".join(
                f'<sheet name={quoteattr(h.nombre[:31])} sheetId="{i}" r:id="rId{i}"/>'
                for i, h in enumerate(hojas, start=1)
            )
            + "</sheets></workbook>"
        ),
        "xl/_rels/workbook.xml.rels": (
            f'{_CABECERA}<Relationships xmlns="{_PAQUETE}/relationships">'
            + "".join(
                f'<Relationship Id="rId{i}" Type="{_RELACION}/worksheet" '
                f'Target="worksheets/sheet{i}.xml"/>'
                for i in range(1, n + 1)
            )
            + f'<Relationship Id="rId{n + 1}" Type="{_RELACION}/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/styles.xml": _ESTILOS,
        **{f"xl/worksheets/sheet{i}.xml": _hoja(h) for i, h in enumerate(hojas, start=1)},
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, contenido in archivos.items():
            z.writestr(nombre, contenido)
    return salida.getvalue()
