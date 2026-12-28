"""Reglas de Rentas: valores vigentes por fecha y calculadora, con los valores de la OTA 2027."""

from __future__ import annotations

import csv
import uuid
from datetime import date
from decimal import Decimal
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

import municipal
from municipal.modules.rentas.domain.calculo import (
    MESES,
    Bonificaciones,
    Criterios,
    FormaPago,
    OrdenBaldio,
    Redondeo,
    Regimen,
    Resultado,
    Tarifa,
    Vivienda,
    arancel,
    comercio,
    inmueble,
)
from municipal.modules.rentas.domain.catalogo import (
    GRUPOS,
    METROS_EXENTOS,
    RentasInvalida,
    TipoValor,
    ValorCargado,
    es_arancel,
    leer_multiplicadores,
    leer_numero,
    validar_valor,
    vigentes,
)

CSV = Path(municipal.__file__).parent / "migrations" / "data" / "rentas_ota_2027.csv"
FILAS = {f["codigo"]: f for f in csv.DictReader(CSV.open(encoding="utf-8"), delimiter=";")}
OTA = uuid.uuid4()
CRITERIOS = Criterios()


def _ota(desde: date = date(2027, 1, 1)) -> list[ValorCargado]:
    return [
        ValorCargado(c, Decimal(f["valor"]), f["articulo"], OTA, "OTA 2027", desde)
        for c, f in FILAS.items()
    ]


@pytest.fixture
def t() -> Tarifa:
    return Tarifa({v.codigo: v for v in _ota()})


def _arancel(
    t: Tarifa, codigo: str, *cantidades: str, vivienda: Vivienda | None = None
) -> Resultado:
    f = FILAS[codigo]
    return arancel(
        t,
        codigo,
        f["nombre"],
        TipoValor(f["tipo"]),
        leer_multiplicadores(f["multiplicadores"]),
        cantidades,
        vivienda,
    )


def test_datos_de_la_ota_coherentes() -> None:
    for codigo, f in FILAS.items():
        assert f["grupo"] in GRUPOS, codigo
        assert f["articulo"], codigo
        validar_valor(codigo, TipoValor(f["tipo"]), f["valor"])
        if es_arancel(f["grupo"], f["tipo"]):
            assert f["tipo"] in ("utm", "porcentaje"), codigo
        for m in leer_multiplicadores(f["multiplicadores"]):
            assert m.nombre, codigo


def test_todos_los_aranceles_se_pueden_calcular(t: Tarifa) -> None:
    for codigo, f in FILAS.items():
        if es_arancel(f["grupo"], f["tipo"]):
            unos = ["1"] * len(leer_multiplicadores(f["multiplicadores"]))
            vivienda = Vivienda(unica=False) if codigo in METROS_EXENTOS else None
            assert _arancel(t, codigo, *unos, vivienda=vivienda).total >= 0, codigo


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("1.500", "1500"), ("1.234,56", "1234.56"), ("0.25", "0.25"), ("$ 95", "95"), ("0,5", "0.5")],
)
def test_leer_numero(texto: str, esperado: str) -> None:
    assert leer_numero(texto, "Valor") == Decimal(esperado)


@pytest.mark.parametrize("texto", ["", "abc", "-1", "1,234", "NaN", "Infinity", "1e30"])
def test_leer_numero_rechaza(texto: str) -> None:
    with pytest.raises(RentasInvalida):
        leer_numero(texto, "Valor")


def test_validar_valor() -> None:
    with pytest.raises(RentasInvalida):
        validar_valor("bonif:riva", TipoValor.PORCENTAJE, "101")
    with pytest.raises(RentasInvalida):
        validar_valor("utm", TipoValor.PESOS, "0")
    with pytest.raises(RentasInvalida):
        validar_valor("comercio:educativo:limite", TipoValor.CANTIDAD, "1,5")


def test_vigentes_un_decreto_cambia_solo_la_utm_desde_su_fecha() -> None:
    decreto = ValorCargado(
        "utm", Decimal(110), "1", uuid.uuid4(), "Decreto de prueba", date(2027, 7, 1)
    )
    cargados = [decreto, *_ota()]
    antes, despues = vigentes(cargados, date(2027, 6, 30)), vigentes(cargados, date(2027, 7, 1))
    assert antes["utm"].valor == 95
    assert despues["utm"].valor == 110
    assert despues["inmueble:B"].norma == "OTA 2027"
    assert inmueble(Tarifa(antes), CRITERIOS, categoria="B").total == 10400
    assert inmueble(Tarifa(despues), CRITERIOS, categoria="B").total == 12100
    assert vigentes(cargados, date(2026, 12, 31)) == {}


@pytest.mark.parametrize(
    ("categoria", "ph", "total"),
    [
        ("A", False, 0),
        ("B", False, 10400),
        ("B", True, 7800),
        ("C", False, 15200),
        ("C", True, 11400),
        ("D", False, 22800),
        ("D", True, 17100),
        ("E", False, 30400),
        ("F", False, 30400),
    ],
)
def test_inmueble_por_categoria(t: Tarifa, categoria: str, ph: bool, total: int) -> None:
    r = inmueble(t, CRITERIOS, categoria=categoria, propiedad_horizontal=ph)
    assert r.total == total


def test_inmueble_bonificado_segun_cuando_se_redondea(t: Tarifa) -> None:
    b = Bonificaciones(responsable=True, riva=True)
    # 160 UTM = $ 15.200; 20 % menos = $ 12.160; 10 % menos = $ 10.944.
    assert inmueble(t, CRITERIOS, categoria="C", bonificaciones=b).total == 10900
    antes = Criterios(redondeo=Redondeo.ANTES)
    assert inmueble(t, antes, categoria="C", bonificaciones=b).total == 10944


def test_bonificaciones_una_sobre_el_resultado_de_la_otra(t: Tarifa) -> None:
    # El ejemplo del municipio: 10.450 × 0,8 × 0,9 × 0,9 = 6.771,60, que redondeado da 6.700.
    b = Bonificaciones(responsable=True, riva=True, electronico=True)
    r = inmueble(t, CRITERIOS, categoria="B", bonificaciones=b)
    assert r.total == 6700
    assert [p.importe for p in r.pasos if p.detalle.startswith("Bonificación")] == [
        Decimal("-2090"),
        Decimal("-836"),
        Decimal("-752.40"),
    ]
    assert any("quedan $ 6.771,60" in p.detalle.replace("\xa0", " ") for p in r.pasos)
    assert not any("no puede pasar" in p.detalle for p in r.pasos)  # 35,2 %: no llega al tope


def test_comercio_bonificado_en_cascada(t: Tarifa) -> None:
    b = Bonificaciones(responsable=True, riva=True, electronico=True)
    # Categoría A: 100 UTM = $ 9.500, × 0,8 × 0,9 × 0,9 = $ 6.156.
    r = comercio(t, CRITERIOS, regimen=Regimen.MONOTRIBUTO, categoria="A", bonificaciones=b)
    assert r.total == 6100


TASAS = {"B": 110, "C": 160, "D": 240, "E": 320, "F": 320}


@pytest.mark.parametrize("pago", list(FormaPago))
@pytest.mark.parametrize("tipo", ["comun", "ph", "baldio"])
@pytest.mark.parametrize("categoria", list(TASAS))
def test_inmueble_en_cascada_en_todos_los_casos(
    t: Tarifa, categoria: str, tipo: str, pago: FormaPago
) -> None:
    """Cada importe contra la cuenta del municipio, hecha aparte: total × 0,8 × 0,9 × 0,9…"""
    for marcadas in product((False, True), repeat=3):
        total = Fraction(TASAS[categoria] * 95 * MESES[pago])
        if tipo == "ph":
            total *= Fraction(3, 4)
        bajas = [p for va, p in zip(marcadas, (20, 10, 10), strict=True) if va]
        if pago is not FormaPago.MENSUAL:
            bajas.append(10)
        for p in bajas:
            total *= 1 - Fraction(p, 200 if tipo == "baldio" else 100)
        r = inmueble(
            t,
            CRITERIOS,
            categoria=categoria,
            propiedad_horizontal=tipo == "ph",
            baldio=tipo == "baldio",
            pago=pago,
            bonificaciones=Bonificaciones(*marcadas),
        )
        assert r.total == total // 100 * 100, marcadas


@pytest.mark.parametrize("pago", list(FormaPago))
def test_comercio_en_cascada_en_todos_los_casos(t: Tarifa, pago: FormaPago) -> None:
    casos = [(Regimen.MONOTRIBUTO, c, "", None, f"comercio:mono:{c}") for c in "ABCDEFGHIJK"]
    for zona in "AB":
        casos += [
            (Regimen.GENERAL, "", zona, t[f"comercio:tramo:{c}"], f"comercio:general:{c}:{zona}")
            for c in ("I", "II", "III")
        ]
        casos.append((Regimen.SEGUROS, "", zona, None, f"comercio:general:IV:{zona}"))
        casos.append((Regimen.BANCOS, "", zona, None, f"comercio:general:V:{zona}"))
    for regimen, categoria, zona, facturacion, codigo in casos:
        for marcadas in product((False, True), repeat=3):
            total = Fraction(FILAS[codigo]["valor"]) * 95 * MESES[pago]
            bajas = [p for va, p in zip(marcadas, (20, 10, 10), strict=True) if va]
            if pago is not FormaPago.MENSUAL:
                bajas.append(10)
            for p in bajas:
                total *= 1 - Fraction(p, 100)
            r = comercio(
                t,
                CRITERIOS,
                regimen=regimen,
                categoria=categoria,
                zona=zona,
                facturacion=facturacion,
                pago=pago,
                bonificaciones=Bonificaciones(*marcadas),
            )
            assert r.total == total // 100 * 100, (codigo, marcadas)


def test_tope_solo_si_esta_activado(t: Tarifa) -> None:
    todas = Bonificaciones(responsable=True, riva=True, electronico=True)

    def anual(criterios: Criterios) -> Resultado:
        return inmueble(t, criterios, categoria="B", pago=FormaPago.ANUAL, bonificaciones=todas)

    # 110 × 12 × 95 = 125.400; × 0,8 × 0,9 × 0,9 × 0,9 = 73.133,28 (descuenta 41,68 %).
    r = anual(CRITERIOS)
    assert r.total == 73100
    assert not any("no puede pasar" in p.detalle for p in r.pasos)
    assert any("fecha límite" in a for a in r.avisos)
    con = anual(Criterios(aplica_tope=True))
    assert con.total == 75200
    assert any("no puede pasar del 40 %" in p.detalle for p in con.pasos)


def test_obra_privada_descuenta_los_metros_de_la_vivienda(t: Tarifa) -> None:
    def obra(metros: str, vivienda: Vivienda | None) -> Resultado:
        return _arancel(t, "obra:privada", "1.000.000", metros, vivienda=vivienda)

    r = obra("220", Vivienda(True))
    assert r.total == 1400000  # 1 % de $ 1.000.000 × 140 m²
    assert any("220 m² menos 80 m² exentos, pagan 140 m²" in p.detalle for p in r.pasos)
    assert r.pasos[0].articulo == "42"
    assert obra("220", Vivienda(False)).total == 2200000
    assert obra("80", Vivienda(True)).total == 0
    assert obra("80,5", Vivienda(True)).total == 5000
    # Ampliación: lo construido consume los exentos.
    assert obra("100", Vivienda(True, "50")).total == 700000
    assert obra("100", Vivienda(True, "120")).total == 1000000
    with pytest.raises(RentasInvalida, match="primera y única"):
        obra("220", None)
    with pytest.raises(RentasInvalida, match="Metros ya construidos"):
        obra("220", Vivienda(True, "muchos"))


def test_los_metros_exentos_no_son_un_arancel() -> None:
    assert not es_arancel("construccion", FILAS["obra:vivienda_exenta"]["tipo"])
    assert es_arancel("construccion", FILAS["obra:privada"]["tipo"])


def test_baldio_admite_las_dos_lecturas(t: Tarifa) -> None:
    todas = Bonificaciones(responsable=True, riva=True, electronico=True)

    def total(orden: OrdenBaldio) -> Decimal:
        return inmueble(
            t,
            Criterios(baldio=orden),
            categoria="C",
            baldio=True,
            pago=FormaPago.ANUAL,
            bonificaciones=todas,
        ).total

    assert total(OrdenBaldio.TOPE_PRIMERO) == 144300  # la mitad de 41,68 %: 144.388
    assert total(OrdenBaldio.MITAD_PRIMERO) == 140700  # × 0,9 × 0,95 × 0,95 × 0,95: 140.746,68


def test_baldio_cada_bonificacion_a_la_mitad(t: Tarifa) -> None:
    # Definido por el municipio: 10.450 menos 10 %, 5 % y 5 % = 8.488,01, que redondeado da 8.400.
    b = Bonificaciones(responsable=True, riva=True, electronico=True)
    r = inmueble(t, CRITERIOS, categoria="B", baldio=True, bonificaciones=b)
    assert r.total == 8400
    assert any("10 % (la mitad de 20 %, por ser baldío)" in p.detalle for p in r.pasos)


def test_unidades_excedentes(t: Tarifa) -> None:
    # 110 UTM + 2 × 50 % = 220 UTM.
    assert inmueble(t, CRITERIOS, categoria="B", unidades_excedentes=2).total == 20900
    with pytest.raises(RentasInvalida):
        inmueble(t, CRITERIOS, categoria="B", unidades_excedentes=1, propiedad_horizontal=True)
    with pytest.raises(RentasInvalida):
        inmueble(t, CRITERIOS, categoria="B", unidades_excedentes=1, baldio=True)
    with pytest.raises(RentasInvalida):
        inmueble(t, CRITERIOS, categoria="Z")


def test_monotributo(t: Tarifa) -> None:
    assert comercio(t, CRITERIOS, regimen=Regimen.MONOTRIBUTO, categoria="A").total == 9500
    assert comercio(t, CRITERIOS, regimen=Regimen.MONOTRIBUTO, categoria="K").total == 64600
    alta = comercio(t, CRITERIOS, regimen=Regimen.MONOTRIBUTO, categoria="A", alta_nueva=True)
    assert alta.total == 0
    with pytest.raises(RentasInvalida):
        comercio(t, CRITERIOS, regimen=Regimen.MONOTRIBUTO, categoria="L")


@pytest.mark.parametrize(
    ("facturacion", "zona", "total"),
    [
        ("30000000", "A", 66500),  # I: 700 UTM
        ("30000000.01", "A", 85500),  # II: 900 UTM
        ("100000000", "B", 80700),  # II: 850 UTM = 80.750
        ("360000000", "B", 104500),  # III: 1.100 UTM
        ("400000000", "A", 4000000),  # Gran Contribuyente: 1 %
    ],
)
def test_regimen_general(t: Tarifa, facturacion: str, zona: str, total: int) -> None:
    r = comercio(t, CRITERIOS, regimen=Regimen.GENERAL, zona=zona, facturacion=Decimal(facturacion))
    assert r.total == total


def test_gran_contribuyente_minimo() -> None:
    # Con la UTM a $ 1.000, 6.000 UTM superan el 1 %.
    valores = {v.codigo: v for v in _ota()}
    cara = ValorCargado("utm", Decimal(1000), "3", OTA, "OTA", date(2027, 1, 1))
    r = comercio(
        Tarifa(valores | {"utm": cara}),
        CRITERIOS,
        regimen=Regimen.GENERAL,
        zona="A",
        facturacion=Decimal(400000000),
    )
    assert r.total == 6000000


def test_regimenes_especiales(t: Tarifa) -> None:
    grande = Decimal(400000000)

    def total(regimen: Regimen, **datos: object) -> Decimal:
        return comercio(t, CRITERIOS, regimen=regimen, **datos).total  # type: ignore[arg-type]

    assert total(Regimen.BEBIDAS, zona="A", facturacion=grande) == 142500
    assert total(Regimen.COMBUSTIBLES, zona="A", facturacion=Decimal(20000000)) == 66500
    assert total(Regimen.EDUCATIVO, alumnos=200) == 142500
    assert total(Regimen.EDUCATIVO, alumnos=201) == 237500
    assert total(Regimen.AGROPECUARIA, facturacion=Decimal(1000001)) == Decimal("2500.00")
    assert total(Regimen.SEGUROS, zona="B") == 104500
    assert total(Regimen.BANCOS, zona="B") == 190000
    for datos in (
        {"regimen": Regimen.COMBUSTIBLES, "zona": "A", "facturacion": grande},
        {"regimen": Regimen.GENERAL, "zona": "A"},
        {"regimen": Regimen.GENERAL, "facturacion": grande},
        {"regimen": Regimen.EDUCATIVO},
        {"regimen": Regimen.MINAS, "facturacion": grande, "pago": FormaPago.ANUAL},
        {
            "regimen": Regimen.GENERAL,
            "zona": "A",
            "facturacion": grande,
            "pago": FormaPago.SEMESTRAL,
        },
    ):
        with pytest.raises(RentasInvalida):
            comercio(t, CRITERIOS, **datos)  # type: ignore[arg-type]


def test_aranceles(t: Tarifa) -> None:
    # 2,3 m² se cuentan como 3; × 2 faces × 1 mes × 100 UTM.
    r = _arancel(t, "publicidad:avisos", "2,3", "2", "1")
    assert r.total == 57000
    assert any("se cuenta como 3" in a for a in r.avisos)
    for malas in (("2", "1,5", "1"), ("0", "1", "1"), ("", "1", "1"), ("1", "1")):
        with pytest.raises(RentasInvalida):
            _arancel(t, "publicidad:avisos", *malas)


def test_valor_faltante_se_explica(t: Tarifa) -> None:
    solo_utm = Tarifa({"utm": t.cargado("utm")})
    with pytest.raises(RentasInvalida, match="Falta cargar"):
        inmueble(solo_utm, CRITERIOS, categoria="B")
