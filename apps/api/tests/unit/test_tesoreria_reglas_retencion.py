"""Cálculo de retenciones con reglas por concepto y condición (estructura de la RG 830)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from municipal.modules.tesoreria.domain.reglas import BaseCalculo, TesoreriaInvalida
from municipal.modules.tesoreria.domain.reglas_retencion import (
    Modo,
    Regla,
    Tramo,
    armar_regla,
    calcular,
    impuesto_por_escala,
    leer_porcentaje,
    validar_tramos,
)

D = Decimal
CERO = D("0.00")
ESCALA = [
    Tramo(D("0"), D("8000"), D("0"), D("5")),
    Tramo(D("8000"), D("16000"), D("400"), D("9")),
    Tramo(D("16000"), None, D("1120"), D("12")),
]


def _alicuota(**kw: object) -> Regla:
    datos: dict[str, object] = {
        "modo": Modo.ALICUOTA,
        "base": BaseCalculo.TOTAL,
        "alicuota": D("2"),
    }
    datos.update(kw)
    return Regla(**datos)  # type: ignore[arg-type]


def test_monto_no_sujeto_mensual_y_acumulado() -> None:
    regla = _alicuota(minimo_no_sujeto=D("224000"))
    primero = calcular(regla, base=D("200000"), acumulado_previo=CERO, retenido_previo=CERO)
    assert primero.importe == CERO  # no llega al no sujeto
    segundo = calcular(regla, base=D("100000"), acumulado_previo=D("200000"), retenido_previo=CERO)
    # (300.000 − 224.000) × 2 % = 1.520
    assert segundo.sujeto == D("76000.00") and segundo.importe == D("1520.00")
    tercero = calcular(
        regla, base=D("50000"), acumulado_previo=D("300000"), retenido_previo=D("1520")
    )
    assert tercero.importe == D("1000.00")  # 126.000 × 2 % − 1.520 ya retenido
    assert "ya retenido" in tercero.detalle


def test_importe_minimo_de_retencion() -> None:
    regla = _alicuota(minimo_retencion=D("240"))
    r = calcular(regla, base=D("10000"), acumulado_previo=CERO, retenido_previo=CERO)
    assert r.importe == CERO and "no llega al mínimo" in r.detalle  # 200 < 240
    r = calcular(regla, base=D("15000"), acumulado_previo=CERO, retenido_previo=CERO)
    assert r.importe == D("300.00")


def test_tope_y_exclusion() -> None:
    regla = _alicuota(alicuota=D("10"), tope=D("1000"))
    r = calcular(regla, base=D("50000"), acumulado_previo=CERO, retenido_previo=CERO)
    assert r.importe == D("1000.00") and "tope" in r.detalle
    sin_tope = _alicuota(alicuota=D("10"))
    r = calcular(
        sin_tope, base=D("50000"), acumulado_previo=CERO, retenido_previo=CERO, exclusion=D("50")
    )
    assert r.importe == D("2500.00") and "exclusión del 50 %" in r.detalle
    r = calcular(
        sin_tope, base=D("50000"), acumulado_previo=CERO, retenido_previo=CERO, exclusion=D("100")
    )
    assert r.importe == CERO


def test_escala_por_tramos() -> None:
    assert impuesto_por_escala(ESCALA, D("0")) == CERO
    assert impuesto_por_escala(ESCALA, D("4000")) == D("200")
    assert impuesto_por_escala(ESCALA, D("8000")) == D("400")
    assert impuesto_por_escala(ESCALA, D("40000")) == D("4000.00")
    regla = Regla(
        modo=Modo.ESCALA, base=BaseCalculo.TOTAL, tramos=ESCALA, minimo_no_sujeto=D("10000")
    )
    r = calcular(regla, base=D("50000"), acumulado_previo=CERO, retenido_previo=CERO)
    assert r.importe == D("4000.00") and "escala" in r.detalle


def test_no_retiene_y_nunca_mas_que_la_base() -> None:
    r = calcular(
        Regla(modo=Modo.NO_RETIENE, base=BaseCalculo.TOTAL),
        base=D("50000"),
        acumulado_previo=CERO,
        retenido_previo=CERO,
    )
    assert r.importe == CERO and r.detalle.startswith("No se retiene")
    r = calcular(
        _alicuota(alicuota=D("100")), base=D("10"), acumulado_previo=D("90"), retenido_previo=CERO
    )
    assert r.importe == D("10.00")


def test_tramos_validos() -> None:
    assert validar_tramos(list(reversed(ESCALA)))[0].desde == 0  # se ordenan
    with pytest.raises(TesoreriaInvalida, match="empieza en"):
        validar_tramos(ESCALA[1:])
    with pytest.raises(TesoreriaInvalida, match="seguidos"):
        validar_tramos([ESCALA[0], ESCALA[2]])
    with pytest.raises(TesoreriaInvalida, match="último"):
        validar_tramos([Tramo(D("0"), D("10"), D("0"), D("1"))])
    with pytest.raises(TesoreriaInvalida):
        validar_tramos([])


def test_armar_regla() -> None:
    r = armar_regla(
        modo="escala",
        base=BaseCalculo.SIN_IVA,
        alicuota=None,
        tramos=[("0", "8.000", "0", "5"), ("8.000", None, "400", "9")],
        minimo_no_sujeto="67.170",
        minimo_retencion="",
        tope="",
    )
    assert r.modo == Modo.ESCALA and r.tramos[1].fijo == D("400.00")
    assert r.minimo_no_sujeto == D("67170.00") and r.tope is None
    with pytest.raises(TesoreriaInvalida):
        armar_regla(
            modo="alicuota",
            base=BaseCalculo.TOTAL,
            alicuota="",
            tramos=[],
            minimo_no_sujeto="0",
            minimo_retencion="0",
            tope=None,
        )
    with pytest.raises(TesoreriaInvalida, match="Elegí cómo"):
        armar_regla(
            modo="otro",
            base=BaseCalculo.TOTAL,
            alicuota="1",
            tramos=[],
            minimo_no_sujeto="0",
            minimo_retencion="0",
            tope=None,
        )
    assert leer_porcentaje("2,5", "x") == D("2.5000")
    with pytest.raises(TesoreriaInvalida):
        leer_porcentaje("101", "x")


def test_pago_por_pago_con_base_minima() -> None:
    """Como Ingresos Brutos de San Juan: cada pago por separado, solo si llega a la base mínima."""
    regla = _alicuota(alicuota=D("2.5"), acumula=False, base_minima=D("170000"))
    debajo = calcular(
        regla, base=D("169999.99"), acumulado_previo=D("500000"), retenido_previo=D("0")
    )
    assert debajo.importe == CERO
    assert "base mínima" in debajo.detalle
    # No suma lo pagado antes ni descuenta lo retenido antes en el mes.
    r = calcular(regla, base=D("200000"), acumulado_previo=D("500000"), retenido_previo=D("12500"))
    assert r.importe == D("5000.00")
    assert r.detalle.startswith("Base del pago")


def test_umbral_mensual() -> None:
    """Como el SUSS de seguridad: no retiene hasta que el mes supera el umbral; después, todo el
    pago."""
    regla = _alicuota(alicuota=D("6"), acumula=False, umbral_mensual=D("80000"))
    assert (
        calcular(
            regla, base=D("50000"), acumulado_previo=D("30000"), retenido_previo=D("0")
        ).importe
        == CERO
    )
    r = calcular(regla, base=D("50000"), acumulado_previo=D("40000"), retenido_previo=D("0"))
    assert r.importe == D("3000.00")


def test_armar_regla_umbral() -> None:
    regla = armar_regla(
        modo="alicuota",
        base=BaseCalculo.SIN_IVA,
        alicuota="2.5",
        tramos=[],
        minimo_no_sujeto="0",
        minimo_retencion="0",
        tope=None,
        acumula=False,
        base_minima="170000",
        umbral_mensual="",
    )
    assert not regla.acumula
    assert regla.base_minima == D("170000")
    assert regla.umbral_mensual == 0
    with pytest.raises(TesoreriaInvalida):
        armar_regla(
            modo="alicuota",
            base=BaseCalculo.TOTAL,
            alicuota="1",
            tramos=[],
            minimo_no_sujeto="0",
            minimo_retencion="0",
            tope=None,
            base_minima="-5",
        )
