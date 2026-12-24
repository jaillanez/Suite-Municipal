"""Código de barras de las boletas de Rentas.

Los códigos de prueba se arman con el mismo formato que las boletas reales (municipio «6404»,
tributo «03»), pero con números de boleta ficticios (99xxxxx).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.caja.domain.boleta import (
    BoletaInvalida,
    BoletaVencida,
    digito_verificador,
    leer_codigo,
)


def armar(
    *,
    importe_centavos: int,
    anio: int,
    dia_del_anio: int,
    boleta: int,
    recargo_centavos: int = 0,
    dias: int = 0,
    tributo: str = "03",
) -> str:
    base = (
        f"6404{importe_centavos:08d}{anio % 100:02d}{dia_del_anio:03d}{tributo}"
        f"{boleta:012d}{recargo_centavos:07d}{dias:02d}{0:08d}"
    )
    assert len(base) == 48
    d1 = digito_verificador(base)
    return base + d1 + digito_verificador(base + d1)


def test_verificador_conocido() -> None:
    # Armado a mano con la secuencia 1-3-5-7-9 (el mismo cálculo dio los verificadores de las
    # 8 boletas reales de ejemplo, que no se guardan en el repositorio).
    codigo = armar(importe_centavos=660000, anio=2026, dia_del_anio=41, boleta=9900000)
    assert leer_codigo(codigo).numero == "9900000"
    assert digito_verificador("1") == "0"
    assert digito_verificador("12") == "3"  # (1×1 + 2×3) // 2 = 3


def test_lee_importes_y_vencimientos() -> None:
    codigo = armar(
        importe_centavos=6930000,
        anio=2026,
        dia_del_anio=100,  # 10/04/2026
        boleta=9900001,
        recargo_centavos=495000,
        dias=30,
    )
    b = leer_codigo(f"  {codigo}\n")
    assert b.numero == "9900001"
    assert b.importe_1 == Decimal("69300.00")
    assert b.vencimiento_1 == date(2026, 4, 10)
    assert b.importe_2 == Decimal("74250.00")
    # 10/04 + 30 días = domingo 10/05: se corre al lunes, como en la boleta impresa.
    assert b.vencimiento_2 == date(2026, 5, 11)


def test_importe_segun_el_dia() -> None:
    b = leer_codigo(
        armar(
            importe_centavos=660000,
            anio=2026,
            dia_del_anio=41,
            boleta=9900002,
            recargo_centavos=3203,
            dias=8,
        )
    )
    assert b.a_cobrar(date(2026, 2, 1)) == (Decimal("6600.00"), date(2026, 2, 10))
    assert b.a_cobrar(date(2026, 2, 10)) == (Decimal("6600.00"), date(2026, 2, 10))
    assert b.a_cobrar(date(2026, 2, 11)) == (Decimal("6632.03"), date(2026, 2, 18))
    with pytest.raises(BoletaVencida, match="venció el 18/02/2026"):
        b.a_cobrar(date(2026, 2, 19))


def test_un_solo_vencimiento() -> None:
    b = leer_codigo(armar(importe_centavos=3465000, anio=2026, dia_del_anio=131, boleta=9900003))
    assert b.importe_2 is None and b.vencimiento_2 is None
    assert b.a_cobrar(date(2026, 5, 11))[0] == Decimal("34650.00")
    with pytest.raises(BoletaVencida):
        b.a_cobrar(date(2026, 5, 12))


def test_primer_vencimiento_tal_cual_aunque_sea_domingo() -> None:
    # 27/12/2026 es domingo (día 361): la boleta impresa lo deja así; el 2.º (+3 días) es miércoles.
    b = leer_codigo(
        armar(
            importe_centavos=100,
            anio=2026,
            dia_del_anio=361,
            boleta=9900004,
            recargo_centavos=50,
            dias=3,
        )
    )
    assert b.vencimiento_1 == date(2026, 12, 27)
    assert b.vencimiento_2 == date(2026, 12, 30)
    assert b.a_cobrar(date(2026, 12, 28)) == (Decimal("1.50"), date(2026, 12, 30))


@pytest.mark.parametrize(
    ("codigo", "mensaje"),
    [
        ("", "Pasá el lector"),
        ("6404ABC", "solo números"),
        ("6404006600002604103000004263713000320308000000007", "se leyeron 49"),
        ("64040066000026041030000042637130003203080000000079", "verificadores"),
    ],
)
def test_codigos_invalidos(codigo: str, mensaje: str) -> None:
    with pytest.raises(BoletaInvalida, match=mensaje):
        leer_codigo(codigo)


def test_dia_del_anio_invalido() -> None:
    with pytest.raises(BoletaInvalida, match="vencimiento"):
        leer_codigo(armar(importe_centavos=100, anio=2026, dia_del_anio=0, boleta=1))


def test_dia_del_anio_pasa_al_anio_siguiente() -> None:
    # Como los sellados de Tesorería: emitido el 22/12/2026, trae 387 = 22/01/2027.
    b = leer_codigo(armar(importe_centavos=130000, anio=2026, dia_del_anio=387, boleta=9900005))
    assert b.vencimiento_1 == date(2027, 1, 22)
    assert b.importe_2 is None
    assert b.a_cobrar(date(2026, 12, 24)) == (Decimal("1300.00"), date(2027, 1, 22))
