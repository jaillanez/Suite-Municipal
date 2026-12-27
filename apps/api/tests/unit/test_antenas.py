from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.antenas.domain.planilla import leer_torres
from municipal.modules.antenas.domain.reglas import (
    AntenaInvalida,
    Criterios,
    Lugar,
    SistemaInteres,
    Tipo,
    armar_cuotas,
    concepto_anual,
    faltan_para_habilitar,
    interes,
    sumar_meses,
    validar_cuit,
    validar_estructura,
)

D = Decimal
C = Criterios(D(5), "antena:anual_azotea_mas", "")


@pytest.mark.parametrize(
    ("tipo", "lugar", "altura", "concepto"),
    [
        (Tipo.TORRE, Lugar.TERRENO, None, "torre"),
        (Tipo.MONOPOSTE, Lugar.TERRENO, D(32), "torre"),
        (Tipo.MASTIL, Lugar.AZOTEA, D("5.01"), "azotea_mas"),
        (Tipo.MASTIL, Lugar.AZOTEA, D(5), "azotea"),
        (Tipo.TORRE, Lugar.AZOTEA, None, "azotea_mas"),
        (Tipo.VINCULO, None, None, "vinculo"),
        (Tipo.MICRO, Lugar.POSTE, None, "micro"),
    ],
)
def test_importe_anual(
    tipo: Tipo, lugar: Lugar | None, altura: Decimal | None, concepto: str
) -> None:
    assert concepto_anual(tipo, lugar, altura, C) == f"antena:anual_{concepto}"


@pytest.mark.parametrize(
    ("tipo", "lugar", "altura", "mensaje"),
    [
        (None, Lugar.TERRENO, D(30), "Falta el tipo"),
        (Tipo.TORRE, None, D(30), "terreno o en una azotea"),
        (Tipo.MASTIL, Lugar.AZOTEA, None, "Falta la altura"),
        (Tipo.MASTIL, Lugar.AZOTEA_VIVIENDA, D(3), "no fija"),
    ],
)
def test_sin_datos_no_se_supone_un_importe(
    tipo: Tipo | None, lugar: Lugar | None, altura: Decimal | None, mensaje: str
) -> None:
    with pytest.raises(AntenaInvalida, match=mensaje):
        concepto_anual(tipo, lugar, altura, C)


def test_estructura() -> None:
    validar_estructura(None, None, None, None)
    validar_estructura(Tipo.MICRO, Lugar.POSTE, None, 12)
    for mal in (
        (Tipo.MICRO, Lugar.TERRENO, None, 1),
        (Tipo.MICRO, Lugar.POSTE, None, None),
        (Tipo.TORRE, Lugar.POSTE, D(9), None),
        (Tipo.TORRE, Lugar.TERRENO, D(0), None),
        (Tipo.TORRE, Lugar.TERRENO, D(9), 2),
    ):
        with pytest.raises(AntenaInvalida):
            validar_estructura(*mal)


def test_cuit() -> None:
    assert validar_cuit("30-50001091-2") == "30500010912"
    with pytest.raises(AntenaInvalida):
        validar_cuit("30-00000000-0")
    with pytest.raises(AntenaInvalida):
        validar_cuit("123")


def test_interes_diario() -> None:
    # Un año justo al 25 %.
    assert interes(D(2850000), D(25), date(2027, 3, 31), date(2028, 3, 30)) == D("712500.00")
    assert interes(D(100), D(25), date(2027, 3, 31), date(2027, 3, 31)) == 0
    assert interes(D(100), D(25), date(2027, 3, 31), date(2027, 3, 1)) == 0


def test_cuotas() -> None:
    assert sumar_meses(date(2027, 1, 31), 1) == date(2027, 2, 28)
    for sistema in SistemaInteres:
        cuotas = armar_cuotas(D("1000000.01"), 7, D(25), date(2027, 1, 31), sistema)
        assert sum(c.capital for c in cuotas) == D("1000000.01")
        assert [c.vence_el.day for c in cuotas] == [31, 28, 31, 30, 31, 30, 31]
        assert max(c.importe for c in cuotas) - min(c.importe for c in cuotas) < D("0.10")
    # Sistema francés, 12 cuotas al 25 % anual: la cuota fija conocida.
    francesa = armar_cuotas(D(1200000), 12, D(25), date(2027, 1, 1), SistemaInteres.SOBRE_SALDO)
    assert francesa[0].interes == D("25000.00")
    assert francesa[0].importe == D("114053.04")
    directa = armar_cuotas(D(1200000), 12, D(25), date(2027, 1, 1), SistemaInteres.DIRECTO)
    assert sum(c.interes for c in directa) == D("300000.00")
    # Contado: una sola, sin interés.
    (una,) = armar_cuotas(D(500), 1, D(0), date(2027, 1, 1), SistemaInteres.SOBRE_SALDO)
    assert una.importe == 500


def test_que_falta_para_habilitar() -> None:
    faltan = faltan_para_habilitar(
        papeles=["Seguro"],
        impagos=["Derecho de construcción"],
        sin_liquidar=False,
        falta_inspeccion=True,
    )
    assert faltan == [
        "Adjuntar: Seguro.",
        "Cobrar: derecho de construcción.",
        "Una inspección conforme.",
    ]


TITULOS = [
    "CUIT", "Titular", "Fecha de alta", "Tasa Servicio", "Descripción Servicio", "Barrio",
    "Calle", "N°", "Resto", "Latitud", "Longitud", "eNB", "Altura",
]  # fmt: skip


def test_planilla() -> None:
    fila = [
        "30-50001091-2", "PRUEBA Telefonía SA", "1/9/2019", "105.00", "Torre Autosoportada",
        "Villa Prueba", "Calle Falsa", "123.00", "y Otra ", "-31.5414297", "-68.6228884",
        "6092.00", "45.00",
    ]  # fmt: skip
    vacia = [*fila[:4], "", "", "Sin Nombre", "", "", "", "", "7000.00"]
    mala = ["30-1", "", "", "", "", "", "", "", "", "", "", ""]
    a, b, c = leer_torres([TITULOS, fila, [], vacia, mala])
    assert (a.cuit, a.codigo, a.domicilio) == (
        "30500010912",
        "6092",
        "Calle Falsa 123 y Otra, Villa Prueba",
    )
    assert (a.tipo, a.altura, a.alta) == (Tipo.TORRE, D(45), date(2019, 9, 1))
    assert (a.latitud, a.longitud) == (D("-31.541430"), D("-68.622888"))
    # Lo que no viene no se inventa.
    assert (b.tipo, b.altura, b.latitud, b.problemas) == (None, None, None, [])
    assert len(c.problemas) == 4
    with pytest.raises(AntenaInvalida, match="No es la planilla"):
        leer_torres([["Otra", "Cosa"]])
