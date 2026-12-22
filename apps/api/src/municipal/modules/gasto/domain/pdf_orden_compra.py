"""La orden de compra en PDF, para imprimir, firmar y mandar al proveedor. Solo arma el archivo."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from fpdf.fonts import FontFace

from municipal.modules.expedientes.domain.pdf_expediente import _texto
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import formatear_fecha


@dataclass(frozen=True, slots=True)
class RenglonOrden:
    orden: int
    descripcion: str
    cantidad: str
    unidad: str
    precio: Decimal
    importe: Decimal


@dataclass(frozen=True, slots=True)
class OrdenCompraPdf:
    organismo: str
    oficina: str
    numero: str  # «12/2026»
    fecha: date
    expediente: str
    decreto: str
    proveedor: str
    cuit: str
    plazo_entrega: str
    entregar_antes: date | None
    lugar_entrega: str
    forma_pago: str
    observaciones: str
    anulada: bool
    total: Decimal
    renglones: tuple[RenglonOrden, ...]
    vencimientos: tuple[date, ...]  # vacío si no es un servicio mensual


class _Pdf(FPDF):
    pie = ""

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.cell(0, 5, _texto(f"{self.pie} - Página {self.page_no()}/{{nb}}"), align="R")


def _precio(valor: Decimal) -> str:
    """Los precios tienen hasta 4 decimales: se muestran los que haga falta, mínimo 2."""
    entero, _, dec = f"{valor:.4f}".partition(".")
    dec = dec.rstrip("0").ljust(2, "0")
    return f"$ {int(entero):,}".replace(",", ".") + f",{dec}"


def orden_compra_en_pdf(o: OrdenCompraPdf) -> bytes:
    pdf = _Pdf(format="A4")
    pdf.pie = f"Orden de compra n.º {o.numero}"
    pdf.set_title(_texto(pdf.pie))
    pdf.set_author(_texto(o.organismo))
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    def linea(texto: str, *, negrita: bool = False, tamano: int = 10, alto: float = 5.5) -> None:
        pdf.set_font("Helvetica", "B" if negrita else "", tamano)
        pdf.multi_cell(0, alto, _texto(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L")

    linea(o.organismo, negrita=True, tamano=12)
    linea(o.oficina)
    pdf.ln(3)
    linea(f"Orden de compra n.º {o.numero}", negrita=True, tamano=15, alto=8)
    if o.anulada:
        linea("ANULADA", negrita=True, tamano=14, alto=8)
    linea(
        f"Fecha: {formatear_fecha(o.fecha)}. Expediente {o.expediente}. Autorizada por el decreto "
        f"n.º {o.decreto}."
    )
    pdf.ln(2)
    linea(f"Señores: {o.proveedor}", negrita=True)
    linea(f"CUIT {o.cuit}")
    linea("Sírvanse proveer lo siguiente, a los precios que presupuestaron:")
    pdf.ln(2)
    pdf.set_font("Helvetica", size=9)
    pdf.set_draw_color(130, 130, 130)
    with pdf.table(
        col_widths=(10, 70, 20, 24, 28, 28),
        text_align=("CENTER", "LEFT", "RIGHT", "LEFT", "RIGHT", "RIGHT"),
        line_height=5.5,
        padding=1,
        headings_style=FontFace(emphasis="BOLD", fill_color=(235, 238, 242)),
    ) as tabla:
        tabla.row(
            [_texto(t) for t in ("N.º", "Artículo", "Cantidad", "Unidad", "Precio unit.", "Total")]
        )
        for r in o.renglones:
            tabla.row(
                [
                    str(r.orden),
                    _texto(r.descripcion),
                    r.cantidad,
                    _texto(r.unidad),
                    _precio(r.precio),
                    formatear_pesos(r.importe),
                ]
            )
        fila = tabla.row()
        negrita = FontFace(emphasis="BOLD")
        fila.cell("Total", colspan=5, align="RIGHT", style=negrita)
        fila.cell(formatear_pesos(o.total), style=negrita)
    pdf.ln(4)
    for etiqueta, valor in (
        ("Plazo de entrega", o.plazo_entrega),
        ("Entregar antes del", formatear_fecha(o.entregar_antes) if o.entregar_antes else ""),
        ("Lugar de entrega", o.lugar_entrega),
        ("Forma de pago", o.forma_pago),
        ("Observaciones", o.observaciones),
    ):
        if valor:
            linea(f"{etiqueta}: {valor}")
    if o.vencimientos:
        linea(
            f"Servicio mensual en {len(o.vencimientos)} meses. Vencimientos: "
            + ", ".join(formatear_fecha(v) for v in o.vencimientos)
            + "."
        )
    linea("La factura tiene que nombrar esta orden de compra y coincidir con lo entregado.")
    if pdf.will_page_break(45):
        pdf.add_page()
    pdf.ln(24)
    linea("." * 60, alto=5)
    linea(f"Firma y sello de {o.oficina}", alto=5)
    return bytes(pdf.output())
