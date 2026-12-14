"""El expediente completo en un solo PDF: carátula, índice de actuaciones, pases, el texto de cada
actuación y, al final, los archivos adjuntos (los PDF se agregan con sus páginas; las fotos, una
por página). Sirve para imprimir, para mandar a otra repartición o para guardar una copia.

Solo arma el archivo con los datos que recibe; quién puede pedirlo lo controla el servicio.
"""

from __future__ import annotations

import html
import io
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image
from pypdf import PdfReader, PdfWriter

from municipal.modules.expedientes.domain.documento import Bloque, Tramo, leer_html

# Las fuentes base del PDF solo tienen los caracteres de Europa occidental (latin-1): alcanzan
# para el castellano. Los pocos signos fuera de ese juego se cambian por uno equivalente.
_REEMPLAZOS = {
    "—": "-",
    "–": "-",
    "…": "...",
    "“": '"',
    "”": '"',
    "‘": "'",
    "’": "'",
    "•": "-",
    "€": "EUR",
    " ": " ",
}


def _texto(valor: str) -> str:
    for k, v in _REEMPLAZOS.items():
        valor = valor.replace(k, v)
    return valor.encode("latin-1", "replace").decode("latin-1")


# Texto con formato: HTML mínimo que entiende `FPDF.write_html` (sangría con espacios fijos,
# porque write_html no la tiene).
_SANGRIA_PDF = "\u00a0" * 10
_ALINEACION_HTML = {"centro": "center", "derecha": "right", "justificado": "justify"}


def _tramo_pdf(t: Tramo) -> str:
    texto = html.escape(_texto(t.texto), quote=False).replace("\n", "<br>")
    if t.subrayado:
        texto = f"<u>{texto}</u>"
    if t.cursiva:
        texto = f"<i>{texto}</i>"
    if t.negrita:
        texto = f"<b>{texto}</b>"
    return texto


def html_para_pdf(bloques: tuple[Bloque, ...]) -> str:
    partes: list[str] = []
    abierta: str | None = None
    for b in bloques:
        if abierta and b.lista != abierta:
            partes.append("</ol>" if abierta == "numerada" else "</ul>")
            abierta = None
        cuerpo = "".join(_tramo_pdf(t) for t in b.tramos)
        if b.lista:
            if abierta != b.lista:
                partes.append("<ol>" if b.lista == "numerada" else "<ul>")
                abierta = b.lista
            partes.append(f"<li>{cuerpo}</li>")
        else:
            alinear = _ALINEACION_HTML.get(b.alineacion)
            attr = f' align="{alinear}"' if alinear else ""
            partes.append(f"<p{attr}>{_SANGRIA_PDF if b.sangria else ''}{cuerpo}</p>")
    if abierta:
        partes.append("</ol>" if abierta == "numerada" else "</ul>")
    return "".join(partes)


def escribir_con_formato(pdf: FPDF, bloques: tuple[Bloque, ...]) -> None:
    pdf.write_html(
        html_para_pdf(bloques),
        font_family="helvetica",
        li_prefix_color=(0, 0, 0),
        warn_on_tags_not_matching=False,
    )


@dataclass(frozen=True, slots=True)
class AdjuntoPdf:
    nombre: str
    tipo: str  # application/pdf, image/jpeg o image/png
    sha256: str | None
    contenido: bytes


@dataclass(frozen=True, slots=True)
class ActuacionPdf:
    orden: int
    creada_en: datetime
    tipo: str  # etiqueta: Actuación, Pase, Aprobación...
    oficina: str
    autor: str
    texto: str
    fojas: int
    folio_desde: int | None
    folio_hasta: int | None
    firmada: bool
    huella: str | None
    adjuntos: tuple[AdjuntoPdf, ...]
    formato: str | None = None  # HTML del texto con formato (None: texto plano)


@dataclass(frozen=True, slots=True)
class PasePdf:
    enviado_en: datetime
    desde: str
    hacia: str
    enviado_por: str
    recibido_en: datetime | None
    recibido_por: str | None
    anulado: bool
    devolucion: bool


@dataclass(frozen=True, slots=True)
class ExpedientePdf:
    caratula: str  # 8192-D-2026
    asunto: str
    fecha_caratula: date
    tipo_tramite: str | None
    oficina_iniciadora: str
    oficina_actual: str
    estado: str
    fojas_iniciales: int
    ultimo_folio: int
    ultima_huella: str | None
    problemas_integridad: tuple[str, ...]
    generado_en: datetime
    generado_por: str
    zona: str
    actuaciones: tuple[ActuacionPdf, ...]
    pases: tuple[PasePdf, ...]
    reservado: bool = False
    organismo: str = "Municipalidad de Rivadavia"


def _fecha(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _hora(instante: datetime, zona: str) -> str:
    return instante.astimezone(ZoneInfo(zona)).strftime("%d/%m/%Y %H:%M")


def _folios(a: ActuacionPdf) -> str:
    if a.folio_desde is None or a.folio_hasta is None:
        return "-"
    if a.folio_desde == a.folio_hasta:
        return str(a.folio_desde)
    return f"{a.folio_desde} a {a.folio_hasta}"


class _Documento(FPDF):
    def __init__(self, datos: ExpedientePdf) -> None:
        super().__init__(format="A4")
        self.datos = datos
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 16, 18)
        self.set_title(_texto(f"Expediente {datos.caratula}"))
        self.set_author(_texto(datos.organismo))
        self.set_creator("1908 - Sistema de Gestion Municipal de Rivadavia")

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=7)
        self.set_text_color(110, 110, 110)
        d = self.datos
        self.cell(
            0,
            5,
            _texto(
                ("RESERVADO - " if d.reservado else "")
                + f"Expediente {d.caratula} - copia generada el "
                f"{_hora(d.generado_en, d.zona)} por {d.generado_por}"
            ),
            align="C",
        )
        self.set_text_color(0, 0, 0)

    # --- Ayudas de escritura ---

    def titulo(self, texto: str, tam: int = 14) -> None:
        self.set_font("Helvetica", "B", tam)
        self.multi_cell(0, tam * 0.5, _texto(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def dato(self, etiqueta: str, valor: str) -> None:
        self.set_font("Helvetica", "B", 10)
        self.cell(48, 6, _texto(etiqueta))
        self.set_font("Helvetica", size=10)
        self.multi_cell(0, 6, _texto(valor), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def parrafo(self, texto: str, tam: int = 10) -> None:
        self.set_font("Helvetica", size=tam)
        self.multi_cell(0, tam * 0.5, _texto(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def nota(self, texto: str) -> None:
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(90, 90, 90)
        self.multi_cell(0, 4, _texto(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_text_color(0, 0, 0)


def _caratula(pdf: _Documento) -> None:
    d = pdf.datos
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 6, _texto(d.organismo), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.ln(10)
    if d.reservado:
        pdf.set_font("Helvetica", "B", 12)
        pdf.set_text_color(170, 20, 20)
        pdf.cell(0, 7, "RESERVADO", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R")
        pdf.set_text_color(0, 0, 0)
    pdf.set_font("Helvetica", "B", 22)
    pdf.cell(0, 12, _texto(f"Expediente {d.caratula}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)
    pdf.set_font("Helvetica", size=13)
    pdf.multi_cell(0, 7, _texto(d.asunto), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(6)
    pdf.dato("Fecha de carátula", _fecha(d.fecha_caratula))
    pdf.dato("Tipo de trámite", d.tipo_tramite or "Sin tipo")
    pdf.dato("Oficina que lo inició", d.oficina_iniciadora)
    pdf.dato("Dónde está", d.oficina_actual)
    pdf.dato("Estado", d.estado)
    pdf.dato("Fojas", f"{d.ultimo_folio} (iniciales: {d.fojas_iniciales})")
    pdf.dato("Actuaciones", str(len(d.actuaciones)))
    pdf.ln(6)
    pdf.titulo("Integridad", 11)
    if d.problemas_integridad:
        pdf.parrafo(
            "ATENCIÓN: al generar esta copia el sistema encontró diferencias con las huellas "
            "guardadas:"
        )
        for p in d.problemas_integridad:
            pdf.parrafo(f"- {p}")
    else:
        pdf.parrafo(
            "Al generar esta copia se verificaron las huellas de todas las actuaciones y de "
            "todos los archivos: coinciden con lo registrado en el sistema."
        )
    if d.ultima_huella:
        pdf.ln(1)
        pdf.nota(f"Huella de la última actuación: {d.ultima_huella}")


def _indice(pdf: _Documento) -> None:
    d = pdf.datos
    pdf.add_page()
    pdf.titulo("Índice de actuaciones")
    if not d.actuaciones:
        pdf.parrafo("El expediente todavía no tiene actuaciones.")
        return
    pdf.set_font("Helvetica", size=8)
    with pdf.table(
        col_widths=(8, 22, 18, 32, 30, 14, 12, 16),
        text_align=("RIGHT", "LEFT", "LEFT", "LEFT", "LEFT", "CENTER", "CENTER", "CENTER"),
        line_height=4.5,
    ) as tabla:
        tabla.row(["N.º", "Fecha", "Tipo", "Oficina", "Autor", "Fojas", "Firma", "Archivos"])
        for a in d.actuaciones:
            tabla.row(
                [
                    str(a.orden),
                    _texto(_hora(a.creada_en, d.zona)),
                    _texto(a.tipo),
                    _texto(a.oficina),
                    _texto(a.autor),
                    _texto(_folios(a)),
                    "Sí" if a.firmada else "-",
                    str(len(a.adjuntos)) if a.adjuntos else "-",
                ]
            )


def _pases(pdf: _Documento) -> None:
    d = pdf.datos
    pdf.ln(6)
    pdf.titulo("Pases")
    if not d.pases:
        pdf.parrafo("Sin pases.")
        return
    pdf.set_font("Helvetica", size=8)
    with pdf.table(col_widths=(22, 30, 30, 30, 40), line_height=4.5) as tabla:
        tabla.row(["Enviado", "De", "A", "Envió", "Recepción"])
        for p in d.pases:
            if p.anulado:
                recepcion = "Anulado"
            elif p.recibido_en is not None:
                recepcion = f"{_hora(p.recibido_en, d.zona)} por {p.recibido_por or '-'}"
            else:
                recepcion = "Sin recibir"
            hacia = f"{p.hacia} (devolución)" if p.devolucion else p.hacia
            tabla.row(
                [
                    _texto(_hora(p.enviado_en, d.zona)),
                    _texto(p.desde),
                    _texto(hacia),
                    _texto(p.enviado_por),
                    _texto(recepcion),
                ]
            )


def _actuaciones(pdf: _Documento) -> None:
    d = pdf.datos
    if not d.actuaciones:
        return
    pdf.add_page()
    pdf.titulo("Actuaciones")
    for a in d.actuaciones:
        if pdf.get_y() > pdf.h - 60:
            pdf.add_page()
        pdf.set_draw_color(180, 180, 180)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(2)
        pdf.titulo(f"{a.orden}. {a.tipo} - {a.oficina}", 11)
        firma = "Firmada electrónicamente por" if a.firmada else "Cargada por"
        pdf.nota(f"{_hora(a.creada_en, d.zona)} - {firma} {a.autor} - Fojas: {_folios(a)}")
        pdf.ln(1)
        if a.formato:
            pdf.set_font("Helvetica", "", 10)
            escribir_con_formato(pdf, leer_html(a.formato))
        else:
            pdf.parrafo(a.texto or "(sin texto)")
        if a.adjuntos:
            pdf.ln(1)
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 5, "Archivos (van al final):", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            for x in a.adjuntos:
                pdf.parrafo(f"- {x.nombre}", 9)
        if a.huella:
            pdf.nota(f"Huella: {a.huella}")
        pdf.ln(4)


def _separador(pdf: _Documento, a: ActuacionPdf, x: AdjuntoPdf, n: int, aviso: str) -> None:
    pdf.add_page()
    pdf.titulo(f"Archivo {n}: {x.nombre}", 12)
    pdf.nota(f"De la actuación {a.orden} ({a.tipo}, {a.oficina}).")
    if x.sha256:
        pdf.nota(f"Huella del archivo: {x.sha256}")
    pdf.ln(2)
    pdf.parrafo(aviso, 9)


def _foto(pdf: _Documento, x: AdjuntoPdf) -> bool:
    """Pone la foto debajo del encabezado, ocupando el resto de la hoja. False si no se pudo."""
    try:
        alto = pdf.h - pdf.get_y() - pdf.b_margin - 2
        ancho = pdf.w - pdf.l_margin - pdf.r_margin
        with Image.open(io.BytesIO(x.contenido)) as imagen:
            imagen.load()
            px_ancho, px_alto = imagen.size
            escala = min(ancho / px_ancho, alto / px_alto)
            pdf.image(imagen, x=pdf.l_margin, w=px_ancho * escala, h=px_alto * escala)
    except Exception:  # noqa: BLE001 - una foto dañada no debe impedir el resto del PDF
        return False
    return True


def armar_pdf(datos: ExpedientePdf) -> bytes:
    pdf = _Documento(datos)
    _caratula(pdf)
    _indice(pdf)
    _pases(pdf)
    _actuaciones(pdf)

    # Los PDF adjuntos se insertan después de su hoja de presentación (índice de la hoja, base 0).
    insertar: list[tuple[int, PdfReader]] = []
    n = 0
    for a in datos.actuaciones:
        for x in a.adjuntos:
            n += 1
            if x.tipo == "application/pdf":
                try:
                    lector = PdfReader(io.BytesIO(x.contenido))
                    if lector.is_encrypted:
                        raise ValueError("protegido")
                    paginas = len(lector.pages)
                except Exception:  # noqa: BLE001 - archivo dañado o con clave
                    _separador(
                        pdf,
                        a,
                        x,
                        n,
                        "No se pudo incluir este PDF (está dañado o protegido con clave). "
                        "Se puede abrir desde el expediente en el sistema.",
                    )
                    continue
                hojas = "1 hoja" if paginas == 1 else f"{paginas} hojas"
                _separador(pdf, a, x, n, f"A continuación, el archivo completo ({hojas}).")
                insertar.append((pdf.page_no() - 1, lector))
            else:
                _separador(pdf, a, x, n, "")
                if not _foto(pdf, x):
                    pdf.parrafo(
                        "No se pudo incluir esta imagen (está dañada). Se puede abrir desde el "
                        "expediente en el sistema.",
                        9,
                    )

    base = bytes(pdf.output())
    if not insertar:
        return base
    salida = PdfWriter()
    salida.append(PdfReader(io.BytesIO(base)))
    desplazamiento = 0
    for hoja, lector in insertar:
        posicion = hoja + 1 + desplazamiento
        for i, pagina in enumerate(lector.pages):
            salida.insert_page(pagina, posicion + i)
        desplazamiento += len(lector.pages)
    for clave, valor in (("/Title", f"Expediente {datos.caratula}"), ("/Author", datos.organismo)):
        salida.add_metadata({clave: valor})
    buffer = io.BytesIO()
    salida.write(buffer)
    return buffer.getvalue()
