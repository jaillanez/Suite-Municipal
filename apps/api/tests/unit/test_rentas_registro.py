"""Reglas de lo que carga Rentas. Datos ficticios."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.registro import (
    EXCEL,
    WORD,
    Condicion,
    DatosComercio,
    DatosContribuyente,
    DatosInmueble,
    TipoInmueble,
    cuit_valido,
    validar_archivo,
    validar_comercio,
    validar_contribuyente,
    validar_inmueble,
)

HOY = date(2027, 1, 15)
PERSONA = DatosContribuyente(documento="00.000.001", nombre=" PRUEBA  UNO ", celular="264 4000000")
CASA = DatosInmueble("99-0000000001", "Calle PRUEBA 1", TipoInmueble.EDIFICADO)
LOCAL = DatosComercio(
    "PRUEBA Kiosco", "Kiosco", "Calle PRUEBA 2", Condicion.MONOTRIBUTO, date(2026, 5, 1)
)


def test_contribuyente_minimo() -> None:
    d = validar_contribuyente(PERSONA)
    assert (d.documento, d.nombre) == ("00000001", "PRUEBA UNO")
    # Alcanza con el correo en lugar del celular.
    assert validar_contribuyente(replace(PERSONA, celular="", correo=" A@Prueba.test ")).correo == (
        "a@prueba.test"
    )


@pytest.mark.parametrize(
    ("cambio", "dice"),
    [
        ({"nombre": ""}, "nombre y apellido"),
        ({"celular": ""}, "celular o el correo"),
        ({"celular": "4000"}, "característica"),
        ({"correo": "sin-arroba"}, "correo"),
        ({"documento": "30000000001"}, "CUIT no es correcto"),
        ({"documento": "000000001"}, "7 u 8 números"),
    ],
)
def test_contribuyente_incompleto(cambio: dict[str, str], dice: str) -> None:
    with pytest.raises(RentasInvalida, match=dice):
        validar_contribuyente(replace(PERSONA, **cambio))  # type: ignore[arg-type]


def test_el_representante_es_solo_de_empresas() -> None:
    assert cuit_valido("30000000007")
    empresa = replace(PERSONA, documento="30-00000000-7", representante="PRUEBA DOS")
    assert validar_contribuyente(empresa).representante == "PRUEBA DOS"
    assert validar_contribuyente(replace(PERSONA, representante="X Y")).representante == ""


def test_inmueble() -> None:
    d = validar_inmueble(
        replace(
            CASA,
            superficie=Decimal("250.555"),
            latitud=Decimal("-31.53751234"),
            longitud=Decimal("-68.598"),
        )
    )
    assert d.nomenclatura == "990000000001"
    assert (d.latitud, d.longitud) == (Decimal("-31.537512"), Decimal("-68.598000"))
    for malo in (
        {"nomenclatura": "123"},
        {"domicilio": ""},
        {"categoria": "G"},
        {"superficie": Decimal(0)},
        {"latitud": Decimal("-31.5")},
        {"latitud": Decimal("31.5"), "longitud": Decimal("-68.5")},
    ):
        with pytest.raises(RentasInvalida):
            validar_inmueble(replace(CASA, **malo))  # type: ignore[arg-type]


def test_comercio() -> None:
    assert validar_comercio(LOCAL, HOY).numero is None
    assert validar_comercio(replace(LOCAL, numero=" 12-a "), HOY).numero == "12-A"
    for malo in (
        {"inicio_el": date(2027, 1, 16)},
        {"rubro": ""},
        {"nomenclatura": "12"},
        {"correo": "x"},
    ):
        with pytest.raises(RentasInvalida):
            validar_comercio(replace(LOCAL, **malo), HOY)  # type: ignore[arg-type]


def _zip(*partes: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for p in partes:
            z.writestr(p, "x")
    return b.getvalue()


def test_archivos_por_su_contenido() -> None:
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 20
    for nombre, contenido, tipo in (
        ("a.pdf", b"%PDF-1.7", "application/pdf"),
        ("foto.bin", b"\xff\xd8\xff\xe0", "image/jpeg"),
        ("a.xlsx", _zip("xl/workbook.xml"), EXCEL),
        ("a.docx", _zip("word/document.xml"), WORD),
        ("a.xls", ole, "application/vnd.ms-excel"),
        ("a.doc", ole, "application/msword"),
    ):
        assert validar_archivo(nombre, contenido, 1).tipo == tipo
    for nombre, contenido, dice in (
        ("a.pdf", b"", "vacío"),
        ("a.pdf", b"MZ programa", "se aceptan"),
        ("a.pdf", b"<html>", "se aceptan"),
        ("a.zip", _zip("otro.txt"), "se aceptan"),
        ("a.msi", ole, "se aceptan"),
        ("a.xlsm", _zip("xl/workbook.xml", "xl/vbaProject.bin"), "macros"),
        ("a.pdf", b"%PDF-" + b"0" * 1024 * 1024, "supera 1 MB"),
    ):
        with pytest.raises(RentasInvalida, match=dice):
            validar_archivo(nombre, contenido, 1)
    assert "/" not in validar_archivo("../../a.pdf", b"%PDF-1.7", 1).nombre
