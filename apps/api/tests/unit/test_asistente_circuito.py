"""Etapas del circuito de compra y próximo paso (sin base de datos)."""

from __future__ import annotations

import pytest

from municipal.modules.asistente.domain.circuito import (
    Destino,
    EstadoCompra,
    EstadoEtapa,
    Oficinas,
    Situacion,
    combinar,
    etapas,
    paso_de_compra,
    proximo_paso,
)

OFI = Oficinas("COMP", "CONT", "SHAC", "AUD", "LEG", "INT", "SUM", "TES")


@pytest.mark.parametrize(
    ("estado", "etapa", "oficina"),
    [
        (EstadoCompra("borrador", "EDU"), "pedido", "EDU"),
        (EstadoCompra("confirmado", "EDU"), "cotizacion", "COMP"),
        (EstadoCompra("adjudicado", "EDU", gasto="preventiva"), "preventiva", "CONT"),
        (EstadoCompra("adjudicado", "EDU", gasto="factibilidad"), "preventiva", "SHAC"),
        (EstadoCompra("adjudicado", "EDU", gasto="intervencion"), "auditoria", "AUD"),
        (EstadoCompra("adjudicado", "EDU", gasto="dictamen"), "dictamen", "LEG"),
        (EstadoCompra("adjudicado", "EDU", gasto="decreto"), "decreto", "INT"),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "recepcion"), "recepcion", "SUM"),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "facturas"), "recepcion", "COMP"),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "compromiso"), "compromiso", "CONT"),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido"), "orden", "CONT"),
        (
            EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido", "intervencion"),
            "orden",
            "AUD",
        ),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido", "pago"), "pago", "TES"),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido", "recibos"), "pago", "TES"),
        (EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido", "pagada"), None, None),
    ],
)
def test_paso_de_compra(estado: EstadoCompra, etapa: str | None, oficina: str | None) -> None:
    p = paso_de_compra(estado, OFI)
    assert (p.etapa, p.oficina) == (etapa, oficina)


def test_etapas_marca_hechas_actual_y_pendientes() -> None:
    lista = etapas("dictamen")
    estados = [e for _, _, e in lista]
    assert estados[:4] == [EstadoEtapa.HECHA] * 4
    assert estados[4] == EstadoEtapa.ACTUAL
    assert estados[5:] == [EstadoEtapa.PENDIENTE] * 5
    assert all(e == EstadoEtapa.HECHA for _, _, e in etapas(None))
    with pytest.raises(ValueError):
        etapas("otra")


def test_proximo_paso_segun_donde_esta() -> None:
    paso = paso_de_compra(EstadoCompra("adjudicado", "EDU", gasto="dictamen"), OFI)
    mias = frozenset({"LEG"})
    # En Asesoría Letrada: le toca dictaminar desde el pedido.
    p = proximo_paso(Situacion("en_oficina", "LEG", None), paso, mias, True)
    assert p is not None and p.te_toca and p.destino == Destino.PEDIDO and p.pase_sugerido is None
    # Todavía en Auditoría: hay que darle pase a Asesoría Letrada.
    p = proximo_paso(Situacion("en_oficina", "AUD", None), paso, frozenset({"AUD"}), True)
    assert p is not None and p.pase_sugerido == "LEG" and p.te_toca
    # En pase a Asesoría Letrada: primero recibirlo.
    p = proximo_paso(Situacion("en_pase", "AUD", "LEG"), paso, mias, True)
    assert p is not None and p.oficina == "LEG" and p.te_toca and p.destino == Destino.EXPEDIENTE
    # Archivado: nada.
    assert proximo_paso(Situacion("archivado", "AUD", None), paso, mias, True) is None
    # Sin compra y con actuaciones (recién caratulado: ver test_recien_caratulado...).
    p = proximo_paso(Situacion("en_oficina", "EDU", None, 1), None, frozenset(), False)
    assert p is not None and not p.te_toca and p.texto.startswith("Agregar una actuación")


def test_cada_paso_de_compra_tiene_su_accion() -> None:
    """El botón principal dice el paso concreto, nunca queda vacío en una compra."""
    casos = [
        EstadoCompra("borrador", "EDU"),
        EstadoCompra("confirmado", "EDU"),
        EstadoCompra("adjudicado", "EDU", gasto="preventiva"),
        EstadoCompra("adjudicado", "EDU", "autorizado", "recepcion"),
        EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido", "pago"),
        EstadoCompra("adjudicado", "EDU", "autorizado", "comprometido", "pagada"),
    ]
    acciones = [paso_de_compra(e, OFI).accion for e in casos]
    assert all(acciones)
    assert acciones[2] == "Hacer la imputación preventiva"


def test_recien_caratulado_sugiere_la_nota_inicial() -> None:
    nuevo = Situacion("en_oficina", "EDU", None, actuaciones=0)
    p = proximo_paso(nuevo, None, frozenset({"EDU"}), es_compra=False)
    assert p is not None
    assert (p.accion, p.te_toca, p.destino) == ("Agregar la nota inicial", True, Destino.EXPEDIENTE)
    # Con actuaciones ya no hay una acción concreta que sugerir fuera de una compra.
    con_nota = Situacion("en_oficina", "EDU", None, actuaciones=1)
    p = proximo_paso(con_nota, None, frozenset({"EDU"}), es_compra=False)
    assert p is not None and p.accion == ""


def test_accion_del_paso_en_su_oficina_y_al_recibir() -> None:
    paso = paso_de_compra(EstadoCompra("adjudicado", "EDU", gasto="dictamen"), OFI)
    aca = proximo_paso(Situacion("en_oficina", "LEG", None), paso, frozenset({"LEG"}), True)
    assert aca is not None and aca.accion == "Hacer el dictamen"
    en_pase = proximo_paso(Situacion("en_pase", "CONT", "LEG"), paso, frozenset({"LEG"}), True)
    assert en_pase is not None and en_pase.accion == "Recibir expediente"


def test_lo_entregado_se_paga_antes_de_esperar_el_resto() -> None:
    assert combinar("orden_compra", []) == ("orden_compra", None)
    assert combinar("recepcion", []) == ("recepcion", None)
    assert combinar("recepcion", ["pagada", "intervencion"]) == ("comprometido", "intervencion")
    assert combinar("recepcion", ["pagada"]) == ("recepcion", None)
    assert combinar("compromiso", ["orden"]) == ("compromiso", None)
    assert combinar("comprometido", ["pagada", "pagada"]) == ("comprometido", "pagada")
    assert combinar(None, []) == (None, None)
