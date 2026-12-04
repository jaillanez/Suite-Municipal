"""Reglas del libro banco, la conciliación y la caja (sin base de datos)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.reglas import (
    BancoInvalido,
    Candidato,
    Tipo,
    con_signo,
    leer_extracto,
    leer_importe,
    leer_importe_firmado,
    leer_saldo,
    leer_tipo_manual,
    mismo_comprobante,
    proponer_pares,
    resumir,
    validar_periodo,
)
from municipal.modules.caja.domain.reglas import (
    CajaInvalida,
    arqueo,
    exigir_efectivo_disponible,
    validar_cheque,
    validar_documento,
)

D = Decimal


@pytest.mark.parametrize(
    ("texto", "valor"),
    [("1.234,56", "1234.56"), ("1234,5", "1234.50"), ("1234.56", "1234.56"), ("1.000", "1000.00")],
)
def test_leer_importe(texto: str, valor: str) -> None:
    assert leer_importe(texto) == D(valor)


@pytest.mark.parametrize("texto", ["0", "-5", "abc", "1,234"])
def test_leer_importe_invalido(texto: str) -> None:
    with pytest.raises(BancoInvalido):
        leer_importe(texto if texto != "1,234" else "1,2345")


def test_saldos_y_signos() -> None:
    assert leer_saldo("-1.500,00") == D("-1500.00")
    assert leer_saldo("(250,00)") == D("-250.00")
    assert leer_importe_firmado("-350") == D("-350.00")
    with pytest.raises(BancoInvalido):
        leer_importe_firmado("0")
    assert con_signo("egreso", D("10")) == D("-10")


def test_tipo_manual() -> None:
    assert leer_tipo_manual("debito_bancario") == Tipo.DEBITO_BANCARIO
    for malo in ("pago", "transferencia_salida", "x", ""):
        with pytest.raises(BancoInvalido):
            leer_tipo_manual(malo)


def test_periodo() -> None:
    hoy = date(2026, 12, 4)
    validar_periodo(date(2026, 11, 1), date(2026, 11, 30), hoy)
    with pytest.raises(BancoInvalido):
        validar_periodo(date(2026, 11, 30), date(2026, 11, 1), hoy)
    with pytest.raises(BancoInvalido):
        validar_periodo(date(2026, 12, 1), date(2026, 12, 31), hoy)


def test_extracto_con_debito_y_credito() -> None:
    texto = (
        "Fecha;Descripción;Referencia;Débito;Crédito\n"
        "01/11/2026;COMISION;;1.500,00;\n"
        "\n"
        "02/11/2026;TRANSF RECIBIDA;55;;20.000,00\n"
    )
    renglones = leer_extracto(texto)
    assert [(r.fecha.day, r.importe, r.comprobante) for r in renglones] == [
        (1, D("-1500.00"), ""),
        (2, D("20000.00"), "55"),
    ]


def test_extracto_con_importe_y_tabulaciones() -> None:
    texto = "FECHA\tCONCEPTO\tIMPORTE\n2026-11-03\tIMP LEY 25413\t-350,00\n"
    (r,) = leer_extracto(texto)
    assert r.importe == D("-350.00") and r.concepto == "IMP LEY 25413"


@pytest.mark.parametrize(
    ("texto", "mensaje"),
    [
        ("", "Pegá"),
        ("solo una columna\n1", "columnas"),
        ("Concepto;Importe\nX;1", "Fecha"),
        ("Fecha;Concepto\n01/11/2026;X", "Importe"),
        ("Fecha;Importe\n32/11/2026;1", "Fila 2"),
        ("Fecha;Débito;Crédito\n01/11/2026;1;1", "Fila 2"),
        ("Fecha;Importe\n", "renglones"),
    ],
)
def test_extracto_invalido(texto: str, mensaje: str) -> None:
    with pytest.raises(BancoInvalido, match=mensaje):
        leer_extracto(texto)


def test_mismo_comprobante() -> None:
    assert mismo_comprobante("Cheque 00012345", "12345")
    assert not mismo_comprobante("", "")
    assert not mismo_comprobante("Transf. A", "B")


def test_proponer_pares() -> None:
    d = date(2026, 11, 10)
    renglones = [
        Candidato("r1", d, D("-1500"), ""),
        Candidato("r2", d, D("-100"), "Cheque 9"),
        Candidato("r3", d, D("-100"), ""),  # ambiguo: dos movimientos de $ 100
        Candidato("r4", date(2026, 12, 1), D("50"), ""),  # fuera de la tolerancia
    ]
    movimientos = [
        Candidato("m1", date(2026, 11, 8), D("-1500"), ""),
        Candidato("m2", d, D("-100"), "Cheque 0009"),
        Candidato("m3", d, D("-100"), ""),
        Candidato("m4", d, D("-100"), ""),
        Candidato("m5", date(2026, 11, 1), D("50"), ""),
    ]
    pares = proponer_pares(renglones, movimientos, 5)
    assert set(pares) == {("r1", "m1"), ("r2", "m2")}


def test_resumen() -> None:
    r = resumir(
        saldo_libro=D("87650"),
        ingresos_pendientes=D("0"),
        egresos_pendientes=D("30000"),
        saldo_inicial_extracto=D("100000"),
        suma_renglones=D("17650"),
        saldo_final_extracto=D("117650"),
    )
    assert r.concilia and r.saldo_ajustado == D("117650.00")
    r = resumir(
        saldo_libro=D("87650"),
        ingresos_pendientes=D("0"),
        egresos_pendientes=D("0"),
        saldo_inicial_extracto=D("100000"),
        suma_renglones=D("17000"),
        saldo_final_extracto=D("117650"),
    )
    assert not r.concilia and not r.extracto_cuadra and r.diferencia == D("30000.00")


def test_arqueo() -> None:
    a = arqueo(
        fondo_inicial=D("5000"),
        cobrado_efectivo=D("1500"),
        depositado_efectivo=D("1500"),
        contado=D("4900"),
    )
    assert (a.esperado, a.diferencia) == (D("5000.00"), D("-100.00"))
    assert (
        arqueo(fondo_inicial=D("0"), cobrado_efectivo=D("1"), depositado_efectivo=D("0")).diferencia
        is None
    )
    with pytest.raises(CajaInvalida, match=r"\$ 6\.500,00"):
        exigir_efectivo_disponible(D("6500"), D("7000"))


def test_datos_del_cobro() -> None:
    assert validar_documento("20-27350028-7") == "20273500287"
    assert validar_documento("") == ""
    with pytest.raises(CajaInvalida):
        validar_documento("12")
    assert validar_cheque(" Banco  Nación ", "00012345") == ("Banco Nación", "00012345")
    with pytest.raises(CajaInvalida):
        validar_cheque("Banco", "")
