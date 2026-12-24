"""Informes del sistema actual de Rentas, con la forma de los reales y datos ficticios."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.informes import TipoInforme, leer_informe

DIA = "46297"  # 02/10/2026 como lo guarda Excel


def fila(**celdas: str) -> list[str]:
    """fila(c0="a", c5="b"): el resto, vacío (las celdas combinadas del informe real)."""
    puestas = {int(k[1:]): v for k, v in celdas.items()}
    return [puestas.get(i, "") for i in range(max(puestas) + 1)]


def padron() -> list[list[str]]:
    titulos = (
        "NOMENCLATURA||NOMBRE_RAZON_SOCIAL|||CALLE|||NRO|ORIEN|PISO|DPTO|MZNA|CASA|MBLK|LOTE|BARRIO"
        "|FECHAALTA|FECHABAJA|TIPO PARCELA"
    )

    def inmueble(nom: str, titular: str, casa: str) -> list[str]:
        return fila(
            c0=nom, c2=titular, c5="CALLE FICTICIA", c8="1234", c9="Oeste", c12="A", c13=casa,
            c16="PRUEBA", c17="36892", c19="EDIFICADO",
        )  # fmt: skip

    return [
        [],
        ["MUNICIPALIDAD DE PRUEBA"],
        fila(c15="Fecha de Impresión", c16=DIA),
        ["Barrio: PRUEBA"],
        titulos.split("|"),
        inmueble("990000000001", "PRUEBA  VECINO UNO", "2"),
        inmueble("990000000002", "PRUEBA VECINO DOS Y OTRO", "3"),
        inmueble("99000", "PRUEBA MAL", "4"),
        fila(c18="215"),
    ]


def cuenta() -> list[list[str]]:
    titulos = (
        "año cuota|importe|bonif|fecha vto|fecha pago|Inclu PP|Plan Pago|fecha pago PP|nro ejec"
    )
    return [
        fila(c6="Contribución por servicios sobre inmuebles"),
        fila(c0="Nomenclatura:", c3="990000000001"),
        fila(c0="Nombre:", c3="PRUEBA VECINO UNO"),
        fila(c0="Domicilio:", c3="CALLE FICTICIA  1234  Oeste"),
        [*titulos.split("|"), "Observaciones"],
        [],
        fila(
            c0="202611",
            c1="8250",
            c3="1650",
            c4="10/11/2026",
            c5="9/4/2026",
            c6="0",
            c7="0",
            c9="0",
        ),
        [],
        fila(c0="202612", c1="8250.50", c3="0", c4="10/12/2026", c6="1", c7="107001"),
        fila(c8="Vista Completa  -", c9="Página -1 de 1"),
    ]


def planes() -> list[list[str]]:
    def plan(numero: str, impagas: str, dni: str, nom: str = "990000000001") -> list[str]:
        return fila(
            c0=nom, c1="PRUEBA VECINO UNO", c4=numero, c5="CALLE FICTICIA 1234 Oeste - PRUEBA",
            c7="46235", c8="11", c9=impagas, c10="PRUEBA SUSCRIPTORA", c11=dni, c12="2640000000",
            c13="PRUEBA@EJEMPLO.TEST",
        )  # fmt: skip

    return [
        fila(c12=DIA),
        ["Planes de pagos emitidos entre el 1/8/2026 y el 2/10/2026"],
        fila(c8="Cuotas Impagas"),
        fila(
            c0="Nomenclatura", c1="Titular", c4="Nº Plan Pago", c5="Domicilio", c7="Fecha Emision",
            c8="Cuotas", c9="Suscribiente", c11="DNI", c12="Telefono", c13="Mail",
        ),
        plan("107001", "2", "00000001"),
        plan("107002", "0", "1", "990000000009"),
        plan("107002", "1", "1"),  # repetido
        plan("107003", "12", "1"),  # más impagas que cuotas
        fila(c13="Página -1 de 1"),
    ]  # fmt: skip


def test_padron() -> None:
    x = leer_informe(padron())
    assert (x.tipo, x.fecha, x.detalle) == (TipoInforme.PADRON, date(2026, 10, 2), "Barrio: PRUEBA")
    assert (x.cantidad, x.sin_leer) == (2, 1)
    uno = x.inmuebles[0]
    assert uno.titular == "PRUEBA VECINO UNO"
    assert uno.domicilio == "CALLE FICTICIA 1234 Oeste, mza. A, casa 2"
    assert (uno.alta, uno.baja, uno.parcela) == (date(2001, 1, 1), None, "EDIFICADO")


@pytest.mark.parametrize("alineados", [False, True])
def test_cuenta_corriente(alineados: bool) -> None:
    filas = cuenta()
    if alineados:  # los datos justo debajo de su título
        filas = [f[:2] + f[3:] if f and f[0].isdigit() else f for f in filas]
    x = leer_informe(filas)
    assert (x.tipo, x.fecha, x.detalle) == (TipoInforme.CUENTA, None, "Nomenclatura 990000000001")
    assert x.inmuebles[0].domicilio == "CALLE FICTICIA 1234 Oeste"
    paga, impaga = x.cuotas
    assert (paga.anio, paga.cuota, paga.importe) == (2026, 11, Decimal("8250"))
    assert paga.bonificacion == Decimal("1650")
    assert (paga.vence_el, paga.pagada_el) == (date(2026, 11, 10), date(2026, 4, 9))
    assert (paga.plan, impaga.plan, impaga.pagada_el) == ("", "107001", None)


def test_planes() -> None:
    x = leer_informe(planes())
    assert (x.tipo, x.fecha) == (TipoInforme.PLANES, date(2026, 10, 2))
    assert x.detalle.startswith("Planes de pagos emitidos")
    assert (x.cantidad, x.sin_leer) == (2, 2)
    uno, dos = x.planes
    assert (uno.numero, uno.cuotas, uno.impagas) == (107001, 11, 2)
    assert (uno.suscriptor, uno.documento) == ("PRUEBA SUSCRIPTORA", "00000001")
    assert (dos.documento, dos.emitido_el) == ("", date(2026, 8, 1))  # «1» no es un DNI


def test_lo_que_no_es_un_informe() -> None:
    sin_nomenclatura = [f for f in cuenta() if "Nomenclatura:" not in f]
    for malo in ([["Fecha", "Importe"], ["1", "2"]], [], padron()[:5], sin_nomenclatura):
        with pytest.raises(RentasInvalida):
            leer_informe(malo)
