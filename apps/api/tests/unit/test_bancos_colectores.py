"""Colectores: validaciones, comisión del colector y asiento de la rendición por lo cobrado."""

from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.asientos import CuentaContable
from municipal.modules.bancos.domain.colectores import (
    CLAVE_EFECTIVO,
    Destino,
    asiento_rendicion,
    comision,
    leer_destino,
    leer_porcentaje,
    validar_detalle,
    validar_nombre,
    validar_numero_colector,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.bancos.domain.tarjetas import Ramo

D = Decimal


def test_comision_del_informe_real_de_colector() -> None:
    # Informe de colector n.º 56: 10 % sobre 116.318,24 = 11.631,82.
    assert comision(D("116318.24"), D("10")) == D("11631.82")
    assert comision(D("0.05"), D("10")) == D("0.01")  # redondeo a favor del centavo
    assert comision(D("100"), D("0")) == D("0.00")


def test_porcentaje_numero_nombre_y_detalle() -> None:
    assert leer_porcentaje("7,5") == D("7.5") and leer_porcentaje(10) == D("10")
    for malo in ("-1", "100,01"):
        with pytest.raises(BancoInvalido, match="de 0 a 100"):
            leer_porcentaje(malo)
    assert validar_numero_colector(" 56 ") == 56
    for malo in ("0", "abc", None, "100000"):
        with pytest.raises(BancoInvalido):
            validar_numero_colector(malo)
    assert validar_nombre("  Juan   Pérez ") == "Juan Pérez"
    with pytest.raises(BancoInvalido):
        validar_nombre(" x ")
    with pytest.raises(BancoInvalido):
        validar_detalle("a" * 301)


def test_destino() -> None:
    assert leer_destino(" BANCO ") == Destino.BANCO
    with pytest.raises(BancoInvalido, match="cómo entregó"):
        leer_destino("cheque")


def _vinculos(*claves: str) -> dict[str, CuentaContable]:
    return {k: CuentaContable(k, k, f"cuenta:{k}") for k in claves}


def test_asiento_en_efectivo_va_por_el_bruto_sin_comision() -> None:
    vinc = _vinculos(CLAVE_EFECTIVO, "ramo:inmuebles")
    a = asiento_rendicion(vinc, destino=Destino.EFECTIVO, ramo=Ramo.INMUEBLES, importe=D("100"))
    assert a.completo
    assert [(x.clave, x.debe, x.haber) for x in a.lineas] == [
        ("colector:efectivo", D("100"), D("0.00")),
        ("ramo:inmuebles", D("0.00"), D("100")),
    ]


def test_asiento_con_banco_o_tarjeta() -> None:
    a = asiento_rendicion(
        {},
        destino=Destino.BANCO,
        ramo=Ramo.COMERCIO,
        importe=D("50"),
        banco=("banco:1", "Banco San Juan"),
    )
    assert [x.clave for x in a.lineas] == ["banco:1", "ramo:comercio"]
    assert not a.completo and len(a.faltan) == 2
    with pytest.raises(BancoInvalido, match="cuenta bancaria"):
        asiento_rendicion({}, destino=Destino.BANCO, ramo=Ramo.VARIOS, importe=D("1"))
    t = asiento_rendicion({}, destino=Destino.TARJETA_DEBITO, ramo=Ramo.VARIOS, importe=D("1"))
    assert [x.clave for x in t.lineas] == ["puente:debito", "ramo:varios"]
