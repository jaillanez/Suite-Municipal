"""Parte de Tesorería: importes por ramo, control contra lo confirmado y asiento por el bruto."""

from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.asientos import CuentaContable
from municipal.modules.bancos.domain.parte import (
    Confirmado,
    Medio,
    asiento_parte,
    aviso_parte,
    leer_medio,
    leer_ramos,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.bancos.domain.tarjetas import Ramo

D = Decimal
BANCO = ("banco:1", "Banco San Juan n.º 640/4")


def test_ramos_del_parte() -> None:
    # Renglones del parte real del 27/11: transferencias varios, inmueble y comercio.
    r = leer_ramos({"varios": "49.627,68", "inmuebles": "53.131.236,79", "comercio": "3.591.000"})
    assert list(r) == [Ramo.INMUEBLES, Ramo.COMERCIO, Ramo.VARIOS]
    assert sum(r.values()) == D("56771864.47")
    assert leer_ramos({"inmuebles": "100", "comercio": "", "varios": "0"}) == {
        Ramo.INMUEBLES: D("100")
    }
    with pytest.raises(BancoInvalido, match="al menos un ramo"):
        leer_ramos({"inmuebles": "", "comercio": "0"})
    with pytest.raises(BancoInvalido, match="negativo"):
        leer_ramos({"inmuebles": "-1"})
    assert leer_medio(" QR ") == Medio.QR
    with pytest.raises(BancoInvalido):
        leer_medio("cheque")


def test_control_contra_lo_confirmado() -> None:
    ramos = {Ramo.INMUEBLES: D("1000"), Ramo.COMERCIO: D("500")}
    assert "Falta confirmar $ 500,00" in aviso_parte(ramos, [Confirmado(D("1000"))])
    sobra = aviso_parte(ramos, [Confirmado(D("1000")), Confirmado(D("600"))])
    assert "supera el parte en $ 100,00" in sobra
    assert aviso_parte(ramos, [Confirmado(D("700")), Confirmado(D("800"))]) == ""
    # Un canal que acredita el neto sin bruto cargado no se puede controlar.
    sin_bruto = Confirmado(D("1450"), canal=(7, "QR Santander"), acredita_neto=True)
    assert "sin el bruto" in aviso_parte(ramos, [sin_bruto])


def test_asiento_por_el_bruto_con_comision_del_qr() -> None:
    vinc = {
        k: CuentaContable(k, k, f"cuenta:{k}")
        for k in ("banco:1", "comision:7", "ramo:inmuebles", "ramo:comercio")
    }
    ramos = {Ramo.INMUEBLES: D("1000"), Ramo.COMERCIO: D("500")}
    qr = Confirmado(D("1478.40"), bruto=D("1500"), canal=(7, "QR Santander"), acredita_neto=True)
    a = asiento_parte(vinc, banco=BANCO, ramos=ramos, confirmados=[qr])
    assert a.completo
    assert [(x.clave, x.debe, x.haber) for x in a.lineas] == [
        ("banco:1", D("1478.40"), D("0.00")),
        ("comision:7", D("21.60"), D("0.00")),
        ("ramo:inmuebles", D("0.00"), D("1000")),
        ("ramo:comercio", D("0.00"), D("500")),
    ]


def test_asiento_incompleto_mientras_falte_confirmar() -> None:
    a = asiento_parte({}, banco=BANCO, ramos={Ramo.VARIOS: D("10")}, confirmados=[])
    assert not a.completo and "Falta confirmar" in a.aviso
    assert [x.clave for x in a.lineas] == ["ramo:varios"]
