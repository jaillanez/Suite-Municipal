"""Reglas de rutas, callejero, padrón y visitas. Sin base."""

from __future__ import annotations

import uuid

import pytest

from municipal.modules.habilitaciones.domain import padron
from municipal.modules.habilitaciones.domain.callejero import (
    etiqueta,
    id_de_calle,
    id_de_variante,
    nombre_normalizado,
    tipo_via,
)
from municipal.modules.habilitaciones.domain.direcciones import AVENIDA, ESTE, OESTE, SIN
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida
from municipal.modules.habilitaciones.domain.relevamiento import (
    NOTA_MAX,
    FirmaEstado,
    limpiar_nota,
    validar_clave,
    validar_firma,
)
from municipal.modules.habilitaciones.domain.ruta import (
    ParadaOrden,
    ResultadoParada,
    distancia_a_tramo_m,
    ordenar_paradas,
    precision,
)


def _p(
    id_: str,
    calle: str,
    numero: int | None,
    cardinal: str = SIN,
    lat: float | None = None,
    lon: float | None = None,
) -> ParadaOrden:
    return ParadaOrden(id_, calle, numero, cardinal, lat, lon)


def test_precision_segun_lo_que_se_sabe() -> None:
    assert precision(_p("a", "san martin", 100, lat=-31.5, lon=-68.6)) == "coordenada"
    assert precision(_p("b", "san martin", 100)) == "calle"
    assert precision(_p("c", "", None)) == "sin_resolver"


def test_ordena_por_numero_y_encadena_las_calles_por_cercania() -> None:
    punto = {
        ("san martin", SIN): (-31.53, -68.60),
        ("libertad", SIN): (-31.53, -68.59),
        ("mitre", SIN): (-31.53, -68.58),
    }
    paradas = [
        _p("mitre100", "mitre", 100),
        _p("sm300", "san martin", 300),
        _p("sm-sin", "san martin", None),
        _p("sm100", "san martin", 100),
        _p("lib50", "libertad", 50),
        _p("perdida", "", None),
    ]
    orden = [p.id for p in ordenar_paradas(paradas, punto)]
    assert orden == ["sm100", "sm300", "sm-sin", "lib50", "mitre100", "perdida"]


def test_este_y_oeste_son_recorridos_distintos() -> None:
    punto = {("cabot", ESTE): (-31.53, -68.58), ("cabot", OESTE): (-31.53, -68.62)}
    paradas = [
        _p("e2", "cabot", 200, ESTE),
        _p("o1", "cabot", 100, OESTE),
        _p("e1", "cabot", 100, ESTE),
    ]
    assert [p.id for p in ordenar_paradas(paradas, punto)] == ["o1", "e1", "e2"]


def test_no_hay_resultados_de_adhesion_a_la_tarjeta() -> None:
    assert {r.value for r in ResultadoParada} == {
        "visitada",
        "no_estaba",
        "cerrado",
        "no_corresponde",
        "no_ubicada",
    }


def test_distancia_a_un_tramo() -> None:
    a, b = (-31.53, -68.60), (-31.53, -68.58)
    assert distancia_a_tramo_m((-31.53, -68.59), a, b) < 1
    assert 100 < distancia_a_tramo_m((-31.531, -68.59), a, b) < 125  # al costado
    assert distancia_a_tramo_m((-31.53, -68.61), a, b) > 900  # antes de la punta
    assert distancia_a_tramo_m((-31.531, -68.60), a, a) > 100  # tramo de un solo punto


def test_calles() -> None:
    assert nombre_normalizado("Avda. Cmte. Cabot") == "comandante cabot"
    assert tipo_via("Avenida Comandante Cabot") == AVENIDA
    assert id_de_calle("cabot", OESTE) == id_de_calle("cabot", OESTE)
    assert id_de_calle("cabot", OESTE) != id_de_calle("cabot", ESTE)
    assert id_de_variante("cabot") != id_de_calle("cabot", SIN)
    assert etiqueta("Cabot", OESTE) == "Cabot (Oeste)"
    assert etiqueta("Cabot", SIN) == "Cabot"


def test_domicilios_que_no_coinciden() -> None:
    assert not padron.domicilios_difieren("Av. San Martín 100", "San Martin 100")
    assert padron.domicilios_difieren("Mitre 100", "Libertad 850")
    assert not padron.domicilios_difieren("Mitre 100", "")


def test_campos_del_padron() -> None:
    limpios = padron.limpiar_campos({"cuit": "30-12345678-1", "razon_social": "  Uno   SA "})
    assert limpios == {"cuit": "30123456781", "razon_social": "Uno SA"}
    with pytest.raises(HabilitacionInvalida):
        padron.limpiar_campos({"inscripcion": "1"})  # la clave no se edita
    with pytest.raises(HabilitacionInvalida):
        padron.validar_punto(-31.5, None)


def test_la_busqueda_no_lleva_abreviaturas() -> None:
    texto = padron.texto_busqueda(["Kiosco Ñandú"], "Avda. Cmte. Cabot 2556 (Oeste)")
    assert "kiosco nandu" in texto and "comandante" in texto and "cabot" in texto


def test_firma() -> None:
    validar_firma(FirmaEstado.SE_NEGO, "", False)
    validar_firma(FirmaEstado.FIRMADA, "Texto", True)
    with pytest.raises(HabilitacionInvalida):
        validar_firma(FirmaEstado.FIRMADA, " ", True)
    with pytest.raises(HabilitacionInvalida):
        validar_firma(FirmaEstado.FIRMADA, "Texto", False)


def test_clave_y_nota_de_la_visita() -> None:
    assert validar_clave(str(uuid.uuid4()))
    for mala in ("", "corta", "con/barra-larga", "../../etc/passwd"):
        with pytest.raises(HabilitacionInvalida):
            validar_clave(mala)
    assert limpiar_nota(None) == ""
    assert len(limpiar_nota("x" * 500)) == NOTA_MAX
