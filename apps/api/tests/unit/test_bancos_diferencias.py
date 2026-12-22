"""Diferencias para revisar: reglas puras."""

from __future__ import annotations

from decimal import Decimal as D

import pytest

from municipal.modules.bancos.domain import diferencias as d
from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo


def test_conciliar_tiene_que_achicar_la_diferencia() -> None:
    assert d.resto_al_conciliar([D("15300")], D("-15300")) == 0
    assert d.resto_al_conciliar([D("10"), D("5.50")], D("-15")) == D("0.50")
    assert d.resto_al_conciliar([D("-20")], D("21")) == D("1")
    for suelto in ("15300", "0", "-30600", "-40000"):
        with pytest.raises(BancoInvalido):
            d.resto_al_conciliar([D("15300")], D(suelto))


def test_cruzar_pide_los_dos_signos() -> None:
    assert d.resto_al_cruzar([D("100"), D("-100")]) == 0
    assert d.resto_al_cruzar([D("100"), D("-40")]) == D("60")
    for malas in ([D("100")], [D("100"), D("1")], [D("-1"), D("-2")]):
        with pytest.raises(BancoInvalido):
            d.resto_al_cruzar(malas)


def test_con_que_movimiento_pasa_al_libro() -> None:
    assert d.tipo_en_el_libro(D("10"), False) == Tipo.AJUSTE_EGRESO
    assert d.tipo_en_el_libro(D("10"), True) == Tipo.COMISION_RECAUDACION
    assert d.tipo_en_el_libro(D("-10"), False) == Tipo.AJUSTE_INGRESO
    with pytest.raises(BancoInvalido):
        d.tipo_en_el_libro(D("0"), False)


def test_nota() -> None:
    assert d.leer_nota("  falta   un cobro ") == "falta un cobro"
    with pytest.raises(BancoInvalido):
        d.leer_nota("x" * 201)
