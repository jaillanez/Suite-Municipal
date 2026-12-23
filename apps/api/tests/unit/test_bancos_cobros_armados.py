"""Cobros del libro armados con varios depósitos y anulaciones dentro del libro."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from municipal.modules.bancos.domain.anulaciones import Asiento, aparear_anulaciones, es_anulacion
from municipal.modules.bancos.domain.cobros_armados import (
    Cobro,
    Deposito,
    armar_cobros,
    margen_del_libro,
)

D = Decimal
CREDITO = date(2026, 1, 9)
DEBITO = CREDITO - timedelta(days=28)


def test_margen_solo_si_el_importe_viene_recortado() -> None:
    assert D("0.06") <= margen_del_libro(D("1944461.20")) <= D("0.15")
    assert margen_del_libro(D("1944461.26")) == 0  # trae los centavos: tiene que dar justo
    assert margen_del_libro(D("999999.20")) == 0
    assert margen_del_libro(D("18154230.00")) <= D("2.00")
    assert margen_del_libro(D("18154230.50")) == 0


def test_un_cobro_con_su_credito_y_el_debito_de_un_mes_antes() -> None:
    depositos = [
        Deposito("credito", CREDITO, D("551231.47")),
        Deposito("debito", DEBITO, D("1372347.99")),
        Deposito("debin", DEBITO, D("20881.80")),
        Deposito("otro", DEBITO, D("333.33")),
        Deposito("ajeno", CREDITO - timedelta(days=10), D("1393229.79")),
    ]
    cobro = Cobro("m", CREDITO + timedelta(days=3), D("1944461.20"))
    (a,) = armar_cobros(depositos, [cobro])
    assert a.depositos == ("debito", "debin", "credito")
    assert a.diferencia == D("-0.06")
    # Cargado dos veces: se arma el primero y el segundo queda suelto.
    repetido = Cobro("m2", cobro.fecha, cobro.importe)
    assert [x.cobro for x in armar_cobros(depositos, [cobro, repetido])] == ["m"]
    # Sin el extracto anterior no se puede saber.
    assert armar_cobros(depositos[:1], [cobro]) == []


def test_si_hay_dos_maneras_no_se_propone() -> None:
    depositos = [
        Deposito("c", CREDITO, D("100.00")),
        Deposito("d1", DEBITO, D("50.00")),
        Deposito("d2", DEBITO + timedelta(days=1), D("50.00")),
    ]
    assert armar_cobros(depositos, [Cobro("m", CREDITO, D("150.00"))]) == []


def test_lo_ya_armado_aclara_lo_dudoso() -> None:
    depositos = [
        Deposito("c", CREDITO, D("100.00")),
        Deposito("c2", CREDITO, D("70.00")),
        Deposito("d1", DEBITO, D("50.00")),
        Deposito("d2", DEBITO + timedelta(days=1), D("50.00")),
        Deposito("d3", DEBITO + timedelta(days=1), D("7.00")),
    ]
    cobros = [Cobro("m", CREDITO, D("150.00")), Cobro("n", CREDITO, D("127.00"))]
    # «n» usa c2 + d2 + d3: después, a «m» solo le queda d1.
    armados = {a.cobro: set(a.depositos) for a in armar_cobros(depositos, cobros)}
    assert armados == {"n": {"c2", "d2", "d3"}, "m": {"c", "d1"}}


def _a(id_: str, importe: str, concepto: str, comprobante: str = "", dia: int = 12) -> Asiento:
    return Asiento(id_, date(2026, 1, dia), D(importe), concepto, comprobante)


def test_reconoce_la_anulacion() -> None:
    assert es_anulacion("DEBITOS VARIOS · Anul.Transferencia a Cta. · Exp. 99992025")
    assert es_anulacion("Anulación de cheque")
    assert es_anulacion("DEBITOS VARIOS · Anul. · Exp. 1")
    assert not es_anulacion("Transferencia a Cta. · MANUEL PRUEBA")


def test_anulacion_por_importe_expediente_y_comprobante() -> None:
    movs = [
        _a("p1", "-500", "Transferencia a Cta. · PRUEBA UNO · Exp. 1112025", "218"),
        _a("p2", "-500", "Transferencia a Cta. · PRUEBA DOS · Exp. 1112025", "1490"),
        _a("p3", "-500", "Transferencia a Cta. · PRUEBA TRES · Exp. 2222025", "1490"),
        _a("x", "500", "DEBITOS VARIOS · Anul.Transferencia a Cta. · Exp. 1112025", "1490"),
        _a("ch1", "-90", "Cheque Emitido · PRUEBA · Exp. 3332025", "10049683181"),
        _a("ch2", "-90", "Cheque Emitido · PRUEBA · Exp. 3332025", "20049683182"),
        _a("y", "90", "DEBITOS VARIOS · Anul.Cheque Emitido · Exp. 3332025", "100049683181"),
    ]
    assert set(aparear_anulaciones(movs)) == {("p2", "x"), ("ch1", "y")}


def test_anulacion_dudosa_no_se_propone() -> None:
    anulacion = _a("x", "500", "Anul.Transferencia a Cta. · Exp. 1112025", "9")
    uno = _a("p1", "-500", "Transferencia a Cta. · PRUEBA UNO · Exp. 1112025", "218")
    dos = _a("p2", "-500", "Transferencia a Cta. · PRUEBA DOS · Exp. 1112025", "219")
    assert aparear_anulaciones([uno, dos, anulacion]) == []
    assert aparear_anulaciones([uno, anulacion]) == [("p1", "x")]  # uno solo: no hay duda
    otro_importe = _a("p4", "-500.01", "Transferencia a Cta. · PRUEBA · Exp. 1112025", "9")
    sin_expediente = _a("z", "500", "CREDITOS VARIOS · ANUL. COMPROB. 1")
    assert aparear_anulaciones([otro_importe, anulacion, sin_expediente]) == []
