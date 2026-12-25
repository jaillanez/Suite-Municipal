"""La declaración jurada de los comercios: datos, papeles, término, pasos y encuadre (OTA 2027)."""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.declaraciones.domain import pdf
from municipal.modules.declaraciones.domain.reglas import (
    CAMPOS,
    SIN_DATOS,
    Datos,
    DeclaracionInvalida,
    Estado,
    Papel,
    Parte,
    categoria,
    codigo_control,
    exigir_paso,
    fuera_de_termino,
    papeles_que_faltan,
    partes_que_faltan,
    validar,
    validar_parte,
)
from municipal.modules.rentas.domain.calculo import Regimen, Tarifa
from tests.unit.test_rentas_reglas import _ota

BASE = Datos(
    cuit="30-50000000-3",
    nombre="PRUEBA Almacén SRL",
    comercio="PRUEBA Don Pepe",
    domicilio="Calle PRUEBA 123",
    numero_comercio="",
    actividad="general",
    situacion="diciembre",
    importe=Decimal("30000000"),
    ventas=None,
    compras=None,
    alumnos=None,
    aclaracion="",
    firmante="Ana PRUEBA",
    dni="30.123.456",
    caracter="titular",
    correo="ANA@prueba.test",
    telefono="264 400-0000",
)


@pytest.fixture
def t() -> Tarifa:
    return Tarifa({v.codigo: v for v in _ota()})


@pytest.mark.parametrize(
    ("monto", "esperada"),
    [
        ("1", "Categoría I"),
        ("30000000", "Categoría I"),
        ("30000000.01", "Categoría II"),
        ("30000001", "Categoría II"),
        ("100000000", "Categoría II"),
        ("100000001", "Categoría III"),
        ("360000000", "Categoría III"),
        ("360000001", "Gran Contribuyente"),
        ("0", ""),
    ],
)
def test_categoria_en_cada_limite(t: Tarifa, monto: str, esperada: str) -> None:
    assert categoria(t, Regimen.GENERAL, Decimal(monto)) == esperada


def test_categorias_especiales(t: Tarifa) -> None:
    mucho = Decimal("400000000")
    assert categoria(t, Regimen.SEGUROS, Decimal(1)) == "Categoría IV"
    assert categoria(t, Regimen.BANCOS, Decimal(1)) == "Categoría V"
    assert categoria(t, Regimen.BEBIDAS, mucho) == "Categoría III"  # art. 21 d
    assert categoria(t, Regimen.COMBUSTIBLES, mucho) == ""  # la ordenanza no lo dice
    assert categoria(t, Regimen.EDUCATIVO, mucho) == ""


def test_normaliza() -> None:
    d = validar(BASE)
    assert (d.cuit, d.dni, d.correo) == ("30500000003", "30123456", "ana@prueba.test")
    # Lo que no corresponde a la actividad no se guarda.
    d = validar(replace(BASE, alumnos=5, ventas=Decimal(1), compras=Decimal(1)))
    assert (d.alumnos, d.ventas, d.compras) == (None, None, None)


@pytest.mark.parametrize(
    "cambios",
    [
        {"cuit": "30-50000000-4"},
        {"cuit": "30123456"},
        {"importe": None},
        {"importe": Decimal("-1")},
        {"importe": Decimal("NaN")},
        {"actividad": "monotributo"},
        {"situacion": "estacional"},  # falta explicarla
        {"situacion": "primer_mes", "aclaracion": "Abrí en enero"},  # solo combustibles
        {"actividad": "educativo"},
        {"actividad": "combustibles", "ventas": Decimal(1), "compras": Decimal(2)},
        {"dni": "123"},
        {"correo": "ana"},
        {"telefono": "4000000"},
        {"caracter": "otro"},
        {"comercio": " "},
    ],
)
def test_rechaza(cambios: dict[str, object]) -> None:
    with pytest.raises(DeclaracionInvalida):
        validar(replace(BASE, **cambios))  # type: ignore[arg-type]


def test_combustibles_declara_el_margen() -> None:
    d = validar(
        replace(
            BASE,
            actividad="combustibles",
            importe=Decimal("999"),
            ventas=Decimal("50000000.50"),
            compras=Decimal("20000000.25"),
        )
    )
    assert d.importe == Decimal("30000000.25")


def test_se_carga_por_pasos() -> None:
    assert partes_que_faltan(SIN_DATOS) == list(Parte)
    d = SIN_DATOS
    for n, parte in enumerate(Parte, start=1):
        d = validar_parte(
            replace(d, **{c: getattr(BASE, c) for c in CAMPOS[parte]}),
            parte,
        )
        assert partes_que_faltan(d) == list(Parte)[n:]
    assert d == validar(BASE)
    # Entre todos los pasos están todos los datos, una vez cada uno.
    assert sorted(c for campos in CAMPOS.values() for c in campos) == sorted(
        f.name for f in fields(Datos)
    )


def test_en_papel_no_pide_contacto() -> None:
    d = validar(replace(BASE, correo="", telefono=""), exigir_correo=False)
    assert (d.correo, d.telefono) == ("", "")


def test_papeles() -> None:
    assert papeles_que_faltan(set(), iva_obligatoria=False, caracter="titular") == [
        Papel.CONSTANCIA,
        Papel.FIRMADA,
    ]
    dos = {"constancia", "firmada"}
    assert papeles_que_faltan(dos, iva_obligatoria=False, caracter="titular") == []
    assert papeles_que_faltan(dos, iva_obligatoria=True, caracter="apoderado") == [
        Papel.IVA,
        Papel.PODER,
    ]


def test_termino() -> None:
    vence = date(2027, 1, 31)
    assert not fuera_de_termino(vence, vence)
    assert fuera_de_termino(date(2027, 2, 1), vence)


def test_pasos() -> None:
    exigir_paso(Estado.PRESENTADA, Estado.ACEPTADA)
    exigir_paso(Estado.ACEPTADA, Estado.PRESENTADA)
    for desde, hacia in (
        (Estado.BORRADOR, Estado.ACEPTADA),
        (Estado.REEMPLAZADA, Estado.PRESENTADA),
        (Estado.OBSERVADA, Estado.ACEPTADA),
    ):
        with pytest.raises(DeclaracionInvalida):
            exigir_paso(desde, hacia)


def test_el_codigo_de_control_cambia_con_lo_declarado() -> None:
    d = validar(BASE)
    uno = codigo_control(d, 2027)
    assert uno == codigo_control(replace(d, correo="otro@prueba.test", telefono=""), 2027)
    assert uno != codigo_control(replace(d, importe=Decimal("30000000.01")), 2027)
    assert uno != codigo_control(d, 2028)


def test_pdf() -> None:
    d = validar(BASE)
    hoja = pdf.hoja_para_firmar(
        d, organismo="Municipalidad PRUEBA", ejercicio=2027, sin_iva=True, control="ABCD1234"
    )
    assert hoja.startswith(b"%PDF-")
    c = pdf.comprobante(
        d,
        organismo="Municipalidad PRUEBA",
        ejercicio=2027,
        numero="1/2027",
        presentada=date(2027, 1, 5),
        fuera_de_termino=False,
        rectifica="",
        papeles=["Constancia"],
        control="ABCD1234",
    )
    assert c.startswith(b"%PDF-")
