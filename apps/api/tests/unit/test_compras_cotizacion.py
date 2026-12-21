from __future__ import annotations

import io
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from pypdf import PdfReader

from municipal.modules.compras.domain.cotizacion import (
    Condiciones,
    Respuesta,
    aviso_validez,
    respuesta,
    validar_cierre,
    validar_condiciones,
)
from municipal.modules.compras.domain.pdf_cotizacion import (
    CotizacionPdf,
    RenglonPdf,
    cotizacion_pdf,
)
from municipal.modules.compras.domain.reglas import (
    CompraInvalida,
    armar_cuadro,
    validar_adjudicacion,
)

AHORA = datetime(2026, 12, 22, 12, tzinfo=UTC)
HORA = timedelta(hours=1)


def test_el_plazo_es_futuro_y_razonable() -> None:
    assert validar_cierre(AHORA + HORA, actual=None, ahora=AHORA, hay_cerrados=False)
    for malo in (AHORA, AHORA - HORA, AHORA + timedelta(days=366)):
        with pytest.raises(CompraInvalida):
            validar_cierre(malo, actual=None, ahora=AHORA, hay_cerrados=False)


def test_con_precios_cerrados_el_plazo_solo_se_extiende() -> None:
    actual = AHORA + 5 * HORA
    # Sin precios cerrados se puede acortar.
    assert validar_cierre(AHORA + HORA, actual=actual, ahora=AHORA, hay_cerrados=False)
    with pytest.raises(CompraInvalida, match="no acortar"):
        validar_cierre(AHORA + HORA, actual=actual, ahora=AHORA, hay_cerrados=True)
    assert validar_cierre(actual + HORA, actual=actual, ahora=AHORA, hay_cerrados=True)
    # Vencido con precios ya a la vista, no se reabre; sin precios, sí.
    with pytest.raises(CompraInvalida, match="no se puede volver a abrir"):
        validar_cierre(AHORA + HORA, actual=AHORA - HORA, ahora=AHORA, hay_cerrados=True)
    assert validar_cierre(AHORA + HORA, actual=AHORA - HORA, ahora=AHORA, hay_cerrados=False)


def test_respuesta_de_cada_invitado() -> None:
    assert respuesta(hay_presupuesto=False, no_cotiza=False, abierta=True) == Respuesta.ESPERANDO
    assert (
        respuesta(hay_presupuesto=False, no_cotiza=False, abierta=False) == Respuesta.SIN_RESPUESTA
    )
    assert respuesta(hay_presupuesto=False, no_cotiza=True, abierta=False) == Respuesta.NO_COTIZA
    assert respuesta(hay_presupuesto=True, no_cotiza=True, abierta=True) == Respuesta.COTIZO


def test_condiciones_y_validez() -> None:
    hoy = date(2026, 12, 22)
    c = validar_condiciones(Condiciones(hoy, "  10   días ", "30 días"), hoy)
    assert c == Condiciones(hoy, "10 días", "30 días")
    with pytest.raises(CompraInvalida, match="validez"):
        validar_condiciones(Condiciones(hoy - timedelta(days=1)), hoy)
    with pytest.raises(CompraInvalida, match="forma de pago"):
        validar_condiciones(Condiciones(None, "", "x" * 201), hoy)
    assert aviso_validez(hoy, hoy) is None and aviso_validez(None, hoy) is None
    assert aviso_validez(date(2026, 12, 21), hoy) == "El presupuesto venció el 21/12/2026."


def test_renglon_desierto() -> None:
    a, b, p = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    precios = {(p, a): Decimal("10")}
    cuadro = armar_cuadro([(a, Decimal(1)), (b, Decimal(1))], [p], precios)
    assert [e.item_id for e in validar_adjudicacion(cuadro, {}, precios, {b})] == [a]
    with pytest.raises(CompraInvalida, match="nadie cotizó"):
        validar_adjudicacion(cuadro, {}, precios, {a, b})  # el primero tiene precio
    vacio = armar_cuadro([(b, Decimal(1))], [p], {})
    with pytest.raises(CompraInvalida, match="no hay qué adjudicar"):
        validar_adjudicacion(vacio, {}, {}, {b})


def test_pdf_del_pedido_de_cotizacion() -> None:
    contenido = cotizacion_pdf(
        CotizacionPdf(
            organismo="Municipalidad de PRUEBA",
            oficina="PRUEBA Compras",
            numero="7/2026",
            expediente="1-ZZZ-2026",
            fecha=date(2026, 12, 22),
            cierre=datetime(2026, 12, 30, 12, 30),
            proveedor="PRUEBA Ñandú SRL",
            lugar_entrega="Depósito ficticio",
            fecha_necesaria=date(2027, 1, 15),
            condiciones="Entregar «cerrado» — sin abrir…",
            renglones=tuple(
                RenglonPdf(n, f"Artículo ficticio {n} " + "largo " * 12, "2,5", "Kilogramo")
                for n in range(1, 61)
            ),
        )
    )
    paginas = PdfReader(io.BytesIO(contenido)).pages
    texto = " ".join(" ".join(p.extract_text() for p in paginas).split())
    assert len(paginas) > 1
    for dato in (
        "Pedido de cotización n.º 7/2026",
        "PRUEBA Ñandú SRL",
        "hasta el 30/12/2026 a las 12:30",
        "Artículo ficticio 60",
        "Firma, aclaración",
    ):
        assert dato in texto
