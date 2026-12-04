"""Reglas de la recepción, las facturas y el compromiso del gasto (etapa 9)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.gasto.domain.recepcion import (
    EstadoProveedor,
    Etapa,
    comprobante,
    etapa_actual,
    exigir_importe_autorizado,
    validar_cae,
    validar_numero_remito,
    validar_punto_venta,
    validar_tipo_factura,
)
from municipal.modules.gasto.domain.reglas import GastoInvalido


def test_etapa_sigue_el_orden_del_expediente() -> None:
    sin_nada = EstadoProveedor(False, False)
    con_remito = EstadoProveedor(True, False)
    completo = EstadoProveedor(True, True)
    assert etapa_actual([completo, sin_nada], False) == Etapa.RECEPCION
    assert etapa_actual([completo, con_remito], False) == Etapa.FACTURAS
    assert etapa_actual([completo, completo], False) == Etapa.COMPROMISO
    assert etapa_actual([completo], True) == Etapa.COMPROMETIDO


def test_datos_de_remito_y_factura() -> None:
    assert validar_numero_remito("  0001-00010287 ") == "0001-00010287"
    with pytest.raises(GastoInvalido):
        validar_numero_remito("")
    with pytest.raises(GastoInvalido):
        validar_numero_remito("R#1")
    assert validar_tipo_factura("b") == "B"
    with pytest.raises(GastoInvalido):
        validar_tipo_factura("X")
    with pytest.raises(GastoInvalido):
        validar_punto_venta(0)
    assert validar_cae("86485234153348") == "86485234153348"
    assert validar_cae("") == ""
    with pytest.raises(GastoInvalido):
        validar_cae("8648")
    assert comprobante("B", 3, 1509) == "Factura B 00003-00001509"


def test_la_factura_es_por_lo_autorizado() -> None:
    exigir_importe_autorizado("PRUEBA", Decimal("695350.00"), Decimal("695350.00"))
    with pytest.raises(GastoInvalido, match="tienen que coincidir"):
        exigir_importe_autorizado("PRUEBA", Decimal("695350.01"), Decimal("695350.00"))
