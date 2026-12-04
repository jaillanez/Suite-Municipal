"""Reglas de la orden de pago y el pago: importe en letras, retenciones y etapas."""

from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.tesoreria.domain.letras import entero_en_letras, pesos_en_letras
from municipal.modules.tesoreria.domain.reglas import (
    EstadoLinea,
    Etapa,
    Medio,
    TesoreriaInvalida,
    calcular_retencion,
    etapa_actual,
    exigir_neto,
    formatear_cuit,
    leer_alicuota,
    leer_medio,
    leer_monto,
    numero_certificado,
    validar_comprobante,
    validar_cuit_agente,
    validar_recibo,
)

D = Decimal


@pytest.mark.parametrize(
    ("numero", "letras"),
    [
        (0, "CERO"),
        (1, "UNO"),
        (16, "DIECISÉIS"),
        (21, "VEINTIUNO"),
        (30, "TREINTA"),
        (45, "CUARENTA Y CINCO"),
        (100, "CIEN"),
        (101, "CIENTO UNO"),
        (500, "QUINIENTOS"),
        (1000, "MIL"),
        (1001, "MIL UNO"),
        (21000, "VEINTIÚN MIL"),
        (31000, "TREINTA Y UN MIL"),
        (100000, "CIEN MIL"),
        (695350, "SEISCIENTOS NOVENTA Y CINCO MIL TRESCIENTOS CINCUENTA"),
        (1000000, "UN MILLÓN"),
        (2000000, "DOS MILLONES"),
        (21000000, "VEINTIÚN MILLONES"),
        (1123303, "UN MILLÓN CIENTO VEINTITRÉS MIL TRESCIENTOS TRES"),
    ],
)
def test_entero_en_letras(numero: int, letras: str) -> None:
    assert entero_en_letras(numero) == letras


def test_pesos_en_letras_como_la_orden_4487() -> None:
    assert (
        pesos_en_letras(D("1123303.74"))
        == "UN MILLÓN CIENTO VEINTITRÉS MIL TRESCIENTOS TRES CON 74/100"
    )
    assert pesos_en_letras(D("427953.74")).endswith("NOVECIENTOS CINCUENTA Y TRES CON 74/100")
    assert pesos_en_letras(D("0.05")) == "CERO CON 05/100"
    with pytest.raises(ValueError):
        pesos_en_letras(D("-1"))


def test_retencion_sin_minimo_es_la_alicuota_sobre_el_pago() -> None:
    r = calcular_retencion(
        base=D("695350.00"),
        acumulado_previo=D("0"),
        retenido_previo=D("0"),
        alicuota=D("2.5"),
        minimo=D("0"),
    )
    assert r.importe == D("17383.75")


def test_retencion_por_acumulado_del_mes() -> None:
    # Primer pago del mes, debajo del mínimo: no retiene.
    primero = calcular_retencion(
        base=D("60000"),
        acumulado_previo=D("0"),
        retenido_previo=D("0"),
        alicuota=D("2"),
        minimo=D("100000"),
    )
    assert primero.importe == D("0.00")
    # Segundo pago: el acumulado (150.000) pasa el mínimo; retiene 2 % de los 50.000 excedentes.
    segundo = calcular_retencion(
        base=D("90000"),
        acumulado_previo=D("60000"),
        retenido_previo=D("0"),
        alicuota=D("2"),
        minimo=D("100000"),
    )
    assert segundo.importe == D("1000.00")
    # Tercero: 2 % de (250.000 − 100.000) − 1.000 ya retenidos = 2.000.
    tercero = calcular_retencion(
        base=D("100000"),
        acumulado_previo=D("150000"),
        retenido_previo=D("1000"),
        alicuota=D("2"),
        minimo=D("100000"),
    )
    assert tercero.importe == D("2000.00")


def test_retencion_nunca_supera_el_pago_ni_es_negativa() -> None:
    assert calcular_retencion(
        base=D("10"),
        acumulado_previo=D("1000000"),
        retenido_previo=D("0"),
        alicuota=D("100"),
        minimo=D("0"),
    ).importe == D("10.00")
    assert calcular_retencion(
        base=D("10"),
        acumulado_previo=D("0"),
        retenido_previo=D("500"),
        alicuota=D("2"),
        minimo=D("0"),
    ).importe == D("0.00")


def test_redondeo_comercial() -> None:
    r = calcular_retencion(
        base=D("100.10"),
        acumulado_previo=D("0"),
        retenido_previo=D("0"),
        alicuota=D("2.5"),
        minimo=D("0"),
    )
    assert r.importe == D("2.50")  # 2,5025 → 2,50
    r = calcular_retencion(
        base=D("100.30"),
        acumulado_previo=D("0"),
        retenido_previo=D("0"),
        alicuota=D("2.5"),
        minimo=D("0"),
    )
    assert r.importe == D("2.51")  # 2,5075 → 2,51


def test_etapas() -> None:
    pagada = EstadoLinea(pagada=True, con_recibo=False)
    cerrada = EstadoLinea(pagada=True, con_recibo=True)
    falta = EstadoLinea(pagada=False, con_recibo=False)
    assert etapa_actual(hay_orden=False, intervencion_favorable=False, lineas=[]) == Etapa.ORDEN
    assert (
        etapa_actual(hay_orden=True, intervencion_favorable=False, lineas=[falta])
        == Etapa.INTERVENCION
    )
    assert (
        etapa_actual(hay_orden=True, intervencion_favorable=True, lineas=[cerrada, falta])
        == Etapa.PAGO
    )
    assert (
        etapa_actual(hay_orden=True, intervencion_favorable=True, lineas=[cerrada, pagada])
        == Etapa.RECIBOS
    )
    assert (
        etapa_actual(hay_orden=True, intervencion_favorable=True, lineas=[cerrada, cerrada])
        == Etapa.PAGADA
    )


def test_lectura_de_datos() -> None:
    assert leer_alicuota("2,5") == D("2.5000")
    assert leer_alicuota("1.75%") == D("1.7500")
    for malo in ("0", "-1", "101", "abc", "1,23456"):
        with pytest.raises(TesoreriaInvalida):
            leer_alicuota(malo)
    assert leer_monto("100.000", "el mínimo") == D("100000.00")
    assert leer_monto("0", "la retención") == D("0.00")
    with pytest.raises(TesoreriaInvalida):
        leer_monto("0", "el pago", cero=False)
    with pytest.raises(TesoreriaInvalida):
        leer_monto("-5", "la retención")
    assert leer_medio("cheque") == Medio.CHEQUE
    with pytest.raises(TesoreriaInvalida):
        leer_medio("efectivo")
    assert validar_comprobante(" 00012345 ", Medio.CHEQUE) == "00012345"
    with pytest.raises(TesoreriaInvalida, match="cheque"):
        validar_comprobante("", Medio.CHEQUE)
    with pytest.raises(TesoreriaInvalida):
        validar_recibo("R#1")
    assert validar_cuit_agente("30-66102647-9") == "30661026479"
    assert validar_cuit_agente("") == ""
    with pytest.raises(TesoreriaInvalida):
        validar_cuit_agente("123")


def test_formatos() -> None:
    assert formatear_cuit("20273500287") == "20-27350028-7"
    assert formatear_cuit("123") == "123"
    assert numero_certificado(2026, 15) == "000015/2026"
    assert exigir_neto(D("100"), D("2.5")) == D("97.50")
    with pytest.raises(TesoreriaInvalida):
        exigir_neto(D("100"), D("100.01"))
