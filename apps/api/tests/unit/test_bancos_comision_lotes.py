"""De qué depósito es cada comisión debitada (importes ficticios)."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from municipal.modules.bancos.domain.comision_lotes import Lote, leer_tasas, unir_tasas, vincular
from municipal.modules.bancos.domain.recaudacion import Acredita
from municipal.modules.bancos.domain.reglas import BancoInvalido

TASAS = (D("1.15"), D("2.15"))


def test_cada_comision_con_su_deposito() -> None:
    lotes = [Lote("a", "100", D("10000.00")), Lote("b", "205", D("50000.00"))]
    r = {v.comision: v for v in vincular(lotes, [("x", D("1075.03")), ("y", D("115"))], TASAS)}
    assert (r["x"].lotes, r["x"].tasa, r["x"].coincide) == (("b",), D("2.15"), True)
    assert (r["y"].lotes, r["y"].tasa) == (("a",), D("1.15"))


def test_una_comision_por_varios_comprobantes_seguidos() -> None:
    lotes = [
        Lote("a", "11", D("1000")),
        Lote("b", "12", D("2000")),
        Lote("c", "13", D("3000")),
        Lote("d", "40", D("9000")),
    ]
    r = vincular(lotes, [("x", D("129.00"))], TASAS)
    assert r[0].lotes == ("a", "b", "c") and r[0].total == D("6000")
    # Sin comprobantes seguidos no se juntan: 1000 + 9000 al 1,15 % sería 115.
    assert vincular(lotes[:1] + lotes[3:], [("x", D("115"))], TASAS) == []


def test_si_no_da_el_porcentaje_avisa_solo_sin_dudas() -> None:
    lotes = [Lote("a", "11", D("10000")), Lote("b", "20", D("40000"))]
    r = {v.comision: v for v in vincular(lotes, [("x", D("115")), ("y", D("830"))], TASAS)}
    assert (r["y"].lotes, r["y"].coincide, r["y"].esperada) == (("b",), False, D("860.00"))
    # Dos depósitos posibles: no se elige.
    dudosos = [Lote("a", "11", D("40000")), Lote("b", "20", D("40100"))]
    assert vincular(dudosos, [("y", D("830"))], TASAS) == []
    # Muy lejos de cualquier porcentaje: no se vincula.
    assert vincular(lotes[1:], [("y", D("600"))], TASAS) == []


def test_dos_depositos_iguales_no_se_eligen() -> None:
    lotes = [Lote("a", "11", D("10000")), Lote("b", "20", D("10000"))]
    assert vincular(lotes, [("x", D("115"))], TASAS) == []


def test_leer_tasas() -> None:
    assert unir_tasas(leer_tasas("1,15 %; 2.15;1,15", Acredita.BRUTO)) == "1,15; 2,15"
    assert unir_tasas(leer_tasas("4", Acredita.BRUTO)) == "4"
    assert unir_tasas(leer_tasas("10", Acredita.BRUTO)) == "10"
    assert leer_tasas(" ", Acredita.NETO) == ()
    for malo in ("uno", "0", "1,15,2", "1;2;3;4;5;6"):
        with pytest.raises(BancoInvalido):
            leer_tasas(malo, Acredita.BRUTO)
    with pytest.raises(BancoInvalido):
        leer_tasas("1,15", Acredita.NETO)
