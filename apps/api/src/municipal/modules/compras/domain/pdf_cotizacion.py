"""El pedido de cotización en PDF, para imprimir o mandar: qué se pide, hasta cuándo se recibe y
los renglones en blanco para que el proveedor complete a mano. Solo arma el archivo."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

from municipal.modules.expedientes.domain.pdf_expediente import _texto
from municipal.shared.domain.tiempo import formatear_fecha


@dataclass(frozen=True, slots=True)
class RenglonPdf:
    orden: int
    descripcion: str
    cantidad: str
    unidad: str


@dataclass(frozen=True, slots=True)
class CotizacionPdf:
    organismo: str
    oficina: str
    numero: str  # «12/2026»
    expediente: str
    fecha: date
    cierre: datetime | None  # en hora local
    proveedor: str | None
    lugar_entrega: str
    fecha_necesaria: date | None
    condiciones: str
    renglones: tuple[RenglonPdf, ...]
    pliegos: tuple[str, ...] = ()


class _Pdf(FPDF):
    pie = ""

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.cell(0, 5, _texto(f"{self.pie} - Página {self.page_no()}/{{nb}}"), align="R")


def cotizacion_pdf(c: CotizacionPdf) -> bytes:
    pdf = _Pdf(format="A4")
    pdf.pie = f"Pedido de cotización n.º {c.numero}"
    pdf.set_title(_texto(pdf.pie))
    pdf.set_author(_texto(c.organismo))
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    def linea(texto: str, *, negrita: bool = False, tamano: int = 10, alto: float = 5.5) -> None:
        pdf.set_font("Helvetica", "B" if negrita else "", tamano)
        pdf.multi_cell(0, alto, _texto(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L")

    linea(c.organismo, negrita=True, tamano=12)
    linea(c.oficina)
    pdf.ln(3)
    linea(f"Pedido de cotización n.º {c.numero}", negrita=True, tamano=15, alto=8)
    linea(f"Expediente {c.expediente}. Fecha: {formatear_fecha(c.fecha)}")
    pdf.ln(2)
    linea(f"Señores: {c.proveedor or '.' * 80}", negrita=c.proveedor is not None)
    linea("Les pedimos precio por lo siguiente. Pueden cotizar todo o solo algunos renglones.")
    if c.cierre is not None:
        linea(
            f"Se reciben presupuestos hasta el {c.cierre:%d/%m/%Y} a las {c.cierre:%H:%M}.",
            negrita=True,
        )
    if c.lugar_entrega:
        linea(f"Lugar de entrega: {c.lugar_entrega}")
    if c.fecha_necesaria is not None:
        linea(f"Se necesita para el {formatear_fecha(c.fecha_necesaria)}")
    if c.condiciones:
        linea(f"Condiciones: {c.condiciones}")
    if c.pliegos:
        linea(
            "Este pedido lleva pliego: "
            + "; ".join(c.pliegos)
            + f". Se baja con el enlace personal o se retira en {c.oficina}."
        )
    pdf.ln(3)

    pdf.set_font("Helvetica", size=9)
    pdf.set_draw_color(130, 130, 130)
    with pdf.table(
        col_widths=(10, 76, 20, 26, 24, 24),
        text_align=("CENTER", "LEFT", "RIGHT", "LEFT", "RIGHT", "RIGHT"),
        line_height=5.5,
        padding=1,
        headings_style=FontFace(emphasis="BOLD", fill_color=(235, 238, 242)),
    ) as tabla:
        tabla.row(
            [_texto(t) for t in ("N.º", "Artículo", "Cantidad", "Unidad", "Precio unit.", "Total")]
        )
        for r in c.renglones:
            tabla.row([str(r.orden), _texto(r.descripcion), r.cantidad, _texto(r.unidad), "", ""])
        fila = tabla.row()
        fila.cell("Total", colspan=5, align="RIGHT")
        fila.cell("")
    pdf.ln(4)
    if pdf.will_page_break(50):
        pdf.add_page()
    puntos = "." * 90
    for etiqueta in ("Presupuesto válido hasta", "Plazo de entrega", "Forma de pago"):
        linea(f"{etiqueta}: {puntos}", alto=8)
    pdf.ln(14)
    linea("Firma, aclaración y sello del proveedor", alto=5)
    return bytes(pdf.output())
