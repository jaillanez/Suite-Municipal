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


# --- Recorridos dibujados (13/12/2026): inicio, decisiones y fin ---------------------------------

from municipal.modules.expedientes.domain.flujos import (  # noqa: E402
    Clase,
    Flecha,
    Recorrido,
    elegir_opcion,
    exigir_opcion,
    validar_recorrido,
)

# Inicio → Educación (nota) → Hacienda → ¿Supera el monto? Sí → Compras (licitación) /
# No → Compras (directa) … ambos a Contaduría → Fin. Y un «No hace falta» que termina.
DIBUJO = Recorrido(
    (
        PasoFlujo(1, None, "Inicio", clase=Clase.INICIO),
        PasoFlujo(2, None, "Nota de pedido", (ACT,)),
        PasoFlujo(3, "SHAC", "Analiza", (ACT,)),
        PasoFlujo(4, None, "¿Supera el monto de compra directa?", clase=Clase.DECISION),
        PasoFlujo(5, "COMP", "Licitación", (Condicion(Requisito.COMPRA_ADJUDICADA),)),
        PasoFlujo(6, "LEG", "Dictamen"),
        PasoFlujo(7, "CONT", "Preventiva"),
        PasoFlujo(8, None, "Fin", clase=Clase.FIN),
        PasoFlujo(
            9,
            "SHAC",
            "Autoriza compra directa",
            (OK_SHAC := Condicion(Requisito.APROBACION, "SHAC"),),
        ),
    ),
    (
        Flecha(1, 2),
        Flecha(2, 3),
        Flecha(3, 4),
        Flecha(4, 5, "Sí"),
        Flecha(4, 9, "No"),
        Flecha(5, 6),
        Flecha(6, 7),
        Flecha(9, 7),
        Flecha(7, 8),
    ),
)
NOMBRES2 = {**NOMBRES, "LEG": "Asesoría Letrada", "CONT": "Contaduría"}
ACTIVAS = frozenset({"EDU", "INT", "SHAC", "COMP", "LEG", "CONT"})


def test_recorrido_dibujado_es_valido() -> None:
    validar_recorrido(DIBUJO, ACTIVAS)


def test_sin_decision_sigue_la_flecha() -> None:
    a = avance(DIBUJO, 2, "EDU")
    assert a.destino is not None and a.destino.orden == 3
    assert not a.hay_decision


def test_la_decision_da_dos_caminos_y_la_rama_de_la_misma_oficina_suma_requisitos() -> None:
    a = avance(DIBUJO, 3, "EDU")
    assert a.hay_decision
    destinos = {(o.respuestas[0][1], o.destino.orden if o.destino else None) for o in a.opciones}
    assert destinos == {("Sí", 5), ("No", 7)}
    no = next(o for o in a.opciones if o.respuestas[0][1] == "No")
    assert [p.orden for p in no.extra] == [9]  # Hacienda autoriza antes de pasar a Contaduría
    # Por «No», falta la aprobación de Hacienda; por «Sí», alcanza con la actuación.
    h = Hechos(actuaciones_aqui=1)
    with pytest.raises(ExpedienteInvalido, match="aprobación de Hacienda"):
        exigir_opcion(a, "CONT", "EDU", h, NOMBRES2, "SHAC")
    assert exigir_opcion(a, "COMP", "EDU", h, NOMBRES2, "SHAC").destino.orden == 5  # type: ignore[union-attr]


def test_pase_a_una_oficina_que_no_es_de_ninguna_rama() -> None:
    a = avance(DIBUJO, 3, "EDU")
    with pytest.raises(ExpedienteInvalido, match="Compras o Contaduría"):
        elegir_opcion(a, "LEG", "EDU", NOMBRES2)


def test_el_ultimo_paso_termina() -> None:
    a = avance(DIBUJO, 7, "EDU")
    assert a.termina
    with pytest.raises(ExpedienteInvalido, match="último paso"):
        elegir_opcion(a, "SHAC", "EDU", NOMBRES2)


def test_devolver_sigue_las_flechas_hacia_atras() -> None:
    assert [p.orden for p in devoluciones(DIBUJO, 7, "EDU")] == [6, 9, 5, 2]
    # Desde Contaduría: Asesoría y Compras (rama Sí), Hacienda (rama No) y Educación.


def test_paso_inicial_en_orden_de_lectura() -> None:
    assert paso_inicial(DIBUJO, "EDU", "EDU") == 2
    assert paso_inicial(DIBUJO, "SHAC", "EDU") == 3


@pytest.mark.parametrize(
    ("cambio", "mensaje"),
    [
        (lambda n, f: (n, f[:-1]), "Del paso «Preventiva» tiene que salir una sola flecha"),
        (lambda n, f: (n, (*f, Flecha(2, 7))), "una sola flecha"),
        (
            lambda n, f: (n, tuple(Flecha(x.desde, x.hacia, "") for x in f)),
            "lleva su respuesta",
        ),
        (lambda n, f: (n, (*f[:3], Flecha(4, 5, "Sí"), Flecha(4, 9, "sí"), *f[5:])), "iguales"),
        (lambda n, f: (n[1:], f[1:]), "un solo «Inicio»"),
        (
            lambda n, f: ((*n, PasoFlujo(10, "INT", "Suelta")), (*f, Flecha(10, 8))),
            "No se llega al paso «Suelta»",
        ),
    ],
)
def test_recorridos_invalidos(cambio, mensaje) -> None:  # type: ignore[no-untyped-def]
    nodos, flechas = cambio(DIBUJO.nodos, DIBUJO.flechas)
    with pytest.raises(ExpedienteInvalido, match=mensaje):
        validar_recorrido(Recorrido(tuple(nodos), tuple(flechas)), ACTIVAS)


def test_aprobacion_de_una_oficina_que_no_paso() -> None:
    nodos = list(DIBUJO.nodos)
    nodos[1] = PasoFlujo(2, None, "Nota de pedido", (Condicion(Requisito.APROBACION, "LEG"),))
    with pytest.raises(ExpedienteInvalido, match="aprobación de LEG"):
        validar_recorrido(Recorrido(tuple(nodos), DIBUJO.flechas), ACTIVAS)


def test_recorrido_en_fila_sin_flechas_sigue_por_numero() -> None:
    r = Recorrido(COMPRA)
    assert [(f.desde, f.hacia) for f in r.flechas] == [(1, 2), (2, 3), (3, 4)]
