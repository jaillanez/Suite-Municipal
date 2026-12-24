"""Numeración, datos y estado de una liquidación de aranceles."""

from __future__ import annotations

from datetime import date

import pytest

from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.liquidacion import (
    Estado,
    Objeto,
    codigo_barras,
    dni_de,
    estado,
    leer_numero_liquidacion,
    numero_visible,
    validar_contribuyente,
    validar_documento,
    validar_objeto,
    validar_referencia,
)

HOY = date(2027, 1, 31)


@pytest.mark.parametrize("texto", ["A-000012/2027", "a 12/2027", " 12 / 2027 ", "A000012/2027"])
def test_leer_numero(texto: str) -> None:
    assert leer_numero_liquidacion(texto) == (2027, 12)


@pytest.mark.parametrize("texto", ["", "12", "A-12-2027", "B-12/2027", "12/27", "12/20270"])
def test_leer_numero_rechaza(texto: str) -> None:
    assert leer_numero_liquidacion(texto) is None


def test_numero_ida_y_vuelta() -> None:
    assert numero_visible(2027, 12) == "A-000012/2027"
    assert leer_numero_liquidacion(numero_visible(2027, 1234567)) == (2027, 1234567)


@pytest.mark.parametrize(
    ("anulada", "cobrada", "vence", "esperado"),
    [
        (False, False, HOY, Estado.PENDIENTE),  # el día del vencimiento todavía se paga
        (False, False, date(2027, 1, 30), Estado.VENCIDA),
        (False, True, date(2027, 1, 30), Estado.COBRADA),
        (True, False, HOY, Estado.ANULADA),
    ],
)
def test_estado(anulada: bool, cobrada: bool, vence: date, esperado: Estado) -> None:
    assert estado(anulada=anulada, cobrada=cobrada, vence_el=vence, hoy=HOY) is esperado


def test_datos_de_quien_paga() -> None:
    assert validar_contribuyente("  Vecino   Ficticio ") == "Vecino Ficticio"
    assert validar_documento("20-00000000-1") == "20000000001"
    assert validar_documento("1.234.567") == "1234567"
    for malo in ("", "123456", "123456789012", "abc"):
        with pytest.raises(RentasInvalida):
            validar_documento(malo)
    for corto in ("", " a "):
        with pytest.raises(RentasInvalida):
            validar_contribuyente(corto)
    with pytest.raises(RentasInvalida):
        validar_referencia("x" * 201)


def test_codigo_de_barras() -> None:
    codigo = codigo_barras(2027, 12)
    assert len(codigo) == 16 and codigo.startswith("190820270000012")
    assert leer_numero_liquidacion(codigo) == (2027, 12)
    # Un número mal leído no trae otra liquidación.
    for i in range(len(codigo)):
        for d in "0123456789":
            if d != codigo[i]:
                assert leer_numero_liquidacion(codigo[:i] + d + codigo[i + 1 :]) is None
    assert leer_numero_liquidacion("6404" + "0" * 46) is None


def test_objeto() -> None:
    assert validar_objeto(Objeto.INMUEBLE, "01-23-456789-00") == "012345678900"
    assert validar_objeto(Objeto.INMUEBLE, "012345678901234") == "012345678901234"
    assert validar_objeto(Objeto.COMERCIO, " 45-b ") == "45-B"
    assert validar_objeto(Objeto.NINGUNO, "123") == ""
    for objeto, malo in (
        (Objeto.INMUEBLE, ""),
        (Objeto.INMUEBLE, "0123456789012"),
        (Objeto.COMERCIO, ""),
        (Objeto.COMERCIO, "x" * 21),
    ):
        with pytest.raises(RentasInvalida):
            validar_objeto(objeto, malo)


def test_dni_de_un_documento() -> None:
    assert dni_de("1234567") == dni_de("01234567") == dni_de("20012345679") == "01234567"
    assert dni_de("30000000001") is None  # una empresa
    assert dni_de("123456789") is None
