"""Reglas de partida doble, libro mayor y balance de sumas y saldos (sin base de datos)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.contabilidad.application.diario import _juntar
from municipal.modules.contabilidad.domain.asientos import (
    AsientoInvalido,
    LineaNueva,
    MovimientoMayor,
    RenglonBalance,
    contraasiento,
    mayor,
    totales,
    validar_concepto,
    validar_fecha,
    validar_lineas,
)

D = Decimal
CERO = D("0")


def _l(cuenta: str, debe: str = "0", haber: str = "0", detalle: str = "") -> LineaNueva:
    return LineaNueva(cuenta, D(debe), D(haber), detalle)


def test_asiento_valido_normaliza_importes() -> None:
    lineas = validar_lineas([_l("cuenta:a", debe="100.005"), _l("partida:1", haber="100.01")])
    assert [x.debe for x in lineas] == [D("100.01"), D("0.00")]
    assert lineas[1].haber == D("100.01")


@pytest.mark.parametrize(
    ("lineas", "texto"),
    [
        ([_l("cuenta:a", debe="10")], "al menos dos"),
        ([_l("cuenta:a", debe="10"), _l("cuenta:b", haber="9.99")], "no balancea"),
        ([_l("cuenta:a", debe="10", haber="10"), _l("cuenta:b", haber="10")], "uno solo"),
        ([_l("cuenta:a"), _l("cuenta:b", haber="10")], "uno solo"),
        ([_l("cuenta:a", debe="-5"), _l("cuenta:b", haber="-5")], "negativo"),
        ([_l("cuenta:a", debe="5"), _l("cuenta:b", debe="5")], "al Debe y otra al Haber"),
        (
            [_l("cuenta:a", debe="5"), _l("cuenta:a", debe="5"), _l("cuenta:b", haber="10")],
            "sumá los importes",
        ),
        ([_l("", debe="5"), _l("cuenta:b", haber="5")], "elegí la cuenta"),
    ],
)
def test_asiento_invalido(lineas: list[LineaNueva], texto: str) -> None:
    with pytest.raises(AsientoInvalido, match=texto):
        validar_lineas(lineas)


def test_diferencia_en_pesos() -> None:
    with pytest.raises(AsientoInvalido, match=r"\$ 1\.000,00.*\$ 999,00.*\$ 1,00"):
        validar_lineas([_l("cuenta:a", debe="1000"), _l("cuenta:b", haber="999")])


def test_misma_cuenta_en_los_dos_lados_se_permite() -> None:
    assert len(validar_lineas([_l("cuenta:a", debe="5"), _l("cuenta:a", haber="5")])) == 2


def test_contraasiento_invierte() -> None:
    c = contraasiento([_l("cuenta:a", debe="5", detalle="x"), _l("cuenta:b", haber="5")])
    assert [(x.cuenta, x.debe, x.haber, x.detalle) for x in c] == [
        ("cuenta:a", CERO, D("5"), "x"),
        ("cuenta:b", D("5"), CERO, ""),
    ]


def test_concepto_y_fecha() -> None:
    assert validar_concepto("  Pago   de  tasas ") == "Pago de tasas"
    with pytest.raises(AsientoInvalido):
        validar_concepto("ab")
    hoy = date(2026, 12, 8)
    assert validar_fecha(hoy, hoy) == hoy
    with pytest.raises(AsientoInvalido):
        validar_fecha(date(2026, 12, 9), hoy)


def test_mayor_saldo_acumulado() -> None:
    movs = [
        MovimientoMayor(date(2026, 1, 2), 1, D("200"), CERO),
        MovimientoMayor(date(2026, 1, 3), 2, CERO, D("50")),
        MovimientoMayor(date(2026, 1, 4), 3, CERO, D("400")),
    ]
    assert [r.saldo for r in mayor(D("100"), movs)] == [D("300"), D("250"), D("-150")]


def test_balance_de_sumas_y_saldos() -> None:
    renglones = [
        RenglonBalance("cuenta:banco", D("1000"), D("300")),
        RenglonBalance("partida:rec", CERO, D("1000")),
        RenglonBalance("cuenta:gastos", D("300"), CERO),
    ]
    assert renglones[0].saldo_deudor == D("700") and renglones[0].saldo_acreedor == CERO
    assert renglones[1].saldo_acreedor == D("1000")
    t = totales(renglones)
    assert (t.debe, t.haber, t.saldo_deudor, t.saldo_acreedor) == (
        D("1300"),
        D("1300"),
        D("1000"),
        D("1000"),
    )
    assert t.cuadra


def test_juntar_lineas_de_la_misma_cuenta() -> None:
    """Dos retenciones vinculadas a la misma cuenta quedan en una sola línea del Haber."""
    lineas = _juntar(
        [
            _l("partida:gasto", debe="1000", detalle="Pago a proveedor"),
            _l("cuenta:banco", haber="950", detalle="Banco"),
            _l("cuenta:ret", haber="30", detalle="Retención IIBB"),
            _l("cuenta:ret", haber="20", detalle="Retención Ganancias"),
        ]
    )
    assert [(x.cuenta, x.haber, x.detalle) for x in lineas][-1] == (
        "cuenta:ret",
        D("50"),
        "Retención IIBB; Retención Ganancias",
    )
    assert len(validar_lineas(lineas)) == 3
