"""Orden de pago, intervención concomitante, pago con retenciones y recibo contra PostgreSQL real.

Usa los mismos datos de prueba que `test_gasto_db` (oficina «PRBA», integrantes `@prueba.test`,
expedientes «ZZZ», proveedor «PRUEBA-Gasto …», partida ficticia 29999999901) y además una cuenta
«PRUEBA-Banco» y retenciones «PRUEBA-…» con alícuotas ficticias (no son las del municipio). Todo
se borra al terminar; la configuración de Tesorería vuelve a como estaba.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import (
    ANIO,
    API,
    EXP,
    HOY,
    PARTIDA,
    _admin,
    _de,
    _forma,
    _pase,
    _pedido_adjudicado,
    _seguimiento,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

TES = "/api/v1/tesoreria"
BAN = "/api/v1/bancos"


def _comprometido(c: TestClient) -> tuple[str, str]:
    """Pedido de $ 50.000 con decreto, remito, factura y compromiso; el expediente en Contaduría."""
    exp_id, pedido = _pedido_adjudicado(c, 99971)
    url = f"{API}/pedidos/{pedido}"
    r = c.post(
        f"{url}/preventiva",
        json={
            "forma_id": _forma(c),
            "lineas": [{"partida": PARTIDA, "importe": "50000"}],
            "fojas": 1,
        },
        headers=_de("conta"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "conta", "hacienda")
    assert c.post(f"{url}/factibilidad", json={"fojas": 0}, headers=_de("hacienda")).is_success
    _pase(c, exp_id, "hacienda", "auditor")
    r = c.post(
        f"{url}/intervencion",
        json={"resultado": "favorable", "observaciones": "", "fojas": 1},
        headers=_de("auditor"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "auditor", "legal")
    r = c.post(
        f"{url}/dictamen",
        json={"conforme": True, "texto": "PRUEBA-Conforme la normativa.", "fojas": 1},
        headers=_de("legal"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "legal", "intendencia")
    r = c.post(
        f"{url}/decreto",
        json={"numero": 999462, "fecha": HOY.isoformat(), "fojas": 1},
        headers=_de("intendencia"),
    )
    assert r.status_code == 200, r.text
    prov = r.json()["ejecucion"]["proveedores"][0]["proveedor_id"]
    _pase(c, exp_id, "intendencia", "suministro")
    r = c.post(
        f"{url}/remitos",
        json={"proveedor_id": prov, "numero": "0001-1", "fecha": HOY.isoformat(), "fojas": 1},
        headers=_de("suministro"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "suministro", "compras")
    r = c.post(
        f"{url}/facturas",
        json={
            "proveedor_id": prov,
            "tipo": "A",
            "punto_venta": 13,
            "numero": 99937005,
            "fecha": HOY.isoformat(),
            "importe": "50000",
            "fojas": 1,
        },
        headers=_de("compras"),
    )
    assert r.status_code == 200, r.text
    _pase(c, exp_id, "compras", "conta")
    r = c.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["ejecucion"]["etapa"] == "comprometido", r.text
    return exp_id, pedido


def _configuracion_original() -> tuple[str, str]:
    fila = _sql([("SELECT cuit_agente, inscripcion_agente FROM tesoreria.configuracion", {})])
    return fila[0][0][0], fila[0][0][1]


def test_circuito_orden_de_pago_a_recibo(cliente: TestClient) -> None:  # noqa: F811
    original = _configuracion_original()
    # Las retenciones reales (las carga la migración 0022) se apagan durante la prueba para que
    # las cuentas dependan solo de las «PRUEBA-…»; al terminar vuelven a quedar activas.
    activas = [
        f[0]
        for f in _sql(
            [
                (
                    "SELECT id FROM tesoreria.tipo_retencion "
                    "WHERE activa AND nombre NOT LIKE 'PRUEBA-%'",
                    {},
                )
            ]
        )[0]
    ]
    try:
        for id_tipo in activas:
            _sql(
                [
                    (
                        "UPDATE tesoreria.tipo_retencion SET activa = false WHERE id = :i",
                        {"i": id_tipo},
                    )
                ]
            )
        _circuito(cliente)
    finally:
        for id_tipo in activas:
            _sql(
                [
                    (
                        "UPDATE tesoreria.tipo_retencion SET activa = true WHERE id = :i",
                        {"i": id_tipo},
                    )
                ]
            )
        _sql(
            [
                (
                    "UPDATE tesoreria.configuracion SET cuit_agente = :c, inscripcion_agente = :i",
                    {"c": original[0], "i": original[1]},
                )
            ]
        )


def _tipo_simple(
    c: TestClient, nombre: str, organismo: str, desde: str, regla: dict[str, str], norma: str = ""
) -> dict:
    """Una retención con un solo concepto y una sola condición («General») y su regla."""
    r = c.post(
        f"{TES}/retenciones/tipos",
        json={
            "nombre": nombre,
            "organismo": organismo,
            "version": {"desde": desde, "norma": norma},
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["versiones"][0]["reglas"] == []
    url = f"{TES}/retenciones/tipos/{t['id']}"
    r = c.post(f"{url}/condiciones", json={"nombre": "General"}, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    r = c.post(f"{url}/conceptos", json={"nombre": "General"}, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    t = r.json()
    cuerpo = {
        "concepto_id": t["conceptos"][0]["id"],
        "condicion_id": t["condiciones"][0]["id"],
        "modo": "alicuota",
        **regla,
    }
    r = c.put(
        f"{url}/versiones/{t['versiones'][0]['id']}/reglas",
        json=cuerpo,
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    return r.json()


def _versiones(c: TestClient, id_tipo: str) -> None:
    """Versiones por vigencia, sin pagos todavía: agregar, corregir, superposición y borrar."""
    url = f"{TES}/retenciones/tipos/{id_tipo}/versiones"
    manana = (HOY + timedelta(days=1)).isoformat()
    nueva = {"desde": manana, "norma": "PRUEBA-RG 2/2026"}
    assert c.post(url, json=nueva, headers=_de("conta")).status_code == 403
    r = c.post(url, json=nueva, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    t = r.json()
    # La anterior se cerró el día antes; la de hoy sigue siendo la del 2,5 %.
    assert [v["desde"] for v in t["versiones"]] == [manana, HOY.replace(day=1).isoformat()]
    assert t["versiones"][1]["hasta"] == HOY.isoformat()
    assert t["vigente"]["reglas"][0]["alicuota"] == "2.5000"
    # La nueva arranca con una copia de las reglas de la anterior.
    copia = t["versiones"][0]["reglas"][0]
    assert copia["alicuota"] == "2.5000" and copia["id"] != t["vigente"]["reglas"][0]["id"]
    id_nueva = t["versiones"][0]["id"]
    # Empezar antes de la última no se puede (eso es corregir: se edita).
    r = c.post(
        url, json={**nueva, "desde": HOY.replace(day=1).isoformat()}, headers=_de("tesoreria")
    )
    assert r.status_code == 422, r.text
    # Una versión sin uso se corrige; no puede superponerse con otra.
    r = c.put(
        f"{url}/{id_nueva}", json={**nueva, "desde": HOY.isoformat()}, headers=_de("tesoreria")
    )
    assert r.status_code == 422 and "superpone" in r.json()["mensaje"], r.text
    regla = {
        "concepto_id": copia["concepto_id"],
        "condicion_id": copia["condicion_id"],
        "modo": "alicuota",
        "alicuota": "3,5",
        "base": "sin_iva",
    }
    r = c.put(f"{url}/{id_nueva}/reglas", json=regla, headers=_de("conta"))
    assert r.status_code == 403
    r = c.put(f"{url}/{id_nueva}/reglas", json=regla, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    cambiada = r.json()["versiones"][0]["reglas"][0]
    assert (cambiada["alicuota"], cambiada["base"]) == ("3.5000", "sin_iva")
    assert r.json()["vigente"]["reglas"][0]["alicuota"] == "2.5000"  # la de hoy no cambia
    # Cargada por error: se borra. La anterior queda cerrada (se reabre editándola).
    r = c.delete(f"{url}/{id_nueva}", headers=_de("tesoreria"))
    assert r.status_code == 200 and len(r.json()["versiones"]) == 1, r.text
    vieja = r.json()["versiones"][0]
    reabrir = {
        "desde": vieja["desde"],
        "hasta": None,
        "norma": vieja["norma"],
    }
    r = c.put(f"{url}/{vieja['id']}", json=reabrir, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["versiones"][0]["hasta"] is None, r.text
    h = c.get(f"{TES}/retenciones/tipos/{id_tipo}/historial", headers=_de("auditor"))
    assert h.status_code == 200, h.text
    acciones = [x["accion"] for x in h.json()]
    assert acciones[:3] == [
        "tesoreria.retencion.version.modificar",
        "tesoreria.retencion.version.borrar",
        "tesoreria.retencion.regla",
    ], acciones
    assert {"tesoreria.retencion.condicion", "tesoreria.retencion.concepto"} <= set(acciones)
    assert "tesoreria.retencion.version.cerrar" in acciones
    assert acciones[-1] == "tesoreria.retencion.tipo"


def _ganancias(c: TestClient, inicio: str) -> str:
    """Ganancias como en la RG 830: conceptos con código, inscripto / no inscripto, monto no
    sujeto, mínimo de retención y una escala por tramos. Los valores son de prueba."""
    r = c.post(
        f"{TES}/retenciones/tipos",
        json={
            "nombre": "PRUEBA-Ganancias",
            "organismo": "ARCA",
            "version": {"desde": inicio, "norma": "PRUEBA-RG 830 Anexo VIII"},
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text
    url = f"{TES}/retenciones/tipos/{r.json()['id']}"
    for nombre in ("Inscripto", "No inscripto"):
        r = c.post(f"{url}/condiciones", json={"nombre": nombre}, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
    r = c.post(f"{url}/condiciones", json={"nombre": "Inscripto"}, headers=_de("tesoreria"))
    assert r.status_code == 409
    for codigo, nombre in (("78", "Enajenación de bienes muebles"), ("116", "Honorarios")):
        r = c.post(
            f"{url}/conceptos", json={"codigo": codigo, "nombre": nombre}, headers=_de("tesoreria")
        )
        assert r.status_code == 201, r.text
    t = r.json()
    cond = {x["nombre"]: x["id"] for x in t["condiciones"]}
    conc = {x["codigo"]: x["id"] for x in t["conceptos"]}
    url_r = f"{url}/versiones/{t['versiones'][0]['id']}/reglas"
    reglas = [
        {
            "concepto_id": conc["78"],
            "condicion_id": cond["Inscripto"],
            "modo": "alicuota",
            "alicuota": "2",
            "minimo_no_sujeto": "224.000",
            "minimo_retencion": "240",
        },
        {
            "concepto_id": conc["78"],
            "condicion_id": cond["No inscripto"],
            "modo": "alicuota",
            "alicuota": "10",
            "minimo_retencion": "240",
        },
        {
            "concepto_id": conc["116"],
            "condicion_id": cond["Inscripto"],
            "modo": "escala",
            "minimo_no_sujeto": "10.000",
            "tramos": [
                {"desde": "0", "hasta": "8000", "fijo": "0", "porcentaje": "5"},
                {"desde": "8000", "hasta": "16000", "fijo": "400", "porcentaje": "9"},
                {"desde": "16000", "fijo": "1120", "porcentaje": "12"},
            ],
        },
    ]
    for regla in reglas:
        r = c.put(url_r, json=regla, headers=_de("tesoreria"))
        assert r.status_code == 200, r.text
    # Una escala con huecos o una alícuota sin valor no se guardan.
    hueco = {**reglas[2], "tramos": [reglas[2]["tramos"][0], reglas[2]["tramos"][2]]}
    r = c.put(url_r, json=hueco, headers=_de("tesoreria"))
    assert r.status_code == 422 and "seguidos" in r.json()["mensaje"], r.text
    r = c.put(url_r, json={**reglas[1], "alicuota": ""}, headers=_de("tesoreria"))
    assert r.status_code == 422, r.text
    t = c.get(url, headers=_de("auditor")).json()
    assert len(t["vigente"]["reglas"]) == 3
    tramos = next(x for x in t["vigente"]["reglas"] if x["modo"] == "escala")["tramos"]
    assert [x["desde"] for x in tramos] == ["0.00", "8000.00", "16000.00"]
    assert tramos[-1]["hasta"] is None
    return str(t["id"])


def _ganancias_al_pagar(c: TestClient, url: str, linea: str, id_gan: str) -> None:
    """Al pagar: elegir concepto y condición, la ficha del proveedor y un certificado de
    exclusión."""
    t = c.get(f"{TES}/retenciones/tipos/{id_gan}", headers=_de("tesoreria")).json()
    cond = {x["nombre"]: x["id"] for x in t["condiciones"]}
    conc = {x["codigo"]: x["id"] for x in t["conceptos"]}
    calc = f"{url}/lineas/{linea}/retenciones"

    def ganancias(eleccion: str | None = None) -> dict:
        params: dict[str, str] = {"fecha": HOY.isoformat()}
        if eleccion:
            params["eleccion"] = eleccion
        r = c.get(calc, params=params, headers=_de("tesoreria"))
        assert r.status_code == 200, r.text
        return next(s for s in r.json()["sugeridas"] if s["nombre"] == "PRUEBA-Ganancias")

    # No inscripto, concepto 78: 10 % sin monto no sujeto.
    g = ganancias(f"{id_gan}:{conc['78']}:{cond['No inscripto']}")
    assert (g["falta"], g["importe"]) == ("", "5000.00"), g
    assert "× 10 %" in g["detalle"], g["detalle"]
    # Inscripto, concepto 116 (escala): 50.000 − 10.000 = 40.000 → 1.120 + 12 % de 24.000.
    g = ganancias(f"{id_gan}:{conc['116']}:{cond['Inscripto']}")
    assert g["importe"] == "4000.00" and g["modo"] == "escala", g
    # Sin regla para esa combinación: lo dice y no deja pagar.
    g = ganancias(f"{id_gan}:{conc['116']}:{cond['No inscripto']}")
    assert "no tiene regla" in g["falta"], g
    r = c.get(calc, params={"fecha": HOY.isoformat(), "eleccion": "x:y"}, headers=_de("tesoreria"))
    assert r.status_code == 422

    # La ficha del proveedor: así no se elige en cada pago.
    buscar = {"buscar": "30999999991"}
    r = c.get(f"{TES}/retenciones/proveedores", params=buscar, headers=_de("conta"))
    assert r.status_code == 200, r.text
    prov = r.json()[0]
    assert prov["cuit"] == "30-99999999-1"
    url_p = f"{TES}/retenciones/proveedores/{prov['id']}"
    ficha = {"condicion_id": cond["Inscripto"], "concepto_id": conc["78"]}
    assert c.put(f"{url_p}/fichas/{id_gan}", json=ficha, headers=_de("conta")).status_code == 403
    r = c.put(f"{url_p}/fichas/{id_gan}", json=ficha, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["fichas"][0]["condicion_id"] == cond["Inscripto"]
    g = ganancias()
    assert (g["falta"], g["importe"]) == ("", "0.00"), g  # no llega al monto no sujeto
    assert g["concepto_id"] == conc["78"]

    # Certificado de exclusión del 50 %: la retención baja a la mitad mientras esté vigente.
    exc = {
        "tipo_id": id_gan,
        "numero": "PRUEBA-EXC-1",
        "porcentaje": "50",
        "desde": HOY.replace(day=1).isoformat(),
    }
    assert (
        c.post(
            f"{url_p}/exclusiones", json={**exc, "porcentaje": "0"}, headers=_de("tesoreria")
        ).status_code
        == 422
    )
    r = c.post(f"{url_p}/exclusiones", json=exc, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    id_exc = r.json()["exclusiones"][0]["id"]
    assert r.json()["exclusiones"][0]["vigente"] is True
    g = ganancias(f"{id_gan}:{conc['78']}:{cond['No inscripto']}")
    assert (g["importe"], g["exclusion_numero"]) == ("2500.00", "PRUEBA-EXC-1"), g
    r = c.delete(f"{url_p}/exclusiones/{id_exc}", headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["exclusiones"] == [], r.text
    h = c.get(f"{TES}/retenciones/tipos/{id_gan}/historial", headers=_de("auditor")).json()
    acciones = [x["accion"] for x in h]
    assert "tesoreria.retencion.ficha" in acciones
    assert "tesoreria.retencion.exclusion.borrar" in acciones


def _base_sin_iva(c: TestClient, url: str, linea: str) -> None:
    """Una retención sobre el IVA pide el importe sin IVA de la factura y calcula sobre él."""
    id_iva = _tipo_simple(
        c,
        "PRUEBA-IVA",
        "ARCA",
        HOY.replace(day=1).isoformat(),
        {"alicuota": "50", "base": "iva"},
    )["id"]
    calc = f"{url}/lineas/{linea}/retenciones"
    r = c.get(calc, params={"fecha": HOY.isoformat()}, headers=_de("conta"))
    assert r.status_code == 403
    r = c.get(calc, params={"fecha": HOY.isoformat()}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["pide_sin_iva"] is True, r.text
    r = c.get(
        calc,
        params={"fecha": HOY.isoformat(), "importe_sin_iva": "60000"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422  # más que el total
    r = c.get(
        calc,
        params={"fecha": HOY.isoformat(), "importe_sin_iva": "41.322,31"},
        headers=_de("tesoreria"),
    )
    sug = {s["nombre"]: s for s in r.json()["sugeridas"]}
    assert sug["PRUEBA-IVA"]["base"] == "8677.69" and sug["PRUEBA-IVA"]["importe"] == "4338.85"
    assert sug["PRUEBA-IIBB"]["base"] == "50000.00"  # base total: no cambia
    # Antes de la vigencia de la versión no hay nada que retener de esa retención.
    if HOY.day > 1:
        r = c.get(
            calc,
            params={"fecha": (HOY.replace(day=1) - timedelta(days=1)).isoformat()},
            headers=_de("tesoreria"),
        )
        assert r.status_code == 200 and "PRUEBA-IVA" in r.json()["sin_vigencia"], r.text
    # Se da de baja para seguir con el resto del circuito.
    baja = {"nombre": "PRUEBA-IVA", "organismo": "ARCA", "activa": False}
    assert c.put(
        f"{TES}/retenciones/tipos/{id_iva}", json=baja, headers=_de("tesoreria")
    ).is_success


def _circuito(c: TestClient) -> None:
    exp_id, pedido = _comprometido(c)
    url = f"{TES}/pedidos/{pedido}"

    # Con el compromiso, falta la orden de pago (Contaduría).
    e = c.get(url, headers=_de("conta")).json()
    assert e["etapa"] == "orden" and e["acciones"]["orden"] is True, e
    linea_comp = e["lineas_compromiso"][0]
    assert linea_comp["importe"] == "50000.00"
    medios = {linea_comp["factura_id"]: "cheque"}
    orden = {"medios": medios, "vencimiento": None, "fojas": 1}
    assert c.post(f"{url}/orden", json=orden, headers=_de("auditor")).status_code == 403

    # Tesorería carga sus cuentas y retenciones (otra oficina no puede).
    cuenta = {"banco": "PRUEBA-Banco San Juan", "numero": "617301/2", "denominacion": "Rentas"}
    assert c.post(f"{TES}/cuentas", json=cuenta, headers=_de("pide")).status_code == 403
    r = c.post(f"{TES}/cuentas", json=cuenta, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    id_cuenta = r.json()["id"]
    assert c.post(f"{TES}/cuentas", json=cuenta, headers=_de("tesoreria")).status_code == 409
    inicio = HOY.replace(day=1).isoformat()
    t = _tipo_simple(
        c, "PRUEBA-IIBB", "DGR San Juan", inicio, {"alicuota": "2,5"}, "PRUEBA-RG 1/2026"
    )
    regla = t["vigente"]["reglas"][0]
    assert (regla["alicuota"], regla["base"]) == ("2.5000", "total"), t
    id_iibb_tipo = t["id"]
    id_gan = _ganancias(c, inicio)
    gan = {"nombre": "PRUEBA-X", "organismo": "ARCA", "version": {"desde": inicio}}
    # Contaduría y Auditoría ven las retenciones; no las cambian. Otra oficina no las ve.
    assert c.get(f"{TES}/retenciones/tipos", headers=_de("conta")).is_success
    assert c.get(f"{TES}/retenciones/tipos", headers=_de("auditor")).is_success
    assert c.get(f"{TES}/retenciones/tipos", headers=_de("pide")).status_code == 403
    assert (c.post(f"{TES}/retenciones/tipos", json=gan, headers=_de("conta"))).status_code == 403
    _versiones(c, id_iibb_tipo)

    # Datos del agente de retención: Tesorería los carga; la oficina solo la cambia un admin.
    cfg = {"oficina_tesoreria": "TES", "cuit_agente": "30-99999999-7", "inscripcion_agente": "1"}
    r = c.put(f"{TES}/configuracion", json=cfg, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cuit_agente"] == "30999999997", r.text
    r = c.put(
        f"{TES}/configuracion", json={**cfg, "oficina_tesoreria": "CONT"}, headers=_de("tesoreria")
    )
    assert r.status_code == 403

    # Contaduría sigue su numeración (por ejemplo, desde la 4487) y emite la orden.
    previo = c.get(f"{TES}/numeracion?anio={ANIO}", headers=_de("conta")).json()
    proximo = max(previo["orden_pago"], 4487)
    r = c.put(
        f"{TES}/numeracion",
        json={"tipo": "orden_pago", "anio": ANIO, "proximo": proximo},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 403
    r = c.put(
        f"{TES}/numeracion",
        json={"tipo": "orden_pago", "anio": ANIO, "proximo": proximo},
        headers=_de("conta"),
    )
    assert r.status_code == 200 and r.json()["orden_pago"] == proximo, r.text
    r = c.post(f"{url}/orden", json={**orden, "medios": {}}, headers=_de("conta"))
    assert r.status_code == 422 and "medio de pago" in r.json()["mensaje"]
    pasado = (HOY - timedelta(days=1)).isoformat()
    r = c.post(f"{url}/orden", json={**orden, "vencimiento": pasado}, headers=_de("conta"))
    assert r.status_code == 422
    r = c.post(f"{url}/orden", json=orden, headers=_de("conta"))
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["etapa"] == "intervencion" and e["orden"]["numero"] == proximo
    act = c.get(f"{EXP}/{exp_id}", headers=_de("conta")).json()["actuaciones"][-1]
    assert f"orden de pago n.º {proximo}/{ANIO}" in act["texto"]
    assert "CINCUENTA MIL CON 00/100 ($ 50.000,00)" in act["texto"]
    assert "decreto n.º 999462" in act["texto"] and "CUIT 30-99999999-1" in act["texto"]
    assert c.post(f"{url}/orden", json=orden, headers=_de("conta")).status_code == 422

    # Sin pagos, Contaduría puede anularla con motivo y emitir otra.
    r = c.post(f"{url}/orden/anular", json={"motivo": "corto"}, headers=_de("conta"))
    assert r.status_code == 422
    r = c.post(
        f"{url}/orden/anular",
        json={"motivo": "PRUEBA-Medio de pago equivocado"},
        headers=_de("conta"),
    )
    assert r.status_code == 200 and r.json()["etapa"] == "orden", r.text
    medios = {linea_comp["factura_id"]: "transferencia"}
    r = c.post(f"{url}/orden", json={**orden, "medios": medios}, headers=_de("conta"))
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["orden"]["numero"] == proximo + 1 and len(e["anuladas"]) == 1
    id_orden = e["orden"]["id"]

    # Auditoría: intervención concomitante. Observada vuelve a pedir intervención.
    _pase(c, exp_id, "conta", "auditor")
    preventiva = c.get(f"{API}/pedidos/{pedido}", headers=_de("auditor")).json()
    n_prev = preventiva["intervenciones"][-1]["numero"]
    obs = {
        "resultado": "observada",
        "observaciones": "PRUEBA-Falta firma del Intendente.",
        "fojas": 1,
    }
    r = c.post(f"{url}/intervencion", json=obs, headers=_de("auditor"))
    assert r.status_code == 200 and r.json()["etapa"] == "intervencion", r.text
    fav = {
        "resultado": "favorable_salvedades",
        "observaciones": "PRUEBA-Tesorería rinde dentro de las 48 h y retiene IIBB.",
        "fojas": 1,
    }
    r = c.post(f"{url}/intervencion", json=fav, headers=_de("auditor"))
    assert r.status_code == 200 and r.json()["etapa"] == "pago", r.text
    inter = r.json()["intervenciones"]
    assert [i["numero"] for i in inter] == [n_prev + 1, n_prev + 2]
    # La concomitante no cambia el trámite de la preventiva.
    g = c.get(f"{API}/pedidos/{pedido}", headers=_de("auditor")).json()
    assert g["paso"] == "autorizado" and len(g["intervenciones"]) == 1

    assert _seguimiento(c, exp_id, pedido)["fila"]["grupo"] == "pago"

    # Tesorería paga: ve las retenciones calculadas para hoy.
    assert c.post(f"{url}/pagos", json={}, headers=_de("auditor")).status_code == 422
    _pase(c, exp_id, "auditor", "tesoreria")
    e = c.get(url, headers=_de("tesoreria")).json()
    assert e["acciones"]["pagar"] is True
    assert any(x["id"] == id_cuenta for x in e["cuentas"])
    fila = e["filas"][0]
    assert fila["cuit"] == "30-99999999-1" and fila["factura"] == "Factura A 00013-99937005"
    sug = {s["nombre"]: s for s in fila["calculo"]["sugeridas"]}
    assert sug["PRUEBA-IIBB"]["norma"] == "PRUEBA-RG 1/2026"
    assert sug["PRUEBA-IIBB"]["importe"] == "1250.00"
    # Ganancias tiene dos condiciones: sin ficha del proveedor, hay que elegir.
    falta = sug["PRUEBA-Ganancias"]["falta"]
    assert falta == "Elegí el concepto y la condición del proveedor.", falta
    id_iibb = sug["PRUEBA-IIBB"]["tipo_id"]
    assert fila["calculo"]["pide_sin_iva"] is False
    _ganancias_al_pagar(c, url, fila["linea_id"], id_gan)
    _base_sin_iva(c, url, fila["linea_id"])
    pago = {
        "linea_id": fila["linea_id"],
        "fecha": HOY.isoformat(),
        "medio": "transferencia",
        "cuenta_id": id_cuenta,
        "comprobante": "TRF-000123",
        "retenciones": {},
        "fojas": 1,
    }
    futuro = (HOY + timedelta(days=1)).isoformat()
    assert (
        c.post(f"{url}/pagos", json={**pago, "fecha": futuro}, headers=_de("tesoreria")).status_code
        == 422
    )
    con_cambio = {**pago, "retenciones": {id_iibb: "1000"}}
    r = c.post(f"{url}/pagos", json=con_cambio, headers=_de("tesoreria"))
    assert r.status_code == 422 and "motivo" in r.json()["mensaje"], r.text
    r = c.post(f"{url}/pagos", json=pago, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    e = r.json()
    p = e["filas"][0]["pago"]
    assert e["etapa"] == "recibos"
    assert (p["importe"], p["retenciones"], p["neto"]) == ("50000.00", "1250.00", "48750.00")
    certificados = [x["certificado"] for x in p["detalle_retenciones"] if x["certificado"]]
    assert len(certificados) == 1  # Ganancias en cero no lleva certificado
    act = c.get(f"{EXP}/{exp_id}", headers=_de("tesoreria")).json()["actuaciones"][-1]
    assert "neto pagado $ 48.750,00 con transferencia n.º TRF-000123" in act["texto"]
    assert "PRUEBA-IIBB: $ 1.250,00 (certificado n.º" in act["texto"]
    assert c.post(f"{url}/pagos", json=pago, headers=_de("tesoreria")).status_code == 422

    # El neto pagado entra solo al libro banco de la cuenta (egreso).
    r = c.put(
        f"{BAN}/cuentas/{id_cuenta}/libro",
        json={"fecha_inicio": HOY.isoformat(), "saldo_inicial": "0"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 204, r.text
    lib = c.get(f"{BAN}/cuentas/{id_cuenta}/libro", headers=_de("conta")).json()
    mov = lib["movimientos"][0]
    assert (mov["tipo"], mov["importe"], mov["comprobante"]) == (
        "pago",
        "48750.00",
        "Transf. TRF-000123",
    )
    assert lib["saldo_final"] == "-48750.00" and mov["anulable"] is False
    assert (
        c.post(
            f"{BAN}/movimientos/{mov['id']}/anular",
            json={"motivo": "PRUEBA-No se anula desde bancos"},
            headers=_de("tesoreria"),
        ).status_code
        == 422
    )
    # Conciliado con el extracto, el pago ya no se puede anular.
    ext = {
        "cuenta_id": id_cuenta,
        "desde": HOY.isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "-48750",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    id_ext = r.json()["id"]
    renglon = {
        "fecha": HOY.isoformat(),
        "concepto": "PRUEBA-TRANSFERENCIA ENVIADA",
        "comprobante": "000123",
        "importe": "-48.750,00",
    }
    r = c.post(f"{BAN}/conciliaciones/{id_ext}/renglones", json=renglon, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    r = c.post(f"{BAN}/conciliaciones/{id_ext}/automatico", headers=_de("tesoreria"))
    assert r.json()["pares"] == 1, r.text
    anular = {"motivo": "PRUEBA-Transferencia rechazada por el banco"}
    r = c.post(f"{url}/pagos/{p['id']}/anular", json=anular, headers=_de("tesoreria"))
    assert r.status_code == 422 and "conciliado" in r.json()["mensaje"], r.text
    d = c.get(f"{BAN}/conciliaciones/{id_ext}", headers=_de("tesoreria")).json()
    id_renglon = d["renglones"][0]["id"]
    assert d["resumen"]["concilia"] is True
    url_r = f"{BAN}/conciliaciones/{id_ext}/renglones/{id_renglon}"
    assert c.post(f"{url_r}/desvincular", headers=_de("tesoreria")).status_code == 200
    assert c.delete(url_r, headers=_de("tesoreria")).status_code == 200

    # Un pago sin recibo se anula con motivo y se vuelve a cargar (acá con ajuste y motivo).
    r = c.post(
        f"{url}/pagos/{p['id']}/anular",
        json={"motivo": "PRUEBA-Transferencia rechazada por el banco"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200 and r.json()["etapa"] == "pago", r.text
    assert len(r.json()["pagos_anulados"]) == 1
    lib = c.get(f"{BAN}/cuentas/{id_cuenta}/libro", headers=_de("tesoreria")).json()
    assert lib["movimientos"][0]["anulado"] is True and lib["saldo_final"] == "0.00"
    ajuste = {
        **con_cambio,
        "comprobante": "TRF-000124",
        "motivo_ajuste": "PRUEBA-Certificado de exclusión parcial",
    }
    r = c.post(f"{url}/pagos", json=ajuste, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    p = r.json()["filas"][0]["pago"]
    assert (p["retenciones"], p["neto"]) == ("1000.00", "49000.00")
    ret = next(x for x in p["detalle_retenciones"] if x["tipo_nombre"] == "PRUEBA-IIBB")
    assert ret["calculado"] == "1250.00" and ret["motivo_ajuste"].startswith("PRUEBA-Certificado")
    assert ret["base_calculo"] == "total"

    # La versión ya usada no cambia su alícuota ni puede dejar afuera el pago; se agrega otra.
    t = c.get(f"{TES}/retenciones/tipos/{id_iibb_tipo}", headers=_de("tesoreria")).json()
    usada = t["versiones"][0]
    assert usada["usos"] == 2 and usada["ultimo_pago"] == HOY.isoformat()  # incluye el anulado
    url_v = f"{TES}/retenciones/tipos/{id_iibb_tipo}/versiones"
    cambio = {"desde": usada["desde"], "norma": usada["norma"]}
    regla = usada["reglas"][0]
    otra = {**regla, "modo": "alicuota", "alicuota": "5", "tramos": []}
    r = c.put(f"{url_v}/{usada['id']}/reglas", json=otra, headers=_de("tesoreria"))
    assert r.status_code == 422 and "ya se usó" in r.json()["mensaje"], r.text
    antes = (HOY.replace(day=1) - timedelta(days=1)).isoformat()
    r = c.put(f"{url_v}/{usada['id']}", json={**cambio, "desde": antes}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "ya se usó" in r.json()["mensaje"], r.text
    r = c.post(url_v, json={**cambio, "desde": HOY.isoformat()}, headers=_de("tesoreria"))
    assert r.status_code == 422, r.text  # el pago de hoy quedaría afuera
    assert c.delete(f"{url_v}/{usada['id']}", headers=_de("tesoreria")).status_code == 422
    nota = {**cambio, "norma": "PRUEBA-RG 1/2026 (texto ordenado)"}
    r = c.put(f"{url_v}/{usada['id']}", json=nota, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text  # la norma sí se puede corregir

    # Listado del mes y certificado: solo Tesorería o un administrador.
    mes = f"anio={HOY.year}&mes={HOY.month}"
    assert c.get(f"{TES}/retenciones?{mes}", headers=_de("pide")).status_code == 403
    assert c.get(f"{TES}/retenciones?{mes}", headers=_de("conta")).is_success
    lista = c.get(f"{TES}/retenciones?{mes}", headers=_de("tesoreria")).json()
    mias = [x for x in lista if x["tipo_nombre"].startswith("PRUEBA-")]
    assert len(mias) == 1 and mias[0]["importe"] == "1000.00"  # el anulado no cuenta
    cert = c.get(f"{TES}/retenciones/{mias[0]['id']}/certificado", headers=_de("tesoreria"))
    assert cert.status_code == 200, cert.text
    assert cert.json()["cuit_agente"] == "30-99999999-7"
    assert cert.json()["norma"].startswith("PRUEBA-RG 1/2026")
    assert cert.json()["acumulado_previo"] == "0.00"  # el pago anulado no suma al mes
    assert cert.json()["concepto_nombre"] == "General"
    assert "× 2,5 %" in cert.json()["detalle"], cert.json()["detalle"]
    assert c.get(f"{TES}/retenciones/{mias[0]['id']}/certificado", headers=_admin()).is_success

    # Recibo del proveedor: cierra la orden.
    recibo = {"numero": "0001-00000123", "fecha": (HOY - timedelta(days=1)).isoformat(), "fojas": 1}
    r = c.post(f"{url}/pagos/{p['id']}/recibo", json=recibo, headers=_de("tesoreria"))
    assert r.status_code == 422  # anterior al pago
    r = c.post(
        f"{url}/pagos/{p['id']}/recibo",
        json={**recibo, "fecha": HOY.isoformat()},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["etapa"] == "pagada" and not any(e["acciones"].values())
    act = c.get(f"{EXP}/{exp_id}", headers=_de("tesoreria")).json()["actuaciones"][-1]
    assert "recibo n.º 0001-00000123" in act["texto"] and "queda cumplida" in act["texto"]
    r = c.post(
        f"{url}/pagos/{p['id']}/anular",
        json={"motivo": "PRUEBA-Ya no se puede anular"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422

    # Compras la sigue hasta el final con los mismos importes.
    s = _seguimiento(c, exp_id, pedido)
    assert s["fila"]["grupo"] == "terminada" and s["fila"]["pagado"] == "50000.00"
    assert (s["preventiva"], s["facturado"]) == ("50000.00", "50000.00")
    assert (s["ordenado"], s["retenido"]) == ("50000.00", "1000.00")

    # Listado de órdenes y documento para imprimir.
    filas = c.get(f"{TES}/ordenes?anio={ANIO}", headers=_de("conta")).json()
    mias_o = {f["numero"]: f for f in filas if f["pedido_id"] == pedido}
    assert mias_o[proximo]["anulada"] and mias_o[proximo]["etapa"] is None
    assert mias_o[proximo + 1]["etapa"] == "pagada"
    d = c.get(f"{TES}/ordenes/{id_orden}", headers=_de("conta")).json()
    assert d["importe_letras"] == "CINCUENTA MIL CON 00/100"
    assert d["lineas"][0]["cuit"] == "30-99999999-1" and d["decreto"] == f"999462/{ANIO}"
    assert c.get(f"{TES}/ordenes/{id_orden}", headers=_de("sin-oficina")).status_code == 403
