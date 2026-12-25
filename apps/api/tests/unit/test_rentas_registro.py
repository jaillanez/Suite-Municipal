"""Reglas de lo que carga Rentas. Datos ficticios."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.registro import (
    EXCEL,
    WORD,
    Anuncio,
    DatosComercio,
    DatosContribuyente,
    DatosInmueble,
    Domicilio,
    cuit_valido,
    encuadre,
    falta_comercio,
    falta_contribuyente,
    falta_inmueble,
    nombre_completo,
    validar_archivo,
    validar_comercio,
    validar_contribuyente,
    validar_inmueble,
)

HOY = date(2027, 1, 15)
CALLE = Domicilio(calle="Calle PRUEBA", numero="1")
PERSONA = DatosContribuyente(documento="00.000.001", apellido=" PRUEBA ", nombres="Uno  Dos")
EMPRESA = DatosContribuyente(documento="30-00000000-7", razon_social="PRUEBA SRL")
CASA = DatosInmueble("99-0000000001")
LOCAL = DatosComercio("PRUEBA Kiosco")


def test_contribuyente_minimo() -> None:
    d = validar_contribuyente(PERSONA)
    assert (d.documento, nombre_completo(d)) == ("00000001", "PRUEBA Uno Dos")
    # Se guarda igual, y dice qué falta.
    assert falta_contribuyente(d) == [
        "Condición ante el IVA",
        "Domicilio real",
        "Celular o correo",
    ]
    completo = replace(d, condicion_iva="sin_inscripcion", real=CALLE, correo="a@prueba.test")
    assert falta_contribuyente(completo) == []


@pytest.mark.parametrize(
    ("cambio", "dice"),
    [
        ({"apellido": ""}, "apellido"),
        ({"nombres": ""}, "nombres"),
        ({"celular": "4000"}, "característica"),
        ({"correo": "sin-arroba"}, "correo"),
        ({"documento": "30000000001"}, "CUIT no es correcto"),
        ({"documento": "000000001"}, "7 u 8 números"),
        ({"documento": "30-00000000-7"}, "razón social"),
        ({"condicion_iva": "otra"}, "lista"),
        ({"condicion_iva": "monotributo", "categoria_monotributo": "Z"}, "lista"),
        ({"fiscal": Domicilio()}, "mismo que el domicilio real"),
        ({"real": Domicilio(codigo_postal="54-0")}, "código postal"),
        ({"real": Domicilio(cardinal="X")}, "Norte, Sur"),
    ],
)
def test_contribuyente_mal_cargado(cambio: dict[str, Any], dice: str) -> None:
    with pytest.raises(RentasInvalida, match=dice):
        validar_contribuyente(replace(PERSONA, **cambio))


def test_persona_y_empresa_tienen_datos_distintos() -> None:
    assert cuit_valido("30000000007")
    empresa = replace(
        EMPRESA,
        apellido="X",
        naturaleza="srl",
        representante="PRUEBA DOS",
        representante_documento="00.000.002",
    )
    d = validar_contribuyente(empresa)
    assert (d.apellido, d.representante, d.representante_documento) == (
        "",
        "PRUEBA DOS",
        "00000002",
    )
    assert falta_contribuyente(validar_contribuyente(EMPRESA))[:3] == [
        "Condición ante el IVA",
        "Naturaleza jurídica",
        "Representante",
    ]
    p = validar_contribuyente(replace(PERSONA, naturaleza="srl", representante="X Y"))
    assert (p.naturaleza, p.representante) == ("", "")


def test_condicion_ante_arca() -> None:
    d = validar_contribuyente(replace(PERSONA, condicion_iva="monotributo"))
    assert falta_contribuyente(d)[:2] == ["CUIT", "Categoría de monotributo"]
    # La categoría es solo del monotributo.
    otro = replace(PERSONA, condicion_iva="exento", categoria_monotributo="B")
    assert validar_contribuyente(otro).categoria_monotributo == ""


def test_domicilio_en_un_renglon() -> None:
    d = Domicilio("PRUEBA", "50", "O", "2", "B", "Uno", "C", "4", "Rivadavia", "San Juan", "5400")
    assert d.linea() == (
        "PRUEBA 50 Oeste, piso 2, depto. o local B, barrio Uno, manzana C, casa 4, Rivadavia, "
        "San Juan, CP 5400"
    )
    assert Domicilio(barrio="Uno", manzana="C", casa="4").completo
    assert not Domicilio(calle="PRUEBA").completo
    assert Domicilio().vacio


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
    assert falta_inmueble(d) == ["Domicilio", "Edificado o baldío", "Categoría"]
    # Las unidades resultantes son solo de lo subdividido (art. 14 a).
    assert validar_inmueble(replace(CASA, unidades_resultantes=3)).unidades_resultantes is None
    dividido = validar_inmueble(replace(CASA, subdivision="mensura"))
    assert "Unidades resultantes" in falta_inmueble(dividido)
    malos: tuple[dict[str, Any], ...] = (
        {"nomenclatura": "123"},
        {"categoria": "G"},
        {"tipo": "x"},
        {"distrito": "x"},
        {"superficie": Decimal(0)},
        {"superficie_cubierta": Decimal(-1)},
        {"unidades_excedentes": 1, "propiedad_horizontal": True},
        {"unidades_excedentes": 1, "tipo": "baldio"},
        {"latitud": Decimal("-31.5")},
        {"latitud": Decimal("31.5"), "longitud": Decimal("-68.5")},
    )
    for malo in malos:
        with pytest.raises(RentasInvalida):
            validar_inmueble(replace(CASA, **malo))


def test_comercio() -> None:
    assert validar_comercio(LOCAL, HOY).numero is None
    d = validar_comercio(
        replace(
            LOCAL,
            numero=" 12-a ",
            alumnos=20,
            concesion_hasta=HOY,
            ingresos_mes=date(2026, 12, 31),
            anuncios=(Anuncio("led", Decimal("4.5"), 2),),
        ),
        HOY,
    )
    # Lo que no es de su modalidad o su régimen no se guarda.
    assert (d.numero, d.alumnos, d.concesion_hasta) == ("12-A", None, None)
    assert d.ingresos_mes == date(2026, 12, 1)
    assert d.anuncios[0].linea() == "Pantalla LED: 2 de 4,5 m²"
    malos: tuple[dict[str, Any], ...] = (
        {"nombre": ""},
        {"inicio_el": date(2027, 1, 16)},
        {"inscripto_el": date(2027, 1, 16)},
        {"nomenclatura": "12"},
        {"correo": "x"},
        {"zona": "C"},
        {"regimen": "monotributo"},  # sale de la condición ante ARCA
        {"ingresos": Decimal(-1)},
        {"anuncios": (Anuncio("", Decimal(1)),)},
        {"anuncios": (Anuncio("led", Decimal(1)),) * 31},
    )
    for malo in malos:
        with pytest.raises(RentasInvalida):
            validar_comercio(replace(LOCAL, **malo), HOY)


def test_que_le_falta_a_un_comercio_segun_como_paga() -> None:
    d = replace(
        LOCAL,
        rubro="Kiosco",
        partes=CALLE,
        nomenclatura="990000000001",
        inicio_el=HOY,
        inscripto_el=HOY,
        superficie=Decimal(20),
    )
    assert falta_comercio(d, "monotributo") == []
    assert falta_comercio(d, "") == ["Condición ante el IVA del contribuyente"]
    assert falta_comercio(d, "responsable_inscripto") == ["Zona", "Ingresos declarados"]
    assert falta_comercio(replace(d, regimen="bancos"), "") == ["Zona"]
    assert falta_comercio(replace(d, regimen="educativo"), "") == ["Matrícula"]
    ambulante = replace(LOCAL, modalidad="ambulante", inicio_el=HOY, inscripto_el=HOY)
    assert falta_comercio(ambulante, "") == ["Rubro"]
    assert falta_comercio(replace(d, modalidad="kiosco"), "monotributo") == [
        "Zona",
        "Vencimiento de la concesión",
    ]


def test_encuadre() -> None:
    assert encuadre("local", "", "A", "monotributo", "C") == "Monotributo, categoría C"
    assert encuadre("local", "", "A", "responsable_inscripto", "") == (
        "Régimen General (Responsable Inscripto), Zona A"
    )
    assert encuadre("local", "bancos", "B", "monotributo", "C") == (
        "Bancos y entidades financieras, Zona B"
    )
    assert encuadre("local", "", "", "", "") == ""
    assert encuadre("diarios", "", "", "monotributo", "C") == "Puesto de diarios y revistas"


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
