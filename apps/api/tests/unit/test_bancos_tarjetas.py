"""Cobros con tarjeta y cuenta puente: lectura de la liquidación, asientos y saldo del puente."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.asientos import CuentaContable, asiento_recaudacion
from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo
from municipal.modules.bancos.domain.tarjetas import (
    ClaseTarjeta,
    LiquidacionDeMovimiento,
    Ramo,
    asiento_cobro,
    aviso_acreditacion,
    leer_clase,
    leer_liquidacion,
    leer_ramo,
    puentes_de,
    resumen_puente,
    validar_fechas,
)

D = Decimal
CR, DB = ClaseTarjeta.CREDITO, ClaseTarjeta.DEBITO


def test_liquidacion_real_de_visa_credito_cierra() -> None:
    # Importes de una liquidación Fiserv real (Visa crédito, 20/11/2026).
    liq = leer_liquidacion("96.324,46", "5.763,54", "1.210,34", "", "89.350,58")
    assert liq.descuentos == D("6973.88") and liq.neto == D("89350.58")


def test_liquidacion_que_no_cierra_o_negativa() -> None:
    with pytest.raises(BancoInvalido, match="No cierra"):
        leer_liquidacion("100", "1", "0,21", "", "98")
    with pytest.raises(BancoInvalido, match="no puede ser negativo"):
        leer_liquidacion("100", "-1", "", "", "101")
    with pytest.raises(BancoInvalido, match="mayores que el bruto"):
        leer_liquidacion("100", "100", "", "", "1")


def test_clase_ramo_y_fechas() -> None:
    assert leer_clase(" Debito ") == DB and leer_ramo("COMERCIO") == Ramo.COMERCIO
    with pytest.raises(BancoInvalido):
        leer_clase("prepaga")
    with pytest.raises(BancoInvalido):
        leer_ramo("")
    with pytest.raises(BancoInvalido, match="posterior a la de pago"):
        validar_fechas(date(2026, 11, 20), date(2026, 11, 18), date(2026, 12, 1))


def test_asiento_del_cobro_y_vinculos_faltantes() -> None:
    a = asiento_cobro({}, clase=CR, ramo=Ramo.INMUEBLES, importe=D("10"))
    assert [(x.clave, x.debe, x.haber) for x in a.lineas] == [
        ("puente:credito", D("10"), D("0.00")),
        ("ramo:inmuebles", D("0.00"), D("10")),
    ]
    assert not a.completo and len(a.faltan) == 2


def test_acreditacion_va_contra_las_cuentas_puente() -> None:
    liqs = [
        LiquidacionDeMovimiento(CR, D("1000"), D("951.60")),
        LiquidacionDeMovimiento(DB, D("200"), D("197.58")),
    ]
    vinc = {
        k: CuentaContable(k, k, f"cuenta:{k}")
        for k in ("banco:1", "comision:9", "puente:credito", "puente:debito")
    }
    a = asiento_recaudacion(
        vinc,
        tipo=Tipo.RECAUDACION,
        importe=D("1149.18"),
        banco=(1, "Banco"),
        canal=(9, "Mastercard"),
        bruto=None,
        acredita_neto=True,
        puentes=puentes_de(liqs),
        aviso_puentes=aviso_acreditacion(D("1149.18"), liqs),
    )
    assert a.completo
    assert [(x.clave, x.debe, x.haber) for x in a.lineas] == [
        ("banco:1", D("1149.18"), D("0.00")),
        ("comision:9", D("50.82"), D("0.00")),
        ("puente:credito", D("0.00"), D("1000")),
        ("puente:debito", D("0.00"), D("200")),
    ]
    assert "falta vincular alguna" in aviso_acreditacion(D("1149.18"), liqs[:1])


def test_resumen_del_puente_por_fecha_de_operacion() -> None:
    d1, d2 = date(2026, 11, 18), date(2026, 11, 19)
    filas = resumen_puente(
        [(d1, CR, D("600")), (d1, CR, D("400")), (d2, DB, D("250"))],
        [(d1, CR, D("1000")), (d2, DB, D("200")), (d1, DB, D("5"))],
    )
    assert [(f.fecha, f.clase, f.diferencia) for f in filas] == [
        (d1, CR, D("0")),
        (d1, DB, D("-5")),
        (d2, DB, D("50")),
    ]
