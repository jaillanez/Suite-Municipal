"""Descarga del libro banco en Excel (.xlsx) y en PDF, con el período y los filtros de la pantalla.

Los filtros son los mismos que aplica la pantalla (`apps/web/src/lib/bancos.ts`,
`filtrarMovimientos`): texto en concepto o comprobante (sin distinguir mayúsculas ni acentos),
tipo, estado de conciliación e importe exacto. El .xlsx se arma con la biblioteca estándar (es un
ZIP con XML) y el PDF con fpdf2, que ya usa el sistema.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import formatear_fecha

ESTADOS = ("", "sin_conciliar", "conciliado", "anulado")
ETIQUETA_ESTADO = {
    "sin_conciliar": "Sin conciliar",
    "conciliado": "Conciliados",
    "anulado": "Anulados",
}


@dataclass(frozen=True, slots=True)
class Renglon:
    fecha: date
    concepto: str
    comprobante: str
    tipo_etiqueta: str
    ingreso: bool
    importe: Decimal  # siempre positivo
    saldo: Decimal | None  # None si está anulado
    conciliado: bool
    anulado: bool
    motivo_anulacion: str


@dataclass(frozen=True, slots=True)
class Filtro:
    texto: str = ""
    tipo: str = ""
    estado: str = ""
    importe: str = ""

    @property
    def activo(self) -> bool:
        return bool(self.texto.strip() or self.tipo or self.estado or self.importe.strip())

    def describir(self) -> str:
        partes = []
        if self.texto.strip():
            partes.append(f"texto «{self.texto.strip()}»")
        if self.tipo:
            partes.append(f"tipo «{self.tipo}»")
        if self.estado:
            partes.append(ETIQUETA_ESTADO.get(self.estado, self.estado).lower())
        if self.importe.strip():
            partes.append(f"importe {self.importe.strip()}")
        return ", ".join(partes)


@dataclass(frozen=True, slots=True)
class LibroParaDescargar:
    cuenta: str
    denominacion: str
    desde: date
    hasta: date
    saldo_anterior: Decimal | None
    ingresos: Decimal
    egresos: Decimal
    saldo_final: Decimal | None
    renglones: list[Renglon]
    filtro: Filtro
    generado: datetime  # hora de San Juan


def _sin_acentos(t: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn"
    ).lower()


def leer_importe_buscado(texto: str) -> Decimal | None:
    """Importe como lo escribe el usuario («543.149,50», «$ 12.000»); None si no se lee."""
    t = re.sub(r"[\s$-]", "", texto)
    if not t:
        return None
    if "," in t and "." in t:
        t = (
            t.replace(".", "").replace(",", ".")
            if t.rfind(",") > t.rfind(".")
            else t.replace(",", "")
        )
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", t):
        return None
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def filtrar(renglones: list[Renglon], f: Filtro) -> list[Renglon]:
    """Los renglones que cumplen el filtro. Un importe ilegible no filtra (como la pantalla)."""
    texto = _sin_acentos(f.texto.strip())
    importe = leer_importe_buscado(f.importe) if f.importe.strip() else None
    salida = []
    for r in renglones:
        if texto and texto not in _sin_acentos(f"{r.concepto} {r.comprobante}"):
            continue
        if f.tipo and r.tipo_etiqueta != f.tipo:
            continue
        if f.estado == "anulado" and not r.anulado:
            continue
        if f.estado == "conciliado" and (r.anulado or not r.conciliado):
            continue
        if f.estado == "sin_conciliar" and (r.anulado or r.conciliado):
            continue
        if importe is not None and r.importe != importe:
            continue
        salida.append(r)
    return salida


def _estado(r: Renglon) -> str:
    if r.anulado:
        return f"Anulado: {r.motivo_anulacion}" if r.motivo_anulacion else "Anulado"
    return "Conciliado" if r.conciliado else "Sin conciliar"


def _totales(renglones: list[Renglon]) -> tuple[Decimal, Decimal]:
    ent = sum((r.importe for r in renglones if r.ingreso and not r.anulado), Decimal(0))
    sal = sum((r.importe for r in renglones if not r.ingreso and not r.anulado), Decimal(0))
    return ent, sal


def nombre_archivo(lib: LibroParaDescargar, extension: str) -> str:
    """Solo ASCII (va en el encabezado de la respuesta)."""
    cuenta = re.sub(r"[^0-9A-Za-z]+", "-", _sin_acentos(lib.cuenta)).strip("-")
    return f"libro-banco-{cuenta}-{lib.desde:%Y%m%d}-{lib.hasta:%Y%m%d}.{extension}"


# --- Excel ---------------------------------------------------------------------------------------

_COLUMNAS = ["Fecha", "Concepto", "Comprobante", "Ingreso", "Egreso", "Saldo", "Conciliación"]
# Estilos: 0 normal, 1 negrita, 2 fecha dd/mm/aaaa, 3 importe, 4 importe en negrita.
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


def _col(n: int) -> str:
    return "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[n]


def _celda(ref: str, valor: object, estilo: int = 0) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, date):
        serie = (valor - date(1899, 12, 30)).days
        return f'<c r="{ref}" s="{estilo or 2}"><v>{serie}</v></c>'
    if isinstance(valor, Decimal):
        return f'<c r="{ref}" s="{estilo or 3}"><v>{valor:.2f}</v></c>'
    texto = escape(str(valor))
    return (
        f'<c r="{ref}" t="inlineStr" s="{estilo}"><is><t xml:space="preserve">{texto}</t></is></c>'
    )


def libro_xlsx(lib: LibroParaDescargar) -> bytes:
    filas: list[list[tuple[object, int]]] = [
        [(f"Libro banco: {lib.cuenta}", 1)],
        [(lib.denominacion, 0)],
        [(f"Del {formatear_fecha(lib.desde)} al {formatear_fecha(lib.hasta)}", 0)],
    ]
    if lib.filtro.activo:
        filas.append([(f"Filtro: {lib.filtro.describir()}", 0)])
    filas += [
        [],
        [("Saldo anterior", 1), (lib.saldo_anterior, 4)],
        [("Entró", 1), (lib.ingresos, 4)],
        [("Salió", 1), (lib.egresos, 4)],
        [("Saldo final", 1), (lib.saldo_final, 4)],
        [],
        [(c, 1) for c in _COLUMNAS],
    ]
    for r in lib.renglones:
        filas.append(
            [
                (r.fecha, 0),
                (r.concepto, 0),
                (r.comprobante, 0),
                (r.importe if r.ingreso else None, 0),
                (None if r.ingreso else r.importe, 0),
                (r.saldo, 0),
                (_estado(r), 0),
            ]
        )
    ent, sal = _totales(lib.renglones)
    etiqueta = "Total de lo listado" if lib.filtro.activo else "Total"
    filas.append([(etiqueta, 1), (None, 0), (None, 0), (ent, 4), (sal, 4)])
    xml_filas = []
    for i, fila in enumerate(filas, start=1):
        celdas = "".join(_celda(f"{_col(j)}{i}", v, e) for j, (v, e) in enumerate(fila))
        xml_filas.append(f'<row r="{i}">{celdas}</row>')
    hoja = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<cols><col min="1" max="1" width="14" customWidth="1"/>'
        '<col min="2" max="2" width="60" customWidth="1"/>'
        '<col min="3" max="3" width="18" customWidth="1"/>'
        '<col min="4" max="6" width="18" customWidth="1"/>'
        '<col min="7" max="7" width="16" customWidth="1"/></cols>'
        f"<sheetData>{''.join(xml_filas)}</sheetData></worksheet>"
    )
    archivos = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/'
            'vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Libro banco" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/'
            '2006/relationships/styles" Target="styles.xml"/></Relationships>'
        ),
        "xl/styles.xml": _ESTILOS,
        "xl/worksheets/sheet1.xml": hoja,
    }
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, contenido in archivos.items():
            z.writestr(nombre, contenido)
    return salida.getvalue()


# --- PDF -----------------------------------------------------------------------------------------


def _l1(texto: str) -> str:
    """Las fuentes base del PDF son Latin-1: se reemplaza lo que no entra (rayas, comillas)."""
    t = texto.replace("—", "-").replace("–", "-").replace("“", '"').replace("”", '"')
    return t.encode("latin-1", "replace").decode("latin-1")


def _pesos(v: Decimal | None) -> str:
    return "" if v is None else formatear_pesos(v)


class _Pdf(FPDF):
    pie = ""

    def footer(self) -> None:
        self.set_y(-10)
        self.set_font("Helvetica", size=7)
        self.cell(0, 5, _l1(f"{self.pie} · Página {self.page_no()}/{{nb}}"), align="R")


# Ancho de cada columna en mm (A4 apaisado: 277 mm útiles).
_ANCHOS = [20, 104, 30, 30, 30, 33, 30]


def libro_pdf(lib: LibroParaDescargar) -> bytes:
    pdf = _Pdf(orientation="L", format="A4")
    pdf.pie = f"Libro banco {lib.cuenta} · generado el {lib.generado:%d/%m/%Y %H:%M}"
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.set_margins(10, 10, 10)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 7, _l1(f"Libro banco: {lib.cuenta}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", size=9)
    if lib.denominacion:
        pdf.cell(0, 5, _l1(lib.denominacion), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    periodo = f"Del {formatear_fecha(lib.desde)} al {formatear_fecha(lib.hasta)}"
    pdf.cell(0, 5, _l1(periodo), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if lib.filtro.activo:
        pdf.cell(
            0, 5, _l1(f"Filtro: {lib.filtro.describir()}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )
    pdf.ln(1)
    resumen = (
        f"Saldo anterior: {_pesos(lib.saldo_anterior)}    Entró: {_pesos(lib.ingresos)}    "
        f"Salió: {_pesos(lib.egresos)}    Saldo final: {_pesos(lib.saldo_final)}"
    )
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 6, _l1(resumen), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)

    def encabezado() -> None:
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_fill_color(235, 238, 242)
        for i, (titulo, ancho) in enumerate(zip(_COLUMNAS, _ANCHOS, strict=True)):
            pdf.cell(
                ancho, 6, _l1(titulo), border="B", fill=True, align="R" if 3 <= i <= 5 else "L"
            )
        pdf.ln()
        pdf.set_font("Helvetica", size=8)

    encabezado()
    for r in lib.renglones:
        if pdf.will_page_break(5):
            pdf.add_page()
            encabezado()
        concepto = r.concepto
        if pdf.get_string_width(_l1(concepto)) > _ANCHOS[1] - 2:
            while concepto and pdf.get_string_width(_l1(concepto) + "...") > _ANCHOS[1] - 2:
                concepto = concepto[:-1]
            concepto += "..."
        valores = [
            formatear_fecha(r.fecha),
            concepto,
            r.comprobante,
            _pesos(r.importe) if r.ingreso else "",
            "" if r.ingreso else _pesos(r.importe),
            _pesos(r.saldo),
            _estado(r),
        ]
        for i, (v, ancho) in enumerate(zip(valores, _ANCHOS, strict=True)):
            pdf.cell(ancho, 5, _l1(v), border="B", align="R" if 3 <= i <= 5 else "L")
        pdf.ln()
    ent, sal = _totales(lib.renglones)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(sum(_ANCHOS[:3]), 6, _l1("Total de lo listado" if lib.filtro.activo else "Total"))
    pdf.cell(_ANCHOS[3], 6, _l1(_pesos(ent)), align="R")
    pdf.cell(_ANCHOS[4], 6, _l1(_pesos(sal)), align="R")
    pdf.ln()
    if not lib.renglones:
        pdf.set_font("Helvetica", size=9)
        pdf.cell(0, 6, _l1("No hay movimientos para mostrar."))
    return bytes(pdf.output())
