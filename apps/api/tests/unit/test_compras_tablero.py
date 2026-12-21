"""Grupos de la bandeja de Compras y datos del pedido."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.compras.domain.reglas import (
    CompraInvalida,
    datos_faltantes,
    leer_importe_buscado,
    leer_valor_estimado,
    validar_fecha_necesaria,
    validar_obligatorios,
    validar_texto_opcional,
)
from municipal.modules.compras.domain.tablero import Grupo, demorado, grupo


def _grupo(estado: str, **otros: object) -> Grupo:
    base: dict[str, object] = {
        "en_compras": False,
        "hay_presupuestos": False,
        "etapa": None,
        "ejecucion": None,
        "archivado": False,
    }
    return grupo(estado=estado, **{**base, **otros})  # type: ignore[arg-type]


def test_grupo_antes_de_adjudicar() -> None:
    assert _grupo("borrador", etapa="pedido") == Grupo.PREPARACION
    assert _grupo("confirmado", etapa="cotizacion") == Grupo.EN_CAMINO
    assert _grupo("confirmado", etapa="cotizacion", en_compras=True) == Grupo.PARA_COTIZAR
    assert _grupo("confirmado", en_compras=True, hay_presupuestos=True) == Grupo.COTIZANDO


@pytest.mark.parametrize(
    ("etapa", "ejecucion", "esperado"),
    [
        ("preventiva", None, Grupo.AUTORIZACION),
        ("auditoria", None, Grupo.AUTORIZACION),
        ("dictamen", None, Grupo.AUTORIZACION),
        ("decreto", None, Grupo.AUTORIZACION),
        ("recepcion", "remitos", Grupo.RECEPCION),
        ("recepcion", "facturas", Grupo.FACTURAS),
        ("compromiso", "compromiso", Grupo.PAGO),
        ("orden", "comprometido", Grupo.PAGO),
        ("pago", "comprometido", Grupo.PAGO),
        (None, "comprometido", Grupo.TERMINADA),
    ],
)
def test_grupo_adjudicado(etapa: str | None, ejecucion: str | None, esperado: Grupo) -> None:
    assert _grupo("adjudicado", etapa=etapa, ejecucion=ejecucion) == esperado


def test_archivado_no_espera_a_nadie() -> None:
    assert _grupo("confirmado", en_compras=True, archivado=True) == Grupo.TERMINADA


def test_demorado_solo_si_hay_limite_configurado() -> None:
    assert not demorado(Grupo.PARA_COTIZAR, 90, None)
    assert not demorado(Grupo.PARA_COTIZAR, 4, 5)
    assert demorado(Grupo.PARA_COTIZAR, 5, 5)
    assert not demorado(Grupo.TERMINADA, 90, 5)


def test_valor_estimado() -> None:
    assert leer_valor_estimado("") is None
    assert leer_valor_estimado("$ 1.250.000,50") == Decimal("1250000.50")
    for malo in ("0", "-5", "1,234", "mucho"):
        with pytest.raises(CompraInvalida):
            leer_valor_estimado(malo)
    assert leer_importe_buscado(" ") is None
    assert leer_importe_buscado("0") == 0


def test_fecha_y_textos() -> None:
    hoy = date(2026, 12, 21)
    assert validar_fecha_necesaria(None, hoy) is None
    assert validar_fecha_necesaria(hoy, hoy) == hoy
    with pytest.raises(CompraInvalida):
        validar_fecha_necesaria(date(2026, 12, 20), hoy)
    assert validar_texto_opcional("  a ", "el lugar", 5) == "a"
    with pytest.raises(CompraInvalida):
        validar_texto_opcional("demasiado", "el lugar", 5)


def test_datos_obligatorios() -> None:
    assert validar_obligatorios(["rubro", "justificacion", "rubro"]) == ["justificacion", "rubro"]
    with pytest.raises(CompraInvalida):
        validar_obligatorios(["otro"])
    cargados = {"justificacion": "", "rubro": None, "valor_estimado": Decimal("1.00")}
    assert datos_faltantes(["valor_estimado", "rubro", "justificacion"], cargados) == [
        "para qué se necesita",
        "el rubro",
    ]
    assert datos_faltantes([], cargados) == []
