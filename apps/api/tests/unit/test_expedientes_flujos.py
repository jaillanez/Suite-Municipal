"""Reglas de los flujos por tipo de trámite: adónde sigue el pase, qué falta y a quién devolver."""

from __future__ import annotations

import pytest

from municipal.modules.asistente.domain.circuito import EstadoCompra, hitos_cumplidos
from municipal.modules.expedientes.domain.flujos import (
    HITOS,
    Condicion,
    Hechos,
    PasoFlujo,
    Requisito,
    avance,
    devoluciones,
    exigir_pase_del_flujo,
    faltantes,
    leer_condiciones,
    paso_inicial,
    validar_flujo,
)
from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

ACT = Condicion(Requisito.ACTUACION)
OK_INT = Condicion(Requisito.APROBACION, "INT")
NOMBRES = {"EDU": "Educación", "INT": "Intendencia", "SHAC": "Hacienda", "COMP": "Compras"}

COMPRA = (
    PasoFlujo(1, None, "Nota de pedido", (ACT,)),
    PasoFlujo(2, "INT", "Da el OK", (OK_INT,)),
    PasoFlujo(3, "SHAC", "Pasa a Compras", (ACT,)),
    PasoFlujo(4, "COMP", "Cuadro comparativo", (Condicion(Requisito.COMPRA_ADJUDICADA),)),
)


def test_el_pase_sigue_a_la_oficina_del_paso_siguiente() -> None:
    a = avance(COMPRA, 1, "EDU")
    assert a.destino is not None and a.destino.oficina == "INT"
    assert [p.orden for p in a.a_cumplir] == [1]


def test_si_la_que_inicia_es_la_siguiente_se_juntan_los_pasos() -> None:
    # Intendencia inicia: su nota y su aprobación van juntas y el pase es a Hacienda.
    a = avance(COMPRA, 1, "INT")
    assert a.destino is not None and a.destino.oficina == "SHAC"
    assert faltantes(a, Hechos()) == [ACT, OK_INT]
    assert faltantes(a, Hechos(aprobaciones=frozenset({"INT"}), actuaciones_aqui=1)) == []


def test_no_deja_pasar_si_falta_un_requisito_y_dice_que() -> None:
    a = avance(COMPRA, 2, "EDU")
    with pytest.raises(ExpedienteInvalido, match="Falta la aprobación de Intendencia"):
        exigir_pase_del_flujo(a, "SHAC", "EDU", Hechos(), NOMBRES, "INT")
    destino = exigir_pase_del_flujo(
        a, "SHAC", "EDU", Hechos(aprobaciones=frozenset({"INT"})), NOMBRES, "INT"
    )
    assert destino.orden == 3


def test_el_pase_va_solo_a_la_oficina_que_sigue() -> None:
    a = avance(COMPRA, 1, "EDU")
    with pytest.raises(ExpedienteInvalido, match="el pase es a Intendencia"):
        exigir_pase_del_flujo(a, "COMP", "EDU", Hechos(actuaciones_aqui=1), NOMBRES, "EDU")


def test_ultimo_paso_no_tiene_pase() -> None:
    a = avance(COMPRA, 4, "EDU")
    assert a.destino is None
    with pytest.raises(ExpedienteInvalido, match="último paso"):
        exigir_pase_del_flujo(a, "EDU", "EDU", Hechos(), NOMBRES, "COMP")


def test_los_hitos_de_los_modulos_se_comprueban() -> None:
    a = avance(COMPRA, 4, "EDU")
    assert faltantes(a, Hechos()) == [Condicion(Requisito.COMPRA_ADJUDICADA)]
    assert faltantes(a, Hechos(hitos=frozenset({Requisito.COMPRA_ADJUDICADA}))) == []


def test_devolver_a_oficinas_anteriores_sin_repetir() -> None:
    pasos = (*COMPRA, PasoFlujo(5, "INT", "Decreto", ()))
    assert [p.orden for p in devoluciones(pasos, 4, "EDU")] == [3, 2, 1]
    # Desde el paso 5 (Intendencia), Intendencia no figura: ya está ahí.
    assert [p.orden for p in devoluciones(pasos, 5, "EDU")] == [4, 3, 1]
    assert devoluciones(pasos, 1, "EDU") == []


def test_paso_inicial_segun_donde_esta() -> None:
    assert paso_inicial(COMPRA, "EDU", "EDU") == 1
    assert paso_inicial(COMPRA, "SHAC", "EDU") == 3
    with pytest.raises(ExpedienteInvalido, match="no forma parte"):
        paso_inicial(COMPRA, "LEG", "EDU")


def test_leer_condiciones_valida() -> None:
    assert leer_condiciones([{"requisito": "aprobacion", "oficina": "INT"}]) == (OK_INT,)
    with pytest.raises(ExpedienteInvalido, match="desconocido"):
        leer_condiciones([{"requisito": "firma"}])
    with pytest.raises(ExpedienteInvalido, match="de qué oficina"):
        leer_condiciones([{"requisito": "aprobacion"}])


def test_validar_flujo() -> None:
    activas = frozenset({"INT", "SHAC", "COMP"})
    validar_flujo(COMPRA, activas)
    with pytest.raises(ExpedienteInvalido, match="no está activa"):
        validar_flujo(COMPRA, frozenset({"INT", "SHAC"}))
    with pytest.raises(ExpedienteInvalido, match="ninguna oficina"):
        validar_flujo((PasoFlujo(1, None, "Nota", (OK_INT,)),), activas)
    with pytest.raises(ExpedienteInvalido, match="al menos un paso"):
        validar_flujo((), activas)


def test_hitos_segun_el_estado_de_la_compra() -> None:
    assert hitos_cumplidos(None) == frozenset()
    assert hitos_cumplidos(EstadoCompra("borrador", "EDU")) == frozenset()
    confirmado = hitos_cumplidos(EstadoCompra("confirmado", "EDU"))
    assert confirmado == {Requisito.PEDIDO_CONFIRMADO}
    con_decreto = hitos_cumplidos(EstadoCompra("adjudicado", "EDU", "decreto"))
    assert Requisito.DICTAMEN in con_decreto and Requisito.DECRETO not in con_decreto
    pagado = hitos_cumplidos(
        EstadoCompra("adjudicado", "EDU", None, "comprometido", tesoreria="pagada")
    )
    assert pagado == frozenset(HITOS)
