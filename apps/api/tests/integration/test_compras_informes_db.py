"""Informes de compras contra PostgreSQL real, con los datos ficticios de `test_gasto_db`: una
compra de 50 kg a $ 1.000 que se entrega en dos veces y se paga la primera."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from municipal.modules.bancos.domain.planilla import leer_xlsx
from tests.integration.test_gasto_db import (
    ANIO,
    API,
    COMPRAS,
    HOY,
    _admin,
    _autorizado,
    _de,
    _factura,
    _ordenar,
    _pase,
    _pedido_adjudicado,
    _remito,
    _sql,
    cliente,  # noqa: F401 (fixture)
)
from tests.integration.test_orden_compra_db import TES, _orden_de, _pagar

INF = f"{COMPRAS}/informes"


def _de_prueba(c: TestClient, proveedor: str, quien: str = "compras") -> dict[str, Any]:
    r = c.get(f"{INF}/gasto?proveedor={proveedor}", headers=_de(quien))
    assert r.status_code == 200, r.text
    d: dict[str, Any] = r.json()
    return d


def test_informes_de_una_compra_pagada_en_parte(cliente: TestClient) -> None:  # noqa: F811
    activas = _sql(
        [
            (
                "UPDATE tesoreria.tipo_retencion SET activa = false "
                "WHERE activa AND nombre NOT LIKE 'PRUEBA-%' RETURNING id",
                {},
            )
        ]
    )[0]
    try:
        _informes(cliente)
    finally:
        _sql(
            [
                ("UPDATE tesoreria.tipo_retencion SET activa = true WHERE id = :i", {"i": f[0]})
                for f in activas
            ]
        )


def _informes(c: TestClient) -> None:
    exp_id, pedido, estado = _autorizado(c)
    url = f"{API}/pedidos/{pedido}"
    prov = estado["ejecucion"]["proveedores"][0]["proveedor_id"]
    r = c.post(
        f"{TES}/cuentas",
        json={"banco": "PRUEBA-Banco San Juan", "numero": "617301/3", "denominacion": "Rentas"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text
    cuenta = r.json()["id"]

    # La fecha límite no puede ser pasada ni ir con un servicio mensual.
    ayer = (HOY - timedelta(days=1)).isoformat()
    for cuerpo in (
        {"entregar_antes": ayer},
        {
            "entregar_antes": HOY.isoformat(),
            "modalidad": "mensual",
            "meses": 5,
            "primer_vencimiento": HOY.isoformat(),
        },
    ):
        r = c.post(
            f"{url}/ordenes-compra",
            json={"proveedor_id": prov, "fojas": 1, **cuerpo},
            headers=_de("compras"),
        )
        assert r.status_code == 422, r.text
    orden = _ordenar(c, url, prov, entregar_antes=HOY.isoformat())
    assert orden["entregar_antes"] == HOY.isoformat()

    # Primera entrega: 20 bien y 5 rechazados; facturada y pagada.
    _pase(c, exp_id, "compras", "suministro")
    orden = _orden_de(
        c.post(
            f"{url}/remitos",
            json=_remito(orden, "0001-1", "20", rechazada="5", motivo_rechazo="Bolsas rotas"),
            headers=_de("suministro"),
        )
    )
    _pase(c, exp_id, "suministro", "compras")
    r = c.post(
        f"{url}/facturas", json=_factura(orden, 99906001, "20", "20000"), headers=_de("compras")
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "compras", "conta")
    r = c.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 200, r.text
    _pagar(c, exp_id, pedido, cuenta, 1)

    # --- Gasto ---
    g = _de_prueba(c, prov)
    esperado = {"ordenado": "50000.00", "facturado": "20000.00", "pagado": "20000.00"}
    assert g["total"] == {"clave": "", "nombre": "Total", "compras": 1, **esperado}
    assert [x["nombre"] for x in g["por_proveedor"]] == ["PRUEBA-Gasto Proveedor"]
    assert [x["nombre"] for x in g["por_rubro"]] == ["Sin rubro"]
    assert [x["nombre"] for x in g["por_oficina"]] == ["PRUEBA-Pide"]
    assert [x["clave"] for x in g["por_mes"]] == [f"{HOY:%Y-%m}"]
    assert (g["desde"], g["hasta"]) == (f"{ANIO}-01-01", HOY.isoformat())
    r = c.get(f"{INF}/gasto?proveedor={prov}&hasta={ayer}&desde={ayer}", headers=_de("compras"))
    assert r.json()["total"]["compras"] == 0
    r = c.get(f"{INF}/gasto?desde={HOY}&hasta={ayer}", headers=_de("compras"))
    assert r.status_code == 422
    r = c.get(f"{INF}/gasto/excel?proveedor={prov}", headers=_de("compras"))
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('.xlsx"')
    filas = leer_xlsx(r.content)
    assert ["PRUEBA-Gasto Proveedor", "1.00", "50000.00", "20000.00", "20000.00"] in filas

    # De una orden cerrada con menos de lo pedido cuenta lo entregado.
    def cerrada(si: bool) -> None:
        _sql(
            [
                (
                    "UPDATE gasto.orden_compra SET cerrada = :s WHERE id = :o",
                    {"s": si, "o": orden["id"]},
                )
            ]
        )

    cerrada(True)
    assert _de_prueba(c, prov)["total"]["ordenado"] == "20000.00"
    cerrada(False)

    # --- Ficha del proveedor ---
    ficha = f"{INF}/proveedores/{prov}"
    f = c.get(ficha, headers=_de("compras")).json()
    assert f["adjudicado"] == "50000.00" and len(f["ganadas"]) == 1
    ganada = f["ganadas"][0]
    assert ganada["articulos"] == ["Azúcar"] and ganada["cumplimiento"] == "pendiente"
    assert ganada["completa_el"] is None
    rechazo = f["rechazos"][0]
    assert (rechazo["cantidad"], rechazo["motivo"]) == ("5.000", "Bolsas rotas")
    _pase(c, exp_id, "tesoreria", "suministro")
    r = c.post(f"{url}/remitos", json=_remito(orden, "0001-2", "30"), headers=_de("suministro"))
    assert r.status_code == 200, r.text
    ganada = c.get(ficha, headers=_de("compras")).json()["ganadas"][0]
    assert ganada["cumplimiento"] == "a_tiempo" and ganada["completa_el"] == HOY.isoformat()
    _sql(
        [
            (
                "UPDATE gasto.orden_compra SET entregar_antes = :f WHERE id = :o",
                {"f": HOY - timedelta(days=3), "o": orden["id"]},
            )
        ]
    )
    f = c.get(ficha, headers=_de("compras")).json()
    assert (f["ganadas"][0]["cumplimiento"], f["ganadas"][0]["atraso"]) == ("tarde", 3)
    assert {x["cumplimiento"]: x["cantidad"] for x in f["entregas"]}["tarde"] == 1
    assert c.get(f"{INF}/proveedores/{pedido}", headers=_de("compras")).status_code == 404

    # --- Demoras ---
    _sql(
        [
            (
                "UPDATE compras.pedido SET confirmado_en = confirmado_en - interval '6 days' "
                "WHERE id = :p",
                {"p": pedido},
            )
        ]
    )
    d = c.get(f"{INF}/demoras?oficina=PRBA", headers=_de("compras")).json()
    assert d["compras"] == 1 and d["total"] == {"cantidad": 1, "promedio": "6.0", "maximo": 6}
    pasos = {p["paso"]: p for p in d["pasos"]}
    assert len(pasos) == 12 and all(p["demora"]["cantidad"] == 1 for p in pasos.values())
    assert pasos["adjudicado"]["peor"] == {
        "pedido_id": pedido,
        "pedido": ganada["pedido"],
        "dias": 6,
    }
    assert pasos["preventiva"]["demora"]["maximo"] == 0
    assert pasos["preventiva"]["oficina"] == "CONT"

    # --- Último precio pagado, desde otra compra del mismo artículo ---
    _, otro = _pedido_adjudicado(c, 99972)
    precios = f"{COMPRAS}/pedidos/{otro}/ultimos-precios"
    u = c.get(precios, headers=_de("compras")).json()
    assert u["aviso_suba_pct"] == 20 and len(u["precios"]) == 1
    p = u["precios"][0]
    assert (p["precio"], p["fecha"], p["pedido_id"]) == ("1000.0000", HOY.isoformat(), pedido)
    assert (p["cambios"][0]["variacion_pct"], p["cambios"][0]["alto"]) == ("0.0", False)
    _sql(
        [
            (
                "UPDATE compras.precio SET precio_unitario = 1300 WHERE presupuesto_id IN "
                "(SELECT id FROM compras.presupuesto WHERE pedido_id = :p)",
                {"p": otro},
            ),
            (
                "UPDATE compras.pedido_item SET descripcion = 'AZUCAR.' WHERE pedido_id = :p",
                {"p": otro},
            ),
        ]
    )
    p = c.get(precios, headers=_de("compras")).json()["precios"][0]
    assert (p["cambios"][0]["variacion_pct"], p["cambios"][0]["alto"]) == ("30.0", True)
    # Con otra unidad no se compara, y sin pago no hay antecedente.
    _sql([("UPDATE compras.pedido_item SET unidad = 'Bolsa' WHERE pedido_id = :p", {"p": otro})])
    assert c.get(precios, headers=_de("compras")).json()["precios"] == []
    # Hacienda no tuvo ese expediente.
    assert c.get(precios, headers=_de("hacienda")).status_code == 404

    # --- Cada uno ve lo suyo: reservado, el administrador deja de contarlo ---
    r = c.get(f"{INF}/gasto?proveedor={prov}", headers=_admin())
    assert r.json()["total"]["pagado"] == "20000.00"
    _sql([("UPDATE expedientes.expediente SET reservado = true WHERE id = :e", {"e": exp_id})])
    r = c.get(f"{INF}/gasto?proveedor={prov}", headers=_admin())
    assert r.json()["total"]["compras"] == 0
    r = c.get(f"{INF}/proveedores/{prov}", headers=_admin())
    assert [x["pedido_id"] for x in r.json()["ganadas"]] == [otro]
    assert _de_prueba(c, prov)["total"]["pagado"] == "20000.00"


def test_sin_oficina_no_hay_informes(cliente: TestClient) -> None:  # noqa: F811
    ajeno = _de("ajeno")
    for ruta in ("gasto", "gasto/excel", "demoras"):
        assert cliente.get(f"{INF}/{ruta}", headers=ajeno).status_code == 403


def test_porcentaje_del_aviso_configurable(cliente: TestClient) -> None:  # noqa: F811
    a = cliente.get(f"{COMPRAS}/acceso", headers=_admin()).json()
    base = {"oficina_compras": a["oficina_compras"], "max_presupuestos": a["max_presupuestos"]}
    url = f"{COMPRAS}/configuracion"
    try:
        r = cliente.put(url, json={**base, "aviso_suba_pct": 35}, headers=_admin())
        assert r.json()["aviso_suba_pct"] == 35
        # Sin mandarlo no cambia; null lo apaga.
        assert cliente.put(url, json=base, headers=_admin()).json()["aviso_suba_pct"] == 35
        r = cliente.put(url, json={**base, "aviso_suba_pct": None}, headers=_admin())
        assert r.json()["aviso_suba_pct"] is None
        r = cliente.put(url, json={**base, "aviso_suba_pct": 0}, headers=_admin())
        assert r.status_code == 422
    finally:
        cliente.put(url, json={**base, "aviso_suba_pct": a["aviso_suba_pct"]}, headers=_admin())
