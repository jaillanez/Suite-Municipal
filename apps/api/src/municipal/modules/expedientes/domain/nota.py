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
    # Logo del membrete (PNG ya normalizado, ver `preparar_logo`): el de las notas o, si la nota
    # es un decreto, el escudo. Sin logo, el membrete es solo texto.
    logo: bytes | None = None

    @property
    def es_decreto(self) -> bool:
        """La nota empieza con «DECRETO…» (así empiezan los modelos de decreto)."""
        primero = next(
            (b for b in self.bloques if "".join(t.texto for t in b.tramos).strip()), None
        )
        texto = "".join(t.texto for t in primero.tramos).strip() if primero else ""
        return bool(re.match(r"decreto\b", texto, re.IGNORECASE))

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


# --- Logo del membrete ---------------------------------------------------------------------------

LOGO_MAX_BYTES = 2 * 1024 * 1024
LOGO_MAX_PX = 1200


class LogoInvalido(ValueError):
    pass


def preparar_logo(contenido: bytes) -> bytes:
    """Valida una imagen PNG o JPG y la devuelve como PNG limpio (sin metadatos), de hasta
    LOGO_MAX_PX de lado. Así el PDF y el Word reciben siempre lo mismo."""
    from PIL import Image, UnidentifiedImageError

    if not contenido or len(contenido) > LOGO_MAX_BYTES:
        raise LogoInvalido("El logo tiene que ser una imagen de hasta 2 MB.")
    try:
        with Image.open(io.BytesIO(contenido)) as img:
            if img.format not in ("PNG", "JPEG"):
                raise LogoInvalido("El logo tiene que ser PNG o JPG.")
            img.load()
            limpia = img.convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise LogoInvalido("No se pudo leer la imagen. Probá con un PNG o JPG.") from exc
    limpia.thumbnail((LOGO_MAX_PX, LOGO_MAX_PX))
    salida = io.BytesIO()
    limpia.save(salida, format="PNG", optimize=True)
    return salida.getvalue()


def _medida_logo(logo: bytes, alto_mm: float, ancho_max_mm: float) -> tuple[float, float]:
    """(ancho, alto) en mm para que entre en `alto_mm` sin pasar `ancho_max_mm`."""
    from PIL import Image

    with Image.open(io.BytesIO(logo)) as img:
        ancho_px, alto_px = img.size
    ancho = alto_mm * ancho_px / alto_px
    if ancho > ancho_max_mm:
        return ancho_max_mm, ancho_max_mm * alto_px / ancho_px
    return ancho, alto_mm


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
        if n.es_decreto:
            self._membrete_decreto()
        elif n.logo:
            ancho, alto = _medida_logo(n.logo, 16, 70)
            self.image(io.BytesIO(n.logo), x=self.l_margin, y=12, w=ancho, h=alto)
            self.set_y(12 + alto + 3)
        else:
            self._membrete_texto()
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

    def _membrete_decreto(self) -> None:
        """Escudo centrado, «Municipalidad de Rivadavia» y «SAN JUAN» (como los decretos)."""
        n = self.nota
        if n.logo:
            ancho, alto = _medida_logo(n.logo, 18, 40)
            self.image(io.BytesIO(n.logo), x=(self.w - ancho) / 2, y=10, w=ancho, h=alto)
            self.set_y(10 + alto + 1)
        self.set_font("Times", "I", 15)
        self.cell(0, 7, _texto(n.organismo), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
        self.set_font("Helvetica", "BU", 9)
        self.cell(0, 5, _texto(n.provincia.upper()), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
        self.ln(2)

    def _membrete_texto(self) -> None:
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


_EMU_MM = 36000


def _imagen(logo: bytes, alto_mm: float, ancho_max_mm: float) -> str:
    """El logo como dibujo en línea de Word (relación rIdLogo → media/logo.png)."""
    ancho, alto = _medida_logo(logo, alto_mm, ancho_max_mm)
    cx, cy = int(ancho * _EMU_MM), int(alto * _EMU_MM)
    return (
        "<w:r><w:drawing>"
        '<wp:inline distT="0" distB="0" distL="0" distR="0" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="1" name="Logo"/>'
        '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        '<pic:nvPicPr><pic:cNvPr id="1" name="logo.png"/><pic:cNvPicPr/></pic:nvPicPr>'
        '<pic:blipFill><a:blip r:embed="rIdLogo" xmlns:r="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>"
    )


def _membrete_docx(nota: NotaDoc) -> list[str]:
    if nota.es_decreto:
        p = [_parrafo(_imagen(nota.logo, 18, 40), jc="center", despues=0)] if nota.logo else []
        return [
            *p,
            _parrafo(_run(nota.organismo, cursiva=True, tam=15), jc="center", despues=0),
            _parrafo(
                _run(nota.provincia.upper(), negrita=True, subrayado=True, tam=9), jc="center"
            ),
        ]
    if nota.logo:
        return [_parrafo(_imagen(nota.logo, 16, 70))]
    return [
        _parrafo(_run(nota.organismo.upper(), negrita=True, tam=12), jc="center", despues=0),
        _parrafo(_run(f"Provincia de {nota.provincia}", tam=9), jc="center"),
    ]


def _documento_xml(nota: NotaDoc) -> str:
    p: list[str] = [
        *_membrete_docx(nota),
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
    '<Default Extension="png" ContentType="image/png"/>'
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
    'Target="styles.xml"/>{logo}</Relationships>'
)
_RELACION_LOGO = (
    '<Relationship Id="rIdLogo" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
    'Target="media/logo.png"/>'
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
        z.writestr(
            "word/_rels/document.xml.rels",
            _RELACIONES_DOC.replace("{logo}", _RELACION_LOGO if nota.logo else ""),
        )
        if nota.logo:
            z.writestr("word/media/logo.png", nota.logo)
        z.writestr("word/styles.xml", _ESTILOS)
        z.writestr("word/document.xml", _documento_xml(nota))
    return salida.getvalue()
