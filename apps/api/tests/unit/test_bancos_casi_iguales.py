"""Conciliación: parejas casi iguales, canal del libro y diferencias de canal en el resumen."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.recaudacion import Canal, canal_del_libro
from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Candidato,
    leer_tolerancia_importe,
    proponer_casi_iguales,
    resumir,
)

D = Decimal
DIA = date(2026, 1, 12)


def test_casi_iguales_solo_sin_dudas() -> None:
    renglones = [
        Candidato("r1", DIA, D("22868.94"), ""),  # libro 22.868,04: casi igual
        Candidato("r2", DIA, D("98959.00"), ""),  # libro 98.959,43: casi igual
        Candidato("r3", DIA, D("500.00"), ""),  # dos movimientos cerca: dudoso
        Candidato("r4", DIA, D("700.00"), ""),  # tiene uno exacto: no se propone
        Candidato("r5", date(2026, 1, 13), D("1000.00"), ""),  # otro día
        Candidato("r6", DIA, D("-300.00"), ""),  # signo distinto
    ]
    movimientos = [
        Candidato("m1", DIA, D("22868.04"), ""),
        Candidato("m2", DIA, D("98959.43"), ""),
        Candidato("m3", DIA, D("500.50"), ""),
        Candidato("m4", DIA, D("499.60"), ""),
        Candidato("m5", DIA, D("700.00"), ""),
        Candidato("m6", DIA, D("700.30"), ""),
        Candidato("m7", DIA, D("1000.20"), ""),
        Candidato("m8", DIA, D("300.10"), ""),
    ]
    assert proponer_casi_iguales(renglones, movimientos, D("1")) == [
        ("r1", "m1", D("0.90")),
        ("r2", "m2", D("-0.43")),
    ]
    # Con una tolerancia menor, la de 90 centavos queda afuera.
    assert proponer_casi_iguales(renglones, movimientos, D("0.50")) == [("r2", "m2", D("-0.43"))]


def test_tolerancia_importe() -> None:
    assert leer_tolerancia_importe("1") == D("1.00")
    assert leer_tolerancia_importe("0,50") == D("0.50")
    for malo in ("0", "-1", "101", "", None):
        with pytest.raises(BancoInvalido):
            leer_tolerancia_importe(malo)


def test_canal_del_libro() -> None:
    plus = Canal("p", "Plus Pago", ("CR BOTON PAGO",), frases_libro=("PLUS PAGO", "PLUS PAGOS"))
    red = Canal("r", "Red Link", ("PAGO PAS RED LINK",), frases_libro=("RECAUD.RED LINK",))
    sin = Canal("s", "Sin frases", ("X",))
    canales = [plus, red, sin]
    assert canal_del_libro("DEBITOS VARIOS · PLUS PAGOS", canales) is plus
    assert canal_del_libro("RECAUD.RED LINK 12/01", canales) is red
    assert canal_del_libro("DEBITOS VARIOS · INM TRANSF 12/01", canales) is None


def test_resumen_resta_diferencias_de_canal() -> None:
    # El libro tiene $ 30 cobrados que el banco acredita el mes siguiente.
    r = resumir(
        saldo_libro=D("3800"),
        ingresos_pendientes=D("0"),
        egresos_pendientes=D("0"),
        saldo_inicial_extracto=D("0"),
        suma_renglones=D("3770"),
        saldo_final_extracto=D("3770"),
        diferencias_canal=D("30"),
    )
    assert r.saldo_ajustado == D("3770.00") and r.diferencia == 0 and r.concilia
    assert r.diferencias_canal == D("30.00")
