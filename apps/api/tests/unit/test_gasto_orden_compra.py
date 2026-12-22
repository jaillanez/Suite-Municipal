"""Reglas de la orden de compra: entregas en partes, control de la factura y servicios mensuales."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.gasto.domain.orden_compra import (
    EstadoOrden,
    Facturado,
    Recibido,
    Renglon,
    cantidad_texto,
    controlar_factura,
    cronograma,
    estado_orden,
    importe_entregado,
    leer_cantidad,
    leer_precio,
    por_mes,
    validar_entrega,
)
from municipal.modules.gasto.domain.pdf_orden_compra import (
    OrdenCompraPdf,
    RenglonOrden,
    orden_compra_en_pdf,
)
from municipal.modules.gasto.domain.reglas import GastoInvalido

D = Decimal
AZUCAR = Renglon(1, "Azúcar", "Kilogramo", D("50"), D("1000"), D("50000.00"))
YERBA = Renglon(2, "Yerba", "Kilogramo", D("10"), D("2500.50"), D("25005.00"))
ORDEN = {"a": AZUCAR, "y": YERBA}


def test_numeros_como_se_escriben() -> None:
    assert leer_cantidad("1.234,5", "Azúcar") == D("1234.500")
    assert leer_cantidad("1.500", "Azúcar") == 1500
    assert leer_precio("1.000", "Yerba") == 1000
    assert leer_cantidad("", "Azúcar") == 0
    assert leer_precio("2500,5", "Yerba") == D("2500.5000")
    for malo in ("-1", "x", "NaN", "1,2345"):
        with pytest.raises(GastoInvalido):
            leer_cantidad(malo, "Azúcar")
    assert cantidad_texto(D("50.000")) == "50"
    assert cantidad_texto(D("2.500")) == "2,5"
    assert cantidad_texto(D("100")) == "100"
    assert cantidad_texto(D("1500.25")) == "1.500,25"


def test_no_se_recibe_mas_de_lo_pedido() -> None:
    parcial = {"a": replace(AZUCAR, recibida=D("30"))}
    ok = validar_entrega(parcial, {"a": Recibido(D("15"), D("5"), " Bolsas rotas ")})
    assert ok == {"a": Recibido(D("15"), D("5"), "Bolsas rotas")}
    with pytest.raises(GastoInvalido, match="faltan 20 Kilogramo y cargaste 21"):
        validar_entrega(parcial, {"a": Recibido(D("21"))})
    with pytest.raises(GastoInvalido, match="faltan 20"):
        validar_entrega(parcial, {"a": Recibido(D("20"), D("1"), "rotas")})
    with pytest.raises(GastoInvalido, match="por qué se rechaza"):
        validar_entrega(parcial, {"a": Recibido(D("1"), D("1"))})
    with pytest.raises(GastoInvalido, match="al menos un renglón"):
        validar_entrega(parcial, {"a": Recibido(D("0"))})
    with pytest.raises(GastoInvalido, match="al menos un renglón"):
        validar_entrega(parcial, {"a": Recibido(D("0"), D("3"), "vencido")})
    with pytest.raises(GastoInvalido, match="no es de esta orden"):
        validar_entrega(parcial, {"otro": Recibido(D("1"))})


def test_la_factura_coincide_o_dice_que_renglon_esta_mal() -> None:
    recibido = {"a": D("20"), "y": D("10")}
    bien = {"a": Facturado(D("20"), D("1000")), "y": Facturado(D("10"), D("2500.50"))}
    assert controlar_factura(ORDEN, recibido, bien, D("45005.00")) == {
        "a": D("20000.00"),
        "y": D("25005.00"),
    }
    with pytest.raises(GastoInvalido, match="tienen que coincidir"):
        controlar_factura(ORDEN, recibido, bien, D("45005.01"))
    mal = {"a": Facturado(D("25"), D("1000")), "y": Facturado(D("10"), D("2600"))}
    with pytest.raises(GastoInvalido) as error:
        controlar_factura(ORDEN, recibido, mal, D("51000.00"))
    assert "«Azúcar»: se factura 25 Kilogramo y se recibió 20" in str(error.value)
    assert "«Yerba»: se factura a $ 2.600 y la orden dice $ 2.500,5" in str(error.value)
    with pytest.raises(GastoInvalido, match="«Yerba».*no está en las entregas"):
        controlar_factura(ORDEN, {"a": D("20")}, bien, D("45005.00"))
    with pytest.raises(GastoInvalido, match="«Yerba»: se factura 0"):
        controlar_factura(ORDEN, recibido, {"a": bien["a"]}, D("20000.00"))


def test_los_centavos_del_redondeo_cierran_justo() -> None:
    """3 partes de 1 a $ 0,335 dan 0,34 + 0,34 y la última se lleva lo que falta: 1,01 en total."""
    r = Renglon(1, "Tornillo", "Unidad", D("3"), D("0.335"), D("1.01"))
    total = D("0")
    for _ in range(3):
        valor = importe_entregado(r, D("1"))
        total += valor
        r = replace(r, facturada=r.facturada + 1, importe_facturado=r.importe_facturado + valor)
    assert total == r.importe
    assert importe_entregado(replace(AZUCAR), D("50")) == D("50000.00")


def test_servicio_mensual() -> None:
    assert cronograma(date(2026, 11, 30), 4) == [
        date(2026, 11, 30),
        date(2026, 12, 30),
        date(2027, 1, 30),
        date(2027, 2, 28),
    ]
    for malo in (1, 61):
        with pytest.raises(GastoInvalido):
            cronograma(date(2026, 1, 1), malo)
    assert por_mes(D("12"), 12, "Alquiler") == 1
    assert por_mes(D("6"), 12, "Limpieza") == D("0.5")
    with pytest.raises(GastoInvalido, match="se pide en meses"):
        por_mes(D("1"), 12, "Alquiler")


def test_estado_de_la_orden() -> None:
    medio = replace(AZUCAR, recibida=D("20"))
    todo = replace(AZUCAR, recibida=D("50"))
    assert estado_orden(False, [AZUCAR, YERBA]) == EstadoOrden.PENDIENTE
    assert estado_orden(False, [medio, YERBA]) == EstadoOrden.PARCIAL
    assert estado_orden(True, [medio, YERBA]) == EstadoOrden.CERRADA
    assert estado_orden(True, [todo]) == EstadoOrden.COMPLETA


def test_pdf_de_la_orden() -> None:
    pdf = orden_compra_en_pdf(
        OrdenCompraPdf(
            organismo="Municipalidad de PRUEBA",
            oficina="Compras",
            numero="12/2026",
            fecha=date(2026, 12, 22),
            expediente="99971-ZZZ-2026",
            decreto="1/2026",
            proveedor="PRUEBA Ñandú S.A.",
            cuit="30-99999999-1",
            plazo_entrega="10 días",
            entregar_antes=date(2027, 1, 5),
            lugar_entrega="Depósito",
            forma_pago="30 días",
            observaciones="",
            anulada=True,
            total=D("50000.00"),
            renglones=tuple(
                RenglonOrden(n, "Azúcar", "50", "Kilogramo", D("1000.1250"), D("50000.00"))
                for n in range(1, 60)
            ),
            vencimientos=(date(2027, 1, 1), date(2027, 2, 1)),
        )
    )
    assert pdf.startswith(b"%PDF")
