from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from municipal.modules.compras.domain.reglas import (
    CompraInvalida,
    armar_cuadro,
    importe_linea,
    leer_cantidad,
    leer_precio,
    total_por_proveedor,
    validar_adjudicacion,
    validar_articulo,
    validar_item,
)

D = Decimal


def test_cantidad_y_precio() -> None:
    assert leer_cantidad("2,5") == D("2.500")
    assert leer_cantidad("1.000") == D("1000.000")  # punto de miles, como se escribe acá
    assert leer_precio("38.532,2") == D("38532.2000")
    assert leer_precio("1772.5") == D("1772.5000")
    assert leer_cantidad("50") == D("50.000")
    assert leer_precio("1.772,0000") == D("1772.0000")
    assert leer_precio("10145.4596") == D("10145.4596")
    for malo in ("0", "-3", "abc", "1,23456"):
        with pytest.raises(CompraInvalida):
            leer_precio(malo)
    with pytest.raises(CompraInvalida):
        leer_cantidad("0,0001")


def test_importe_linea_redondea_al_centavo() -> None:
    # 9 potes × $ 38.532,2000 = $ 346.789,80
    assert importe_linea(D("9"), D("38532.2000")) == D("346789.80")
    assert importe_linea(D("3"), D("0.3333")) == D("1.00")
    assert importe_linea(D("1"), D("0.005")) == D("0.01")  # mitad hacia arriba


def test_articulo_e_item() -> None:
    a = validar_articulo(" 16047 ", "Azúcar  de 1 kg", "Kilogramo")
    assert (a.codigo, a.descripcion) == ("16047", "Azúcar de 1 kg")
    assert validar_articulo("ab-1", "Harina 000", "Kilogramo").codigo == "AB-1"
    with pytest.raises(CompraInvalida):
        validar_articulo("con espacio", "Harina", "Kilogramo")
    i = validar_item("Dulce de leche repostero", "9", "Pote de 10 kg")
    assert i.cantidad == D("9.000")
    with pytest.raises(CompraInvalida):
        validar_item("x", "1", "Unidad")


def _ids(n: int) -> list[uuid.UUID]:
    return [uuid.uuid4() for _ in range(n)]


def test_cuadro_menor_precio_por_item_y_totales() -> None:
    azucar, harina, huevos = _ids(3)
    p1, p2, p3 = _ids(3)
    items = [(azucar, D("50")), (harina, D("50")), (huevos, D("70"))]
    precios = {
        (p1, azucar): D("1772"),
        (p2, azucar): D("1800"),
        (p1, harina): D("1725"),
        (p2, harina): D("1800"),
        (p1, huevos): D("7450"),
        (p2, huevos): D("8000"),
        (p3, huevos): D("7450"),  # empate
    }
    c = armar_cuadro(items, [p1, p2, p3], precios)
    assert c.lineas[azucar].menor_precio == D("1772")
    assert c.lineas[azucar].importe_menor == D("88600.00")
    assert c.lineas[huevos].con_menor_precio == (p1, p3)
    assert c.total_menor_precio == D("88600.00") + D("86250.00") + D("521500.00")
    assert c.total_por_presupuesto[p3] == D("521500.00")
    assert c.sin_cotizar == ()


def test_adjudicacion_por_item() -> None:
    a, b = _ids(2)
    p1, p2 = _ids(2)
    precios = {(p1, a): D("10"), (p2, a): D("12"), (p2, b): D("5")}
    c = armar_cuadro([(a, D("2")), (b, D("3"))], [p1, p2], precios)
    # Sin elegir nada: va al menor precio de cada ítem.
    elegidas = validar_adjudicacion(c, {}, precios)
    assert {(e.item_id, e.presupuesto_id) for e in elegidas} == {(a, p1), (b, p2)}
    totales = total_por_proveedor(elegidas, {a: D("2"), b: D("3")}, precios)
    assert totales == {p1: D("20.00"), p2: D("15.00")}
    # Elegir otro que no es el menor exige el motivo.
    with pytest.raises(CompraInvalida, match="menor precio"):
        validar_adjudicacion(c, {a: (p2, "")}, precios)
    con_motivo = validar_adjudicacion(c, {a: (p2, "Entrega inmediata en la escuela")}, precios)
    assert [e.motivo for e in con_motivo if e.item_id == a] == ["Entrega inmediata en la escuela"]
    # No se puede elegir un presupuesto que no cotizó el ítem.
    with pytest.raises(CompraInvalida, match="no cotizó"):
        validar_adjudicacion(c, {b: (p1, "Motivo suficientemente largo")}, precios)


def test_no_se_adjudica_con_items_sin_cotizar() -> None:
    a, b = _ids(2)
    (p1,) = _ids(1)
    precios = {(p1, a): D("10")}
    c = armar_cuadro([(a, D("1")), (b, D("1"))], [p1], precios)
    assert c.sin_cotizar == (b,)
    with pytest.raises(CompraInvalida, match="ningún presupuesto"):
        validar_adjudicacion(c, {}, precios)
