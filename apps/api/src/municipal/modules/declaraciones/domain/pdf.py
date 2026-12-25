"""La hoja para firmar y el comprobante, en PDF. Solo arma los archivos."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from municipal.modules.declaraciones.domain.reglas import (
    ACTIVIDADES,
    ETIQUETA_CARACTER,
    Caracter,
    Datos,
    renglones_importe,
)
from municipal.modules.expedientes.domain.pdf_expediente import _texto
from municipal.modules.rentas.domain.calculo import Regimen
from municipal.shared.domain.tiempo import formatear_fecha


def cuit_con_guiones(cuit: str) -> str:
    return f"{cuit[:2]}-{cuit[2:10]}-{cuit[10:]}"


class _Hoja(FPDF):
    def __init__(self, organismo: str, titulo: str) -> None:
        super().__init__(format="A4")
        self.set_title(_texto(titulo))
        self.set_author(_texto(organismo))
        self.set_margins(18, 16, 18)
        self.set_auto_page_break(auto=True, margin=16)
        self.add_page()
        self.linea(organismo, negrita=True, tamano=12)
        self.linea("Dirección de Comercio")
        self.ln(4)
        self.linea(titulo, negrita=True, tamano=15, alto=7.5)

    def linea(
        self, texto: str, *, negrita: bool = False, tamano: int = 10, alto: float = 5.5
    ) -> None:
        self.set_font("Helvetica", "B" if negrita else "", tamano)
        self.multi_cell(0, alto, _texto(texto), new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L")

    def bloque(self, titulo: str, filas: Sequence[tuple[str, str]]) -> None:
        self.ln(3)
        self.linea(titulo, negrita=True, tamano=11, alto=7)
        self.set_font("Helvetica", size=10)
        self.set_draw_color(170, 170, 170)
        with self.table(
            col_widths=(68, 106),
            line_height=5.5,
            padding=1.2,
            first_row_as_headings=False,
            text_align=("LEFT", "LEFT"),
        ) as tabla:
            for etiqueta, valor in filas:
                if valor:
                    tabla.row([_texto(etiqueta), _texto(valor)])


def _filas_comercio(d: Datos) -> list[tuple[str, str]]:
    return [
        ("Contribuyente", d.nombre),
        ("CUIT", cuit_con_guiones(d.cuit)),
        ("Comercio", d.comercio),
        ("Domicilio del local", d.domicilio),
        ("Número de comercio", d.numero_comercio),
        ("Actividad", ACTIVIDADES[Regimen(d.actividad)]),
    ]


def hoja_para_firmar(
    d: Datos, *, organismo: str, ejercicio: int, sin_iva: bool, control: str
) -> bytes:
    h = _Hoja(organismo, f"Declaración jurada anual de categorización {ejercicio}")
    h.linea(f"Tasa Comercial. Ordenanza Tributaria Anual {ejercicio}, artículo 19.")
    h.bloque("Comercio", _filas_comercio(d))
    h.bloque(
        "Lo que se declara",
        [
            *renglones_importe(d, ejercicio),
            ("Los importes van", "Sin IVA" if sin_iva else "Con IVA incluido"),
            ("Situación", d.aclaracion),
        ],
    )
    h.ln(5)
    h.linea(
        "Declaro bajo juramento que los datos de esta hoja son correctos y completos, y que "
        "coinciden con lo declarado ante ARCA. Sé que el Municipio puede fiscalizarlos."
    )
    if h.will_page_break(48):
        h.add_page()
    h.ln(24)
    h.linea("." * 62, alto=5)
    h.linea("Firma", alto=5)
    h.linea(f"Aclaración: {d.firmante}", alto=5)
    h.linea(f"DNI {d.dni}. {ETIQUETA_CARACTER[Caracter(d.caracter)]}.", alto=5)
    h.ln(4)
    h.linea(f"Código de control: {control}", tamano=9)
    return bytes(h.output())


def comprobante(
    d: Datos,
    *,
    organismo: str,
    ejercicio: int,
    numero: str,
    presentada: date,
    fuera_de_termino: bool,
    rectifica: str,
    papeles: Sequence[str],
    control: str,
) -> bytes:
    h = _Hoja(organismo, f"Comprobante de presentación n.º {numero}")
    h.linea(f"Declaración jurada anual de categorización {ejercicio}.")
    h.bloque(
        "Presentación",
        [
            ("Fecha", formatear_fecha(presentada)),
            ("Término", "Fuera de término" if fuera_de_termino else "En término"),
            ("Rectifica la n.º", rectifica),
            ("Papeles presentados", ", ".join(papeles)),
            ("Código de control", control),
        ],
    )
    h.bloque("Comercio", _filas_comercio(d))
    h.bloque("Lo que se declaró", renglones_importe(d, ejercicio))
    h.ln(5)
    h.linea(
        "Este comprobante acredita la presentación. La Dirección de Comercio todavía tiene que "
        "revisarla."
    )
    return bytes(h.output())
