"""Reglas de la autorización del gasto (sin base)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.gasto.domain.reglas import (
    GastoInvalido,
    Paso,
    ResultadoIntervencion,
    exigir_saldo,
    leer_afectado,
    leer_importe,
    partida_con_puntos,
    paso_actual,
    saldo_partida,
    validar_lineas,
)


def test_leer_importe_formato_argentino() -> None:
    assert leer_importe("1.123.303,74") == Decimal("1123303.74")
    assert leer_importe("1123303.74") == Decimal("1123303.74")
    assert leer_importe("50.000") == Decimal("50000.00")
    assert leer_importe("$ 695.350,00") == Decimal("695350.00")
    for malo in ("0", "-1", "abc", "1,234", "1.5.5"):
        with pytest.raises(GastoInvalido):
            leer_importe(malo)
    assert leer_afectado("0") == Decimal("0.00")


def test_lineas_suman_lo_adjudicado() -> None:
    total = Decimal("1123303.74")
    lineas = validar_lineas([("20102010232", "1.123.303,74")], total)
    assert lineas[0].importe == total
    partes = validar_lineas([("1", "1000000"), ("2", "123303,74")], total)
    assert len(partes) == 2
    with pytest.raises(GastoInvalido, match="coincidir"):
        validar_lineas([("1", "1000000")], total)
    with pytest.raises(GastoInvalido, match="una sola vez"):
        validar_lineas([("1", "1"), ("1", "2")], Decimal("3"))
    with pytest.raises(GastoInvalido):
        validar_lineas([], total)


def test_saldo() -> None:
    saldo = saldo_partida(Decimal("38875000"), Decimal("36659751.20"), Decimal("0"))
    assert saldo == Decimal("2215248.80")  # el saldo de la preventiva 3007 del expediente real
    exigir_saldo("x", Decimal("1123303.74"), saldo)
    with pytest.raises(GastoInvalido, match="saldo suficiente"):
        exigir_saldo("x", Decimal("2215248.81"), saldo)


def test_paso_actual() -> None:
    base = {
        "hay_preventiva": True,
        "con_factibilidad": True,
        "ultima_intervencion": ResultadoIntervencion.FAVORABLE_CON_SALVEDADES,
        "dictamen_conforme_vigente": True,
        "hay_decreto": False,
    }
    assert paso_actual(**{**base, "hay_preventiva": False}) == Paso.PREVENTIVA
    assert paso_actual(**{**base, "con_factibilidad": False}) == Paso.FACTIBILIDAD
    assert paso_actual(**{**base, "ultima_intervencion": None}) == Paso.INTERVENCION
    observada = {**base, "ultima_intervencion": ResultadoIntervencion.OBSERVADA}
    assert paso_actual(**observada) == Paso.INTERVENCION
    assert paso_actual(**{**base, "dictamen_conforme_vigente": False}) == Paso.DICTAMEN
    assert paso_actual(**base) == Paso.DECRETO
    assert paso_actual(**{**base, "hay_decreto": True}) == Paso.AUTORIZADO


def test_partida_como_en_el_papel() -> None:
    assert partida_con_puntos("20102010232") == "02/01/02/01/02/32"
    assert partida_con_puntos("123") == "123"
