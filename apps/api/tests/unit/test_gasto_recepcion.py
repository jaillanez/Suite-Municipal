"""Reglas de la recepción, las facturas y el compromiso del gasto (etapa 9)."""

from __future__ import annotations

import pytest

from municipal.modules.gasto.domain.recepcion import (
    EstadoProveedor,
    Etapa,
    comprobante,
    etapa_actual,
    validar_cae,
    validar_numero_remito,
    validar_punto_venta,
    validar_tipo_factura,
)
from municipal.modules.gasto.domain.reglas import GastoInvalido


def test_etapa_sigue_el_orden_del_expediente() -> None:
    sin_orden = EstadoProveedor(False)
    espera = EstadoProveedor(True)
    parcial_sin_facturar = EstadoProveedor(True, falta_recibir=True, sin_facturar=True)
    parcial_facturada = EstadoProveedor(True, falta_recibir=True, sin_comprometer=True)
    terminada = EstadoProveedor(True, falta_recibir=False)
    assert etapa_actual([terminada, sin_orden], False) == Etapa.ORDEN_COMPRA
    assert etapa_actual([espera, espera], False) == Etapa.RECEPCION
    # Lo que ya llegó sigue su camino sin esperar el resto.
    assert etapa_actual([parcial_sin_facturar, espera], False) == Etapa.FACTURAS
    assert etapa_actual([parcial_facturada, parcial_sin_facturar], False) == Etapa.COMPROMISO
    assert etapa_actual([espera], True) == Etapa.RECEPCION
    assert etapa_actual([terminada], True) == Etapa.COMPROMETIDO
    assert etapa_actual([terminada], False) == Etapa.SIN_ENTREGAS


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
