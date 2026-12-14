"""Una nota (actuación) sola, lista para imprimir o mandar: en PDF y en Word (.docx).

Lleva el membrete de la Municipalidad, el número de expediente y la foja, lugar y fecha, el texto
con su formato y el bloque de firma (quién la hizo, de qué oficina y si la firmó con su clave de
firma). El Word es una copia para editar aparte: cambiarlo no cambia lo registrado en el
expediente, y el pie lo aclara.

El .docx se arma con la biblioteca estándar (es un ZIP con XML), sin dependencias nuevas.
Solo arma el archivo con los datos que recibe; quién puede pedirlo lo controla el servicio.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from xml.sax.saxutils import escape as escapar_xml
from zoneinfo import ZoneInfo

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from municipal.modules.expedientes.domain.documento import Bloque
from municipal.modules.expedientes.domain.pdf_expediente import _texto, escribir_con_formato

MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


def fecha_en_letras(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


@dataclass(frozen=True, slots=True)
class NotaDoc:
    organismo: str  # «Municipalidad de Rivadavia»
    provincia: str  # «San Juan»
    lugar: str  # «Rivadavia»
    caratula: str  # 8192-D-2026
    asunto: str
    orden: int
    tipo: str  # etiqueta: Actuación, Pase, Aprobación…
    oficina: str  # nombre de la oficina
    autor: str
    creada_en: datetime
    zona: str
    folio_desde: int | None
    folio_hasta: int | None
    firmada: bool
    huella: str | None
    bloques: tuple[Bloque, ...]

    @property
    def fecha(self) -> date:
        return self.creada_en.astimezone(ZoneInfo(self.zona)).date()

    @property
    def hora(self) -> str:
        return self.creada_en.astimezone(ZoneInfo(self.zona)).strftime("%H:%M")

    @property
    def fojas(self) -> str:
        if self.folio_desde is None or self.folio_hasta is None:
            return "Sin foja"
        if self.folio_desde == self.folio_hasta:
            return f"Foja {self.folio_desde}"
        return f"Fojas {self.folio_desde} a {self.folio_hasta}"

    @property
    def lugar_y_fecha(self) -> str:
        return f"{self.lugar}, {self.provincia}, {fecha_en_letras(self.fecha)}"

    @property
    def leyenda_firma(self) -> str:
        cuando = f"el {self.fecha.strftime('%d/%m/%Y')} a las {self.hora}"
        if self.firmada:
            return f"Firmado electrónicamente con clave de firma (Ley 25.506) {cuando}."
        return f"Registrado {cuando}, sin firma electrónica."

    def nombre_archivo(self, extension: str) -> str:
        base = re.sub(r"[^A-Za-z0-9-]", "", self.caratula) or "expediente"
        return f"{base}-actuacion-{self.orden}.{extension}"


# --- PDF ---------------------------------------------------------------------------------------


class _Hoja(FPDF):
    def __init__(self, nota: NotaDoc) -> None:
        super().__init__(format="A4")
        self.nota = nota
        self.set_margins(25, 20, 20)
        self.set_auto_page_break(auto=True, margin=22)
        self.set_title(_texto(f"Expediente {nota.caratula} - actuación {nota.orden}"))
        self.set_author(_texto(nota.organismo))

    def header(self) -> None:
        n = self.nota
        self.set_font("Helvetica", "B", 12)
        self.cell(0, 6, _texto(n.organismo.upper()), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
        self.set_font("Helvetica", "", 9)
        self.cell(
            0,
            5,
            _texto(f"Provincia de {n.provincia}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align="C",
        )
        self.set_draw_color(120)
        self.line(self.l_margin, self.get_y() + 1, self.w - self.r_margin, self.get_y() + 1)
        self.ln(4)
        self.set_font("Helvetica", "", 9)
        self.cell(
            0,
            5,
            _texto(f"Expediente N.º {n.caratula} · {n.fojas}"),
            new_x=XPos.LMARGIN,
            new_y=YPos.NEXT,
            align="R",
        )
        self.ln(2)

    def footer(self) -> None:
        n = self.nota
        self.set_y(-16)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(90)
        huella = f" · Huella {n.huella[:16]}" if n.huella else ""
        self.cell(
            0,
            4,
            _texto(
                f"Expediente {n.caratula} · Actuación {n.orden}{huella} · "
                f"Página {self.page_no()} de {{nb}}"
            ),
            align="C",
        )
        self.set_text_color(0)


def nota_pdf(nota: NotaDoc) -> bytes:
    pdf = _Hoja(nota)
    pdf.alias_nb_pages()
    pdf.add_page()
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 6, _texto(nota.lugar_y_fecha), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R")
    pdf.ln(6)
    pdf.set_font("Helvetica", "", 11)
    if nota.bloques:
        escribir_con_formato(pdf, nota.bloques)
    else:
        pdf.multi_cell(0, 6, "(sin texto)", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    # Bloque de firma, a la derecha.
    pdf.ln(14)
    ancho = 80
    x = pdf.w - pdf.r_margin - ancho
    pdf.set_x(x)
    pdf.set_font("Helvetica", "B", 10)
    pdf.multi_cell(ancho, 5, _texto(nota.autor), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(x)
    pdf.set_font("Helvetica", "", 9)
    pdf.multi_cell(ancho, 5, _texto(nota.oficina), align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(70)
    pdf.multi_cell(0, 4, _texto(nota.leyenda_firma), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(0)
    return bytes(pdf.output())


# --- Word (.docx) --------------------------------------------------------------------------------

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NO_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
_JC = {"centro": "center", "derecha": "right", "justificado": "both"}


def _x(texto: str) -> str:
    return escapar_xml(_NO_XML.sub("", texto))


def _run(
    texto: str,
    *,
    negrita: bool = False,
    cursiva: bool = False,
    subrayado: bool = False,
    tam: int | None = None,
) -> str:
    props = []
    if negrita:
        props.append("<w:b/>")
    if cursiva:
        props.append("<w:i/>")
    if subrayado:
        props.append('<w:u w:val="single"/>')
    if tam:
        props.append(f'<w:sz w:val="{tam * 2}"/>')
    rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
    lineas = texto.split("\n")
    cuerpo = "<w:br/>".join(f'<w:t xml:space="preserve">{_x(linea)}</w:t>' for linea in lineas)
    return f"<w:r>{rpr}{cuerpo}</w:r>"


def _parrafo(
    runs: str,
    *,
    jc: str | None = None,
    primera_linea: int = 0,
    izquierda: int = 0,
    colgante: int = 0,
    despues: int = 120,
) -> str:
    ppr = [f'<w:spacing w:after="{despues}"/>']
    if izquierda or primera_linea or colgante:
        ind = f'w:left="{izquierda}"'
        if primera_linea:
            ind += f' w:firstLine="{primera_linea}"'
        if colgante:
            ind += f' w:hanging="{colgante}"'
        ppr.append(f"<w:ind {ind}/>")
    if jc:
        ppr.append(f'<w:jc w:val="{jc}"/>')
    return f"<w:p><w:pPr>{''.join(ppr)}</w:pPr>{runs}</w:p>"


def _documento_xml(nota: NotaDoc) -> str:
    p: list[str] = [
        _parrafo(_run(nota.organismo.upper(), negrita=True, tam=12), jc="center", despues=0),
        _parrafo(_run(f"Provincia de {nota.provincia}", tam=9), jc="center"),
        _parrafo(_run(f"Expediente N.º {nota.caratula} · {nota.fojas}", tam=9), jc="right"),
        _parrafo(_run(nota.lugar_y_fecha), jc="right", despues=360),
    ]
    for b in nota.bloques:
        runs = "".join(
            _run(t.texto, negrita=t.negrita, cursiva=t.cursiva, subrayado=t.subrayado)
            for t in b.tramos
        )
        if b.lista:
            prefijo = "•\t" if b.lista == "viñetas" else f"{b.numero}.\t"
            p.append(_parrafo(_run(prefijo) + runs, izquierda=720, colgante=360, despues=60))
        else:
            p.append(
                _parrafo(runs, jc=_JC.get(b.alineacion), primera_linea=1134 if b.sangria else 0)
            )
    p.append(_parrafo("", despues=480))
    p.append(_parrafo(_run(nota.autor, negrita=True), jc="right", despues=0))
    p.append(_parrafo(_run(nota.oficina, tam=9), jc="right", despues=240))
    p.append(_parrafo(_run(nota.leyenda_firma, cursiva=True, tam=8)))
    p.append(
        _parrafo(
            _run(
                "Copia para editar. Lo que vale es lo registrado en el expediente "
                f"{nota.caratula}, actuación {nota.orden}.",
                cursiva=True,
                tam=8,
            )
        )
    )
    seccion = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1418" '
        'w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W}"><w:body>{"".join(p)}{seccion}</w:body></w:document>'
    )


_TIPOS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    "</Types>"
)
_RELACIONES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/></Relationships>'
)
_RELACIONES_DOC = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
    'Target="styles.xml"/></Relationships>'
)
_ESTILOS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:styles xmlns:w="{_W}"><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="22"/>'
    '<w:lang w:val="es-AR"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
    "</w:docDefaults>"
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
    '<w:name w:val="Normal"/></w:style>'
    "</w:styles>"
)


def nota_docx(nota: NotaDoc) -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _TIPOS)
        z.writestr("_rels/.rels", _RELACIONES)
        z.writestr("word/_rels/document.xml.rels", _RELACIONES_DOC)
        z.writestr("word/styles.xml", _ESTILOS)
        z.writestr("word/document.xml", _documento_xml(nota))
    return salida.getvalue()
