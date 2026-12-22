"""Canales de recaudación: reconocer el canal en el extracto y armar el asiento por el bruto.

Los conceptos copian cómo los escribe el Banco San Juan (cuenta 640, 2026); nombres, CUIT e
importes son **ficticios**.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from municipal.modules.bancos.domain.asientos import (
    CuentaContable,
    asiento_recaudacion,
    clave_banco,
    clave_canal,
    clave_comision,
)
from municipal.modules.bancos.domain.recaudacion import (
    Acredita,
    Canal,
    Clase,
    RenglonBanco,
    aparear_por_porcentaje,
    canal_del_concepto,
    clasificar,
    coincide_comision,
    comision_esperada,
    leer_bruto,
    leer_frases,
    leer_porcentaje,
    validar_nombre,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo, transferencia_propia

D = Decimal
CUIT = "30000000007"  # ficticio
PLUS = Canal("plus", "Plus Pago", ("CR BOTON PAGO",), ("COMICION BOTON DE PAGO",))
RENTAS = Canal("rentas", "Rentas", ("FV ACR RECAUD",), ("FV COM CONVENIO RECAUDAC",))
LINK = Canal("link", "Red Link", ("PAGO PAS RED LINK",), (), Acredita.NETO)
FACIL = Canal("facil", "Pago Fácil", ("SERVICIO ELECTRONICO",), (), Acredita.NETO)
TRANSF = Canal("transf", "Transferencias", ("CR POR DEBIN", "CR TRANS INM HOME BANKING"))
CANALES = [PLUS, RENTAS, LINK, FACIL, TRANSF]
DIA = date(2026, 11, 27)


def _r(clave: str, concepto: str, importe: str, dia: date = DIA) -> RenglonBanco:
    return RenglonBanco(clave, dia, concepto, D(importe))


def test_reconoce_cada_canal_como_lo_escribe_el_banco() -> None:
    renglones = [
        _r("1", "CR BOTON PAGO DE ASJ A EN", "457504.64"),
        _r("2", "DB COMICION BOTON DE PAGO", "-3808.88"),
        _r("3", "I.V.A.", "-799.86"),
        _r("4", "FV ACR RECAUD SAM", "166649.60"),
        _r("5", "FV COM CONVENIO RECAUDAC", "-6666.00"),
        _r("6", "I.V.A.", "-1399.86"),
        _r("7", "CR PAGO PAS RED LINK", "543149.50"),
        _r("8", "CR INTERBANKING PROVEEDOR · SERVICIO ELECTRONICO DE PAGO SA", "281261.07"),
        _r("9", "CR TRANS INM HOME BANKING · PRUEBA VECINA 27000000001", "9000.00"),
        _r("10", "CR POR DEBIN · VAR-PRUEBA MUNICIPALIDAD " + CUIT, "0.99"),
        _r("11", "DB TR BEE PROPIO HON/FACT · VAR-PRUEBA PROVEEDOR SA", "-1200.00"),
        _r("12", "I.V.A.", "-2.10"),  # sin comisión antes: no es de ningún canal
    ]
    clases = clasificar(renglones, CANALES, lambda c: transferencia_propia(c, CUIT))
    assert {k: (v.canal.nombre, v.clase) for k, v in clases.items()} == {
        "1": ("Plus Pago", Clase.RECAUDACION),
        "2": ("Plus Pago", Clase.COMISION),
        "3": ("Plus Pago", Clase.COMISION),  # el IVA de la comisión que lo precede
        "4": ("Rentas", Clase.RECAUDACION),
        "5": ("Rentas", Clase.COMISION),
        "6": ("Rentas", Clase.COMISION),
        "7": ("Red Link", Clase.RECAUDACION),
        "8": ("Pago Fácil", Clase.RECAUDACION),
        "9": ("Transferencias", Clase.RECAUDACION),
        # 10: transferencia entre cuentas del municipio (lleva su CUIT): no es recaudación.
    }


def test_iva_de_otro_dia_no_se_asigna() -> None:
    renglones = [
        _r("1", "DB COMICION BOTON DE PAGO", "-100.00", date(2026, 11, 26)),
        _r("2", "I.V.A.", "-21.00", date(2026, 11, 27)),
    ]
    clases = clasificar(renglones, CANALES)
    assert list(clases) == ["1"]


def test_frase_por_palabras_enteras_y_sin_tildes() -> None:
    canal = Canal("x", "Pago Fácil", ("Servicio Electrón",))
    assert canal_del_concepto("CR SERVICIO ELECTRON SA", D("1"), [canal]) is not None
    # «GIRE» no tiene que encontrarse dentro de «GIRÉS» ni de otra palabra.
    gire = Canal("g", "Rapipago", ("GIRE",))
    assert canal_del_concepto("CR INTERBANKING · GIRE S A", D("1"), [gire]) is not None
    assert canal_del_concepto("CR INTERBANKING · GIRES SRL", D("1"), [gire]) is None
    # Un débito solo se compara con las frases de comisión.
    assert canal_del_concepto("CR BOTON PAGO", D("-1"), [PLUS]) is None


def test_validaciones_de_la_configuracion() -> None:
    assert leer_frases("CR BOTON PAGO; cr boton pago\nGIRE", obligatorio=True) == (
        "CR BOTON PAGO",
        "GIRE",
    )
    with pytest.raises(BancoInvalido, match="al menos una frase"):
        leer_frases(" ; ", obligatorio=True)
    with pytest.raises(BancoInvalido, match="muy corta"):
        leer_frases("CR", obligatorio=False)
    with pytest.raises(BancoInvalido, match="nombre del canal"):
        validar_nombre("  ")
    assert leer_bruto("", D("10")) is None
    assert leer_bruto("1.250,50", D("1200")) == D("1250.50")
    with pytest.raises(BancoInvalido, match="no puede ser menor"):
        leer_bruto("100", D("200"))


VINC = {
    clave_banco("640"): CuentaContable("1.1.1", "Banco San Juan 640"),
    clave_canal("link"): CuentaContable("10101010100", "Tasas municipales"),
    clave_comision("link"): CuentaContable("20102", "Comisiones bancarias"),
    clave_canal("plus"): CuentaContable("10101010100", "Tasas municipales"),
    clave_comision("plus"): CuentaContable("20102", "Comisiones bancarias"),
}


def _filas(a: object) -> list[tuple[str | None, D, D]]:
    return [(x.cuenta.codigo if x.cuenta else None, x.debe, x.haber) for x in a.lineas]  # type: ignore[attr-defined]


def test_asiento_siempre_por_el_bruto() -> None:
    # Red Link acredita el neto: con el bruto de la liquidación, la comisión va al Debe.
    a = asiento_recaudacion(
        VINC,
        tipo=Tipo.RECAUDACION,
        importe=D("543149.50"),
        banco=("640", "Banco San Juan n.º 640"),
        canal=("link", "Red Link"),
        bruto=D("550000.00"),
        acredita_neto=True,
    )
    assert _filas(a) == [
        ("1.1.1", D("543149.50"), D("0")),
        ("20102", D("6850.50"), D("0")),
        ("10101010100", D("0"), D("550000.00")),
    ]
    assert a.completo
    # Sin el bruto, no se inventa: el asiento queda incompleto y dice qué falta.
    sin = asiento_recaudacion(
        VINC,
        tipo=Tipo.RECAUDACION,
        importe=D("543149.50"),
        banco=("640", "Banco San Juan n.º 640"),
        canal=("link", "Red Link"),
        bruto=None,
        acredita_neto=True,
    )
    assert not sin.completo and "Falta el bruto" in sin.aviso
    # Plus Pago acredita el total: el crédito ya es el bruto.
    plus = asiento_recaudacion(
        VINC,
        tipo=Tipo.RECAUDACION,
        importe=D("457504.64"),
        banco=("640", "Banco San Juan n.º 640"),
        canal=("plus", "Plus Pago"),
        bruto=None,
        acredita_neto=False,
    )
    assert _filas(plus) == [
        ("1.1.1", D("457504.64"), D("0")),
        ("10101010100", D("0"), D("457504.64")),
    ]
    assert plus.completo


def test_asiento_de_la_comision_debitada() -> None:
    a = asiento_recaudacion(
        VINC,
        tipo=Tipo.COMISION_RECAUDACION,
        importe=D("3808.88"),
        banco=("640", "Banco San Juan n.º 640"),
        canal=("plus", "Plus Pago"),
        bruto=None,
        acredita_neto=False,
    )
    assert _filas(a) == [("20102", D("3808.88"), D("0")), ("1.1.1", D("0"), D("3808.88"))]
    assert a.completo
    # Sin vínculo para la comisión de Red Link... sí lo hay; probamos un canal sin vínculos.
    b = asiento_recaudacion(
        VINC,
        tipo=Tipo.COMISION_RECAUDACION,
        importe=D("1"),
        banco=("640", "Banco San Juan n.º 640"),
        canal=("facil", "Pago Fácil"),
        bruto=None,
        acredita_neto=True,
    )
    assert b.faltan == ["Comisión Pago Fácil"] and not b.completo


def test_iva_con_el_comprobante_de_la_comision_aunque_no_este_debajo() -> None:
    # Como en el extracto real del 02/01: entre la comisión y su IVA el banco puso otro débito.
    renglones = [
        RenglonBanco("1", DIA, "DB COMICION BOTON DE PAGO", D("-11690.29"), "2400970026"),
        RenglonBanco("2", DIA, "DB CTA ALIMENTARIA", D("-15529269.00"), "1103903066"),
        RenglonBanco("3", DIA, "I.V.A.", D("-2454.96"), "2400970026"),
        # Un IVA de otro comprobante, sin comisión al lado, no es de ningún canal.
        RenglonBanco("4", DIA, "I.V.A.", D("-10.00"), "9999999999"),
    ]
    hallados = clasificar(renglones, CANALES)
    assert (hallados["3"].canal, hallados["3"].clase) == (PLUS, Clase.COMISION)
    assert "2" not in hallados and "4" not in hallados


def test_porcentaje_de_la_empresa() -> None:
    assert leer_porcentaje("4,84 %", Acredita.NETO) == Decimal("4.84")
    assert leer_porcentaje("", Acredita.BRUTO) is None
    for malo in ("0", "100", "4,84123", "cuatro", "-2"):
        with pytest.raises(BancoInvalido):
            leer_porcentaje(malo, Acredita.NETO)
    with pytest.raises(BancoInvalido):
        leer_porcentaje("4,84", Acredita.BRUTO)

    p = Decimal("4.84")
    assert comision_esperada(Decimal("10000"), p) == Decimal("484.00")
    assert coincide_comision(Decimal("10000"), Decimal("484.90"), p)  # redondeo cobro por cobro
    assert not coincide_comision(Decimal("10000"), Decimal("485.01"), p)
    assert coincide_comision(Decimal("1000000"), Decimal("48450"), p)  # 0,005 % de lo cobrado
    assert not coincide_comision(Decimal("1000000"), Decimal("48450.01"), p)
    assert not coincide_comision(Decimal("10000"), Decimal("484"), None)
    assert not coincide_comision(Decimal("10000"), Decimal("0"), p)


def test_aparear_por_porcentaje_solo_sin_dudas() -> None:
    d = date(2026, 5, 4)
    p = Decimal("4.84")
    libro = [
        ("a", d + timedelta(days=1), Decimal("10000")),
        ("lejos", d + timedelta(days=11), Decimal("20000")),
        ("b1", d, Decimal("5000")),
        ("b2", d, Decimal("5000")),
    ]
    banco = [
        ("A", d, Decimal("9516")),
        ("LEJOS", d, Decimal("19032")),
        ("B", d, Decimal("4758")),
        ("NADA", d, Decimal("123")),
    ]
    assert aparear_por_porcentaje(banco, libro, p) == [("A", "a")]
