"""Asientos propuestos desde el libro banco: cuentas de prueba «PRUEBA-…», no las del municipio."""

from __future__ import annotations

from decimal import Decimal

from municipal.modules.bancos.domain.asientos import (
    Asiento,
    CuentaContable,
    Retencion,
    asiento_movimiento,
    clave_banco,
    clave_retencion,
    clave_tipo,
)
from municipal.modules.bancos.domain.reglas import Tipo

D = Decimal
BANCO = ("b1", "PRUEBA-Banco n.º 1")
OTRO = ("b2", "PRUEBA-Banco n.º 2")
VINC = {
    clave_banco("b1"): CuentaContable("PRUEBA-1.1.1.02", "Banco 1"),
    clave_banco("b2"): CuentaContable("PRUEBA-1.1.1.03", "Banco 2"),
    clave_tipo(Tipo.DEBITO_BANCARIO): CuentaContable("PRUEBA-5.1", "Gastos bancarios"),
    clave_tipo(Tipo.TRANSFERENCIA_RECIBIDA): CuentaContable("PRUEBA-4.1", "Tasas"),
    clave_tipo(Tipo.PAGO): CuentaContable("PRUEBA-2.1", "Proveedores"),
    clave_retencion("r1"): CuentaContable("PRUEBA-2.2", "Retenciones a depositar"),
}


def _cuentas(a: Asiento | None) -> list[tuple[str | None, D, D]]:
    assert a is not None
    return [(x.cuenta.codigo if x.cuenta else None, x.debe, x.haber) for x in a.lineas]


def test_ingreso_debe_banco_haber_tipo() -> None:
    a = asiento_movimiento(
        VINC,
        tipo=Tipo.TRANSFERENCIA_RECIBIDA,
        importe=D("100.00"),
        banco=BANCO,
        etiqueta_tipo="Transferencia recibida",
    )
    assert a is not None and a.completo
    assert _cuentas(a) == [
        ("PRUEBA-1.1.1.02", D("100.00"), D("0.00")),
        ("PRUEBA-4.1", D("0.00"), D("100.00")),
    ]


def test_egreso_debe_tipo_haber_banco() -> None:
    a = asiento_movimiento(
        VINC, tipo=Tipo.DEBITO_BANCARIO, importe=D("12.50"), banco=BANCO, etiqueta_tipo="Débito"
    )
    assert a is not None and a.completo and a.debe == a.haber == D("12.50")
    assert _cuentas(a)[0][0] == "PRUEBA-5.1"
    assert _cuentas(a)[1] == ("PRUEBA-1.1.1.02", D("0.00"), D("12.50"))


def test_sin_vinculo_no_inventa_la_cuenta() -> None:
    a = asiento_movimiento(
        VINC, tipo=Tipo.CREDITO_BANCARIO, importe=D("5"), banco=BANCO, etiqueta_tipo="Crédito"
    )
    assert a is not None and a.balanceado and not a.completo
    assert a.faltan == ["Crédito"]
    assert a.lineas[1].cuenta is None


def test_pago_bruto_neto_y_retenciones() -> None:
    a = asiento_movimiento(
        VINC,
        tipo=Tipo.PAGO,
        importe=D("950.00"),  # neto que salió del banco
        banco=BANCO,
        etiqueta_tipo="Pago a proveedor",
        bruto=D("1000.00"),
        retenciones=[
            Retencion("r1", "PRUEBA-IIBB", D("50.00")),
            Retencion("r2", "PRUEBA-Sin vínculo", D("0.00")),  # en cero: no va
        ],
    )
    assert a is not None and a.completo
    assert _cuentas(a) == [
        ("PRUEBA-2.1", D("1000.00"), D("0.00")),
        ("PRUEBA-1.1.1.02", D("0.00"), D("950.00")),
        ("PRUEBA-2.2", D("0.00"), D("50.00")),
    ]


def test_pago_con_retencion_sin_vincular() -> None:
    a = asiento_movimiento(
        VINC,
        tipo=Tipo.PAGO,
        importe=D("90"),
        banco=BANCO,
        etiqueta_tipo="Pago a proveedor",
        bruto=D("100"),
        retenciones=[Retencion("r9", "PRUEBA-Ganancias", D("10"))],
    )
    assert a is not None and a.balanceado and a.faltan == ["Retención PRUEBA-Ganancias"]


def test_transferencia_sale_una_sola_vez() -> None:
    salida = asiento_movimiento(
        VINC,
        tipo=Tipo.TRANSFERENCIA_SALIDA,
        importe=D("300"),
        banco=BANCO,
        etiqueta_tipo="Transferencia",
        otro_banco=OTRO,
    )
    assert salida is not None and salida.completo
    assert _cuentas(salida) == [
        ("PRUEBA-1.1.1.03", D("300"), D("0.00")),
        ("PRUEBA-1.1.1.02", D("0.00"), D("300")),
    ]
    entrada = asiento_movimiento(
        VINC,
        tipo=Tipo.TRANSFERENCIA_ENTRADA,
        importe=D("300"),
        banco=OTRO,
        etiqueta_tipo="Transferencia",
        otro_banco=BANCO,
    )
    assert entrada is None
