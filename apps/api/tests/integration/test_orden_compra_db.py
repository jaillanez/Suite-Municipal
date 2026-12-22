"""Orden de compra con entregas en partes, contra PostgreSQL real.

Criterio de aceptación de la etapa: una compra con dos entregas se factura y se paga en dos veces,
sin pasarse nunca de lo autorizado. Usa los datos ficticios de `test_gasto_db` (50 kg a $ 1.000).
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import (
    API,
    EXP,
    HOY,
    _autorizado,
    _de,
    _factura,
    _ordenar,
    _pase,
    _remito,
    _seguimiento,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

TES = "/api/v1/tesoreria"


def _orden_de(r: Any) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    orden: dict[str, Any] = r.json()["ejecucion"]["proveedores"][0]["orden"]
    return orden


def _pagar(c: TestClient, exp_id: str, pedido: str, cuenta: str, n: int) -> dict[str, Any]:
    """Del compromiso recién emitido al recibo; el expediente queda en Tesorería."""
    url = f"{TES}/pedidos/{pedido}"
    e = c.get(url, headers=_de("conta")).json()
    assert e["etapa"] == "orden" and len(e["compromisos"]) == n
    linea = e["lineas_compromiso"][0]
    r = c.post(
        f"{url}/orden",
        json={
            "medios": {linea["factura_id"]: "transferencia"},
            "vencimiento": None,
            "fojas": 1,
            "compromiso_id": e["compromiso_id"],
        },
        headers=_de("conta"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "conta", "auditor")
    r = c.post(
        f"{url}/intervencion",
        json={
            "resultado": "favorable",
            "observaciones": "",
            "fojas": 1,
            "compromiso_id": e["compromiso_id"],
        },
        headers=_de("auditor"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "auditor", "tesoreria")
    r = c.post(
        f"{url}/pagos",
        json={
            "linea_id": r.json()["filas"][0]["linea_id"],
            "fecha": HOY.isoformat(),
            "medio": "transferencia",
            "cuenta_id": cuenta,
            "comprobante": f"TRF-00{n}",
            "retenciones": {},
            "fojas": 1,
            "compromiso_id": e["compromiso_id"],
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    pago = next(f["pago"] for f in r.json()["filas"] if f["pago"])
    r = c.post(
        f"{url}/pagos/{pago['id']}/recibo",
        json={
            "numero": f"0001-0000{n}",
            "fecha": HOY.isoformat(),
            "fojas": 1,
            "compromiso_id": e["compromiso_id"],
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    salida: dict[str, Any] = r.json()
    return salida


def test_dos_entregas_dos_pagos(cliente: TestClient) -> None:  # noqa: F811
    activas = [
        f[0]
        for f in _sql(
            [
                (
                    "UPDATE tesoreria.tipo_retencion SET activa = false "
                    "WHERE activa AND nombre NOT LIKE 'PRUEBA-%' RETURNING id",
                    {},
                )
            ]
        )[0]
    ]
    try:
        _dos_entregas(cliente)
    finally:
        _sql(
            [
                ("UPDATE tesoreria.tipo_retencion SET activa = true WHERE id = :i", {"i": i})
                for i in activas
            ]
        )


def _dos_entregas(c: TestClient) -> None:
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
    orden = _ordenar(c, url, prov)
    _pase(c, exp_id, "compras", "suministro")

    # No se recibe de más, y lo rechazado lleva motivo.
    r = c.post(f"{url}/remitos", json=_remito(orden, "0001-1", "50,5"), headers=_de("suministro"))
    assert r.status_code == 422 and "faltan 50" in r.json()["mensaje"], r.text
    r = c.post(
        f"{url}/remitos",
        json=_remito(orden, "0001-1", "20", rechazada="5"),
        headers=_de("suministro"),
    )
    assert r.status_code == 422 and "por qué" in r.json()["mensaje"], r.text

    # Primera entrega: 20 bien, 5 rechazadas. Lo rechazado sigue pendiente.
    r = c.post(
        f"{url}/remitos",
        json=_remito(orden, "0001-1", "20", rechazada="5", motivo_rechazo="Bolsas rotas"),
        headers=_de("suministro"),
    )
    orden = _orden_de(r)
    assert orden["estado"] == "parcial" and orden["renglones"][0]["pendiente"] == "30.000"
    assert r.json()["ejecucion"]["etapa"] == "facturas"
    act = c.get(f"{EXP}/{exp_id}", headers=_de("suministro")).json()["actuaciones"][-1]
    assert "se rechazan 5 (Bolsas rotas)" in act["texto"]
    assert "Falta recibir: 30 Kilogramo de Azúcar" in act["texto"]

    # Con entregas, la orden no se anula. La factura tiene que coincidir con lo recibido.
    _pase(c, exp_id, "suministro", "compras")
    r = c.post(
        f"{url}/ordenes-compra/{orden['id']}/anular",
        json={"motivo": "PRUEBA-No corresponde"},
        headers=_de("compras"),
    )
    assert r.status_code == 422 and "ya tiene entregas" in r.json()["mensaje"]
    r = c.post(
        f"{url}/facturas", json=_factura(orden, 99905001, "50", "50000"), headers=_de("compras")
    )
    assert r.status_code == 422, r.text
    assert "«Azúcar»: se factura 50 Kilogramo y se recibió 20" in r.json()["mensaje"]
    r = c.post(
        f"{url}/facturas",
        json=_factura(orden, 99905001, "20", "22000", "1100"),
        headers=_de("compras"),
    )
    assert r.status_code == 422 and "la orden dice $ 1.000" in r.json()["mensaje"], r.text
    r = c.post(
        f"{url}/facturas", json=_factura(orden, 99905001, "20", "20000"), headers=_de("compras")
    )
    orden = _orden_de(r)
    assert r.json()["ejecucion"]["a_comprometer"] == "20000.00"
    # El remito facturado no se anula sin anular antes la factura.
    _pase(c, exp_id, "compras", "suministro")
    r = c.post(
        f"{url}/remitos/{orden['entregas'][0]['id']}/anular",
        json={"motivo": "PRUEBA-No corresponde"},
        headers=_de("suministro"),
    )
    assert r.status_code == 422 and "ya está facturado" in r.json()["mensaje"]

    _pase(c, exp_id, "suministro", "conta")
    r = c.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 200, r.text
    assert r.json()["ejecucion"]["compromisos"][0]["importe"] == "20000.00"
    act = c.get(f"{EXP}/{exp_id}", headers=_de("conta")).json()["actuaciones"][-1]
    assert "Quedan sin comprometer $ 30.000,00" in act["texto"]
    e = _pagar(c, exp_id, pedido, cuenta, 1)
    assert e["etapa"] == "pagada"
    s = _seguimiento(c, exp_id, pedido)
    # Pagada la primera entrega, la compra NO está terminada: espera el resto.
    assert s["fila"]["grupo"] == "recepcion" and s["fila"]["pagado"] == "20000.00", s["fila"]

    # Segunda entrega: lo que falta, facturado, comprometido y pagado aparte.
    _pase(c, exp_id, "tesoreria", "suministro")
    orden = _orden_de(
        c.post(f"{url}/remitos", json=_remito(orden, "0001-2", "30"), headers=_de("suministro"))
    )
    assert orden["estado"] == "completa"
    r = c.post(f"{url}/remitos", json=_remito(orden, "0001-3", "1"), headers=_de("suministro"))
    assert r.status_code == 422 and "completa" in r.json()["mensaje"]
    _pase(c, exp_id, "suministro", "compras")
    _orden_de(
        c.post(
            f"{url}/facturas", json=_factura(orden, 99905002, "30", "30000"), headers=_de("compras")
        )
    )
    _pase(c, exp_id, "compras", "conta")
    r = c.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 200, r.text
    assert [x["importe"] for x in r.json()["ejecucion"]["compromisos"]] == ["20000.00", "30000.00"]
    e = _pagar(c, exp_id, pedido, cuenta, 2)
    assert e["etapa"] == "pagada"
    s = _seguimiento(c, exp_id, pedido)
    assert s["fila"]["grupo"] == "terminada" and s["fila"]["pagado"] == "50000.00", s["fila"]
    # El primer compromiso se sigue pudiendo consultar; uno de otra compra, no.
    primero = e["compromisos"][0]["id"]
    r = c.get(f"{TES}/pedidos/{pedido}?compromiso={primero}", headers=_de("conta"))
    assert r.json()["compromiso_id"] == primero
    r = c.get(f"{TES}/pedidos/{pedido}?compromiso={pedido}", headers=_de("conta"))
    assert r.status_code == 404


def test_servicio_mensual_y_cierre(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    exp_id, pedido, estado = _autorizado(c)
    url = f"{API}/pedidos/{pedido}"
    prov = estado["ejecucion"]["proveedores"][0]["proveedor_id"]
    mensual = {
        "proveedor_id": prov,
        "modalidad": "mensual",
        "primer_vencimiento": HOY.isoformat(),
        "fojas": 1,
    }
    r = c.post(f"{url}/ordenes-compra", json={**mensual, "meses": 3}, headers=_de("compras"))
    assert r.status_code == 422, r.text  # 50 no se reparte justo en 3 meses
    r = c.post(f"{url}/ordenes-compra", json={**mensual, "meses": None}, headers=_de("compras"))
    assert r.status_code == 422 and "cuántos meses" in r.json()["mensaje"]
    orden = _orden_de(
        c.post(f"{url}/ordenes-compra", json={**mensual, "meses": 5}, headers=_de("compras"))
    )
    assert len(orden["vencimientos"]) == 5

    # Cerrar y volver a abrir: solo Compras y con motivo.
    cierre = f"{url}/ordenes-compra/{orden['id']}/cierre"
    r = c.post(cierre, json={"cerrar": False, "motivo": "PRUEBA-Reabrir"}, headers=_de("compras"))
    assert r.status_code == 422
    cerrar = {"cerrar": True, "motivo": "PRUEBA-El proveedor no sigue"}
    r = c.post(cierre, json=cerrar, headers=_de("suministro"))
    assert r.status_code == 403
    r = c.post(cierre, json=cerrar, headers=_de("compras"))
    assert _orden_de(r)["estado"] == "cerrada"
    assert r.json()["ejecucion"]["etapa"] == "sin_entregas"
    r = c.post(cierre, json={"cerrar": False, "motivo": "PRUEBA-Sí sigue"}, headers=_de("compras"))
    assert _orden_de(r)["estado"] == "pendiente"

    _pase(c, exp_id, "compras", "suministro")
    mes = {"orden_id": orden["id"], "fecha": HOY.isoformat(), "fojas": 1}
    r = c.post(f"{url}/remitos", json=mes, headers=_de("suministro"))
    assert r.status_code == 422 and "qué mes" in r.json()["mensaje"]
    mes["vencimiento_id"] = orden["vencimientos"][0]["id"]
    orden = _orden_de(c.post(f"{url}/remitos", json=mes, headers=_de("suministro")))
    assert orden["entregas"][0]["numero"] == "Mes 1 de 5"
    assert orden["renglones"][0]["pendiente"] == "40.000"
    r = c.post(f"{url}/remitos", json=mes, headers=_de("suministro"))
    assert r.status_code == 422 and "ya está conformado" in r.json()["mensaje"]

    # Se factura un mes; el resto no se entrega y Compras cierra: después del pago no espera nada.
    _pase(c, exp_id, "suministro", "compras")
    r = c.post(
        f"{url}/facturas", json=_factura(orden, 99905003, "10", "10000"), headers=_de("compras")
    )
    orden = _orden_de(r)
    # Anulada la factura, la entrega vuelve a estar sin facturar.
    r = c.post(
        f"{url}/facturas/{orden['facturas'][0]['id']}/anular",
        json={"motivo": "PRUEBA-Mal cargada"},
        headers=_de("compras"),
    )
    orden = _orden_de(r)
    assert orden["entregas"][0]["factura_id"] is None and orden["facturas"] == []
    r = c.post(
        f"{url}/facturas", json=_factura(orden, 99905004, "10", "10000"), headers=_de("compras")
    )
    _orden_de(r)
    r = c.post(cierre, json=cerrar, headers=_de("compras"))
    assert _orden_de(r)["estado"] == "cerrada"
    _pase(c, exp_id, "compras", "conta")
    r = c.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["ejecucion"]["etapa"] == "comprometido", r.text
    assert r.json()["ejecucion"]["compromisos"][0]["importe"] == "10000.00"
    _pase(c, exp_id, "conta", "suministro")
    mes["vencimiento_id"] = orden["vencimientos"][1]["id"]
    r = c.post(f"{url}/remitos", json=mes, headers=_de("suministro"))
    assert r.status_code == 422 and "Compras cerró" in r.json()["mensaje"]
