"""Reglas de los clasificadores presupuestarios y del plan de cuentas (sin base de datos)."""

from __future__ import annotations

import pytest

from municipal.modules.contabilidad.domain.clasificadores import (
    Asignacion,
    ClasificadorInvalido,
    DatosPartida,
    TipoPartida,
    formatear_codigo_partida,
    normalizar_codigo_partida,
    normalizar_codigo_sector,
    normalizar_prefijo_objeto,
)
from municipal.modules.contabilidad.domain.plan_cuentas import (
    CuentaInvalida,
    clave_orden,
    leer_csv,
    normalizar_codigo_cuenta,
    planificar_importacion,
)

# --- Partidas -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entrada", ["20101010101", "2-01-01-01-01-01", " 2.01.01.01.01.01 ", "20-10-10-10-10-1"]
)
def test_normaliza_el_codigo_de_partida(entrada: str) -> None:
    assert normalizar_codigo_partida(entrada) == "20101010101"


@pytest.mark.parametrize("entrada", ["2010101010", "201010101011", "2O101010101", ""])
def test_rechaza_codigos_de_partida_invalidos(entrada: str) -> None:
    with pytest.raises(ClasificadorInvalido):
        normalizar_codigo_partida(entrada)


def test_formatea_el_codigo_de_partida() -> None:
    assert formatear_codigo_partida("20101010101") == "2-01-01-01-01-01"


def test_partida_de_gasto_toma_objeto_del_codigo() -> None:
    d = DatosPartida.validar("2-01-02-01-01-02", "  Útiles   de oficina ", "compartida", None)
    assert d.tipo is TipoPartida.GASTO
    assert d.objeto_prefijo == "20102"
    assert d.asignacion is Asignacion.COMPARTIDA
    assert d.descripcion == "Útiles de oficina"
    assert not d.sector_pendiente


def test_partida_directa_sin_sector_queda_pendiente() -> None:
    d = DatosPartida.validar("20104150000", "Mantenimiento edificios", "directa", None)
    assert d.sector_pendiente


def test_partida_directa_con_sector() -> None:
    d = DatosPartida.validar("20104150000", "Mantenimiento edificios", "directa", "obr")
    assert d.sector_codigo == "OBR"


def test_partida_de_gasto_exige_asignacion() -> None:
    with pytest.raises(ClasificadorInvalido, match="directa"):
        DatosPartida.validar("20104150000", "Mantenimiento", None, None)


def test_partida_compartida_no_lleva_sector() -> None:
    with pytest.raises(ClasificadorInvalido, match="compartida"):
        DatosPartida.validar("20102010102", "Útiles", "compartida", "HAC")


def test_partida_de_recurso_sin_objeto_ni_sector() -> None:
    d = DatosPartida.validar("10101010100", "Tasas municipales", None, None)
    assert d.tipo is TipoPartida.RECURSO
    assert d.objeto_prefijo is None and d.asignacion is None
    with pytest.raises(ClasificadorInvalido, match="recursos"):
        DatosPartida.validar("10101010100", "Tasas", "directa", "HAC")


def test_partida_debe_empezar_con_1_o_2() -> None:
    with pytest.raises(ClasificadorInvalido, match="empezar con 1"):
        DatosPartida.validar("30101010100", "Otra cosa", None, None)


def test_objeto_del_gasto_y_sector() -> None:
    assert normalizar_prefijo_objeto("2-01-05") == "20105"
    with pytest.raises(ClasificadorInvalido):
        normalizar_prefijo_objeto("10101")
    with pytest.raises(ClasificadorInvalido):
        normalizar_prefijo_objeto("2010")
    assert normalizar_codigo_sector(" hac ") == "HAC"
    with pytest.raises(ClasificadorInvalido):
        normalizar_codigo_sector("Hacienda municipal")


# --- Plan de cuentas ----------------------------------------------------------------------


def test_codigo_de_cuenta() -> None:
    assert normalizar_codigo_cuenta(" 1.1.01 ") == "1.1.01"
    assert normalizar_codigo_cuenta("1-1-01") == "1-1-01"
    for malo in ["", "1..1", "1.a", "1.1.", "x" * 40]:
        with pytest.raises(CuentaInvalida):
            normalizar_codigo_cuenta(malo)


def test_orden_natural_de_codigos() -> None:
    codigos = ["1.10", "1.2", "1", "2", "1.2.1"]
    assert sorted(codigos, key=clave_orden) == ["1", "1.2", "1.2.1", "1.10", "2"]


CSV_OK = """Código;Nombre;Código padre;Imputable
1;Activo;;no
1.1;Activo corriente;1;no
1.1.01;Caja;1.1;sí
1.1.02;"Bancos; cuentas corrientes";1.1;SI
"""


def test_lee_csv_con_punto_y_coma_y_acentos() -> None:
    r = leer_csv("﻿" + CSV_OK)
    assert r.errores == []
    assert [(f.codigo, f.codigo_padre, f.imputable) for f in r.filas] == [
        ("1", None, False),
        ("1.1", "1", False),
        ("1.1.01", "1.1", True),
        ("1.1.02", "1.1", True),
    ]
    assert r.filas[3].nombre == "Bancos; cuentas corrientes"


def test_lee_csv_con_coma() -> None:
    r = leer_csv("codigo,nombre,imputable\n2,Pasivo,no\n")
    assert r.errores == [] and r.filas[0].codigo == "2"


def test_csv_sin_columnas_obligatorias() -> None:
    r = leer_csv("codigo;descripcion\n1;Activo\n")
    assert r.filas == [] and "Faltan: nombre, imputable" in r.errores[0]


def test_csv_informa_la_fila_con_error() -> None:
    r = leer_csv("codigo;nombre;imputable\n1;Activo;no\n1.x;Mal;no\n1.2;Otra;quizás\n")
    assert len(r.filas) == 1
    assert r.errores[0].startswith("Fila 3:")
    assert r.errores[1].startswith("Fila 4:") and "sí o no" in r.errores[1]


def test_planifica_padres_antes_que_hijas_aunque_vengan_desordenadas() -> None:
    leidas = leer_csv(
        "codigo;nombre;codigo padre;imputable\n"
        "1.1.01;Caja;1.1;si\n1.1;Corriente;1;no\n1;Activo;;no\n"
    )
    plan = planificar_importacion(leidas, {})
    assert plan.errores == []
    assert [f.codigo for f in plan.filas] == ["1", "1.1", "1.1.01"]


def test_planificacion_rechaza_todo_si_hay_un_error() -> None:
    leidas = leer_csv(
        "codigo;nombre;codigo padre;imputable\n"
        "1;Activo;;no\n"
        "1.1;Caja;1;si\n"
        "1.1.1;Debajo de imputable;1.1;si\n"
        "1.2;Sin padre;9;no\n"
        "1;Repetida;;no\n"
        "3;Ya existe;;no\n"
    )
    plan = planificar_importacion(leidas, {"3": False})
    assert plan.filas == []
    texto = " | ".join(plan.errores)
    assert "1.1 es imputable" in texto
    assert "9 no existe" in texto
    assert "repetida" in texto
    assert "3 ya existe" in texto


def test_planificacion_usa_cuentas_existentes_como_superiores() -> None:
    leidas = leer_csv("codigo;nombre;codigo padre;imputable\n1.5;Nueva;1;si\n1.6;Mal;1.1.01;si\n")
    plan = planificar_importacion(leidas, {"1": False, "1.1.01": True})
    assert plan.filas == []
    assert len(plan.errores) == 1 and "1.1.01 es imputable" in plan.errores[0]


def test_planificacion_detecta_circulos() -> None:
    leidas = leer_csv("codigo;nombre;codigo padre;imputable\n1;Uno;2;no\n2;Dos;1;no\n")
    plan = planificar_importacion(leidas, {})
    assert plan.filas == [] and "círculo" in plan.errores[0]
