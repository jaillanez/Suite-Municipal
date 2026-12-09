"""Etapas del circuito de compra y próximo paso (sin base de datos)."""

from __future__ import annotations

import pytest

from municipal.modules.asistente.domain.circuito import (
    Destino,
    EstadoCompra,
    EstadoEtapa,
    Oficinas,
    Situacion,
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
    # Sin compra.
    p = proximo_paso(Situacion("en_oficina", "EDU", None), None, frozenset(), False)
    assert p is not None and not p.te_toca and p.texto.startswith("Agregar una actuación")
