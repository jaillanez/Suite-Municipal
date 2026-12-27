"""Antenas contra PostgreSQL real: qué ve la empresa de afuera, qué se cobra, los intereses, los
planes de pago y el cobro en la caja.

Datos de prueba identificables: contribuyentes, antenas y papeles «PRUEBA…» y la norma ficticia
«PRUEBA-vigente», que copia la OTA 2027. Todo se borra al terminar y la configuración vuelve a como
estaba.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.shared.domain.excel import Hoja, armar_xlsx
from tests.integration.test_bancos_caja_db import CAJA, _integrantes
from tests.integration.test_gasto_db import HOY, _admin, _de, _sql, _token
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.integration.test_rentas_db import _limpiar_rentas, _preparar, _rige_hoy

pytestmark = pytest.mark.integration
API = "/api/v1/antenas"
CUIT = "30-50001091-2"
OTRO_CUIT = "30-50000000-3"
PDF = {"nombre": "papel.pdf", "contenido_base64": base64.b64encode(b"%PDF-1.4 prueba").decode()}
D = Decimal


def _empresa() -> dict[str, str]:
    # Con el correo de alguien de Rentas: de afuera no vale como integrante.
    return _token(["antenas"], "empresa-prueba", "rentas@prueba.test")


def _limpiar() -> None:
    titulares = "SELECT id FROM antenas.titular WHERE nombre LIKE 'PRUEBA%'"
    antenas = f"SELECT id FROM antenas.antena WHERE titular_id IN ({titulares})"
    boletas = f"SELECT liquidacion_id FROM antenas.boleta WHERE titular_id IN ({titulares})"
    planes = f"SELECT id FROM antenas.plan WHERE titular_id IN ({titulares})"
    _sql(
        [
            (f"DELETE FROM antenas.boleta_cargo WHERE liquidacion_id IN ({boletas})", {}),
            (f"DELETE FROM antenas.boleta WHERE titular_id IN ({titulares})", {}),
            (f"DELETE FROM antenas.cargo WHERE titular_id IN ({titulares})", {}),
            (f"DELETE FROM antenas.cuota WHERE plan_id IN ({planes})", {}),
            (f"DELETE FROM antenas.plan WHERE titular_id IN ({titulares})", {}),
            (f"DELETE FROM antenas.archivo WHERE antena_id IN ({antenas})", {}),
            (f"DELETE FROM antenas.inspeccion WHERE antena_id IN ({antenas})", {}),
            (f"DELETE FROM antenas.antena WHERE titular_id IN ({titulares})", {}),
            ("DELETE FROM antenas.titular WHERE nombre LIKE 'PRUEBA%'", {}),
            ("DELETE FROM antenas.documento WHERE nombre LIKE 'PRUEBA%'", {}),
        ]
    )


@pytest.fixture
def c(_cliente_base: TestClient) -> Iterator[TestClient]:  # noqa: F811
    antes = _sql([("SELECT row_to_json(c) FROM antenas.configuracion c", {})])[0][0][0]
    rentas = _sql([("SELECT oficina_rentas, oficinas_consulta FROM rentas.configuracion", {})])[0]
    _limpiar()
    _limpiar_rentas()
    _preparar(_cliente_base)
    _rige_hoy(_cliente_base)
    yield _cliente_base
    _limpiar()
    _limpiar_rentas()
    del antes["actualizado_en"]
    asignaciones = ", ".join(f"{k} = :{k}" for k in antes)
    _sql(
        [
            (f"UPDATE antenas.configuracion SET {asignaciones}", antes),
            (
                "UPDATE rentas.configuracion SET oficina_rentas = :a, oficinas_consulta = :b",
                {"a": rentas[0][0], "b": rentas[0][1]},
            ),
        ]
    )


def _ok(r: Any, estado: int = 204) -> Any:
    assert r.status_code == estado, r.text
    return None if estado == 204 else r.json()


def _titular(c: TestClient, cuit: str = CUIT, nombre: str = "PRUEBA Telefonía SA") -> str:
    r = c.post(f"{API}/titulares", json={"cuit": cuit, "nombre": nombre}, headers=_empresa())
    return str(_ok(r, 201)["id"])


def _antena(c: TestClient, titular: str, **cambios: Any) -> str:
    cuerpo = {
        "titular_id": titular,
        "tipo": "torre",
        "lugar": "terreno",
        "altura": "30",
        "domicilio": "PRUEBA Calle Falsa 123",
        "nomenclatura": "012345678900",
    } | cambios
    return str(_ok(c.post(API, json=cuerpo, headers=_empresa()), 201)["id"])


def _existente(c: TestClient, titular: str, **cambios: Any) -> str:
    return _antena(c, titular, existente=True, desde="2019-01-01", **cambios)


def _ver(c: TestClient, id_: str) -> dict[str, Any]:
    return dict(_ok(c.get(f"{API}/{id_}", headers=_empresa()), 200))


def _cuenta(c: TestClient, titular: str) -> dict[str, Any]:
    return dict(_ok(c.get(f"{API}/titulares/{titular}", headers=_empresa()), 200))


def _config(c: TestClient, quien: dict[str, str] | None = None, **cambios: Any) -> Any:
    quien = quien or _admin()
    d = _ok(c.get(f"{API}/configuracion", headers=_admin()), 200)
    cuerpo = {k: d[k] for k in ("documentos", "controles")} | {"ajustes": d["ajustes"] | cambios}
    return c.put(f"{API}/configuracion", json=cuerpo, headers=quien)


def _caja(c: TestClient) -> str:
    _integrantes()
    for nombre, rubros in (("Antenas", ["antenas"]), ("Obras", ["construccion"])):
        r = c.post(
            f"{CAJA}/configuracion/conceptos",
            json={"nombre": f"PRUEBA-{nombre}", "rubros": rubros},
            headers=_admin(),
        )
        _ok(r, 201)
    teso = _de("tesoreria")
    r = c.post(f"{CAJA}/configuracion/cajas", json={"nombre": "PRUEBA-Caja A"}, headers=teso)
    r = c.post(f"{CAJA}/cajas/{r.json()['id']}/abrir", json={"fondo_inicial": "0"}, headers=teso)
    return f"{CAJA}/dias/{_ok(r, 201)['id']}"


def _cobrar(c: TestClient, dia: str, boleta: str) -> Any:
    cobro = {
        "medio": "efectivo",
        "contribuyente": "PRUEBA Telefonía SA",
        "documento": CUIT,
        "lineas": [],
        "liquidaciones": [boleta],
    }
    return c.post(f"{dia}/cobros", json=cobro, headers=_de("tesoreria"))


def _deuda(c: TestClient, antena: str, anio: int, importe: str, al: date) -> Any:
    return c.post(
        f"{API}/{antena}/deuda",
        json={"anio": anio, "importe": importe, "al": al.isoformat()},
        headers=_empresa(),
    )


def _boleta(c: TestClient, *cargos: str) -> Any:
    return c.post(f"{API}/boletas", json={"cargos": list(cargos)}, headers=_empresa())


def test_la_empresa_solo_ve_antenas(c: TestClient) -> None:
    empresa = _empresa()
    sesion = _ok(c.get("/api/v1/sesion", headers=empresa), 200)
    assert sesion["permisos"] == ["operar_antenas"]
    # Todas las direcciones sin datos en la ruta: ninguna otra le responde.
    abiertas = []
    for ruta, metodos in c.get("/openapi.json").json()["paths"].items():
        if "{" in ruta or "get" not in metodos or ruta.startswith(API):
            continue
        if c.get(ruta, headers=empresa).status_code < 400 and c.get(ruta).status_code >= 400:
            abiertas.append(ruta)
    assert abiertas == ["/api/v1/sesion"]
    assert c.get(f"{API}/panel").status_code == 401
    assert c.get(f"{API}/panel", headers=_de("ajeno")).status_code == 403
    acceso = _ok(c.get(f"{API}/acceso", headers=empresa), 200)
    assert (acceso["es_empresa"], acceso["configura"], acceso["planes"]) == (True, False, True)
    # Rentas se ocupa, si no se elige otra oficina.
    acceso = _ok(c.get(f"{API}/acceso", headers=_de("rentas")), 200)
    assert (acceso["carga"], acceso["configura"], acceso["falta_oficina"]) == (True, True, False)
    # Con otra oficina a cargo, Rentas consulta sin operar.
    _ok(_config(c, oficina="PRBOB"))
    acceso = _ok(c.get(f"{API}/acceso", headers=_de("rentas")), 200)
    assert (acceso["ve"], acceso["carga"], acceso["emite"]) == (True, False, False)
    r = c.post(f"{API}/titulares", json={"cuit": CUIT, "nombre": "PRUEBA x"}, headers=_de("rentas"))
    assert r.status_code == 403


def test_configuracion(c: TestClient) -> None:
    assert c.get(f"{API}/configuracion", headers=_empresa()).status_code == 403
    assert _config(c, _empresa(), dias_boleta=5).status_code == 403
    _ok(_config(c, oficina="PRBOB"))
    _ok(_config(c, _de("obras"), dias_boleta=20, empresa_planes=False))
    assert _config(c, _de("obras"), oficina="PRBRE").status_code == 403  # la elige un administrador
    for mal in (
        {"vence_mes": 2, "vence_dia": 30},
        {"cuotas_maximas": 25},
        {"torre_azotea": "utm"},
        {"oficina": "NOEXISTE"},
    ):
        assert _config(c, **mal).status_code == 422
    acceso = _ok(c.get(f"{API}/acceso", headers=_empresa()), 200)
    assert acceso["planes"] is False
    t = _titular(c)
    a = _existente(c, t)
    _ok(_deuda(c, a, 2025, "1000", date(2025, 3, 31)))
    cargo = _cuenta(c, t)["cargos"][0]["id"]
    plan = {"cargos": [cargo], "modalidad": "contado"}
    r = c.post(f"{API}/planes/calcular", json=plan, headers=_empresa())
    assert r.status_code == 403
    # Un papel nuevo se pide; uno que se saca deja de pedirse.
    d = _ok(c.get(f"{API}/configuracion", headers=_admin()), 200)
    d["documentos"].append({"texto": "PRUEBA Papel", "obligatorio": True})
    _ok(c.put(f"{API}/configuracion", json=d, headers=_admin()))
    nueva = _antena(c, t, presupuesto="1000")
    assert "Adjuntar: PRUEBA Papel." in _ver(c, nueva)["faltan_para_habilitar"]


def test_carga_y_correccion(c: TestClient) -> None:
    t = _titular(c)
    r = c.post(f"{API}/titulares", json={"cuit": CUIT, "nombre": "PRUEBA b"}, headers=_empresa())
    assert r.status_code == 422 and "Ya hay" in r.json()["mensaje"]
    # Sin tipo se registra, figura como incompleta y no se liquida.
    a = _existente(c, t, tipo="", lugar="", altura=None)
    ficha = _ver(c, a)
    assert ficha["falta"] == ["Tipo", "Terreno o azotea", "Altura", "Ubicación en el mapa"]
    r = c.post(f"{API}/{a}/anual", headers=_empresa())
    assert r.status_code == 422 and "Falta el tipo" in r.json()["mensaje"]
    buscar = {"q": "falsa 123", "ver": "faltan"}
    lista = _ok(c.post(f"{API}/buscar", json=buscar, headers=_empresa()), 200)
    assert [f["antena"]["id"] for f in lista["filas"]] == [a]
    # La empresa completa los datos y ya se puede cobrar.
    cuerpo = {
        "titular_id": t,
        "tipo": "mastil",
        "lugar": "azotea",
        "altura": "4.5",
        "domicilio": "PRUEBA Calle Falsa 125",
        "latitud": "-31.53",
        "longitud": "-68.59",
    }
    _ok(c.put(f"{API}/{a}", json=cuerpo, headers=_empresa()))
    assert _ver(c, a)["falta"] == []
    _ok(c.post(f"{API}/{a}/anual", headers=_empresa()))
    (cargo,) = _ver(c, a)["cargos"]
    assert (cargo["importe"], cargo["vence_el"]) == ("1377500.00", f"{HOY.year}-03-31")
    assert c.post(f"{API}/{a}/anual", headers=_empresa()).status_code == 422  # una por año
    # La baja conserva la historia y se puede deshacer.
    _ok(c.post(f"{API}/{a}/baja", json={"motivo": "Retirada"}, headers=_empresa()))
    assert c.put(f"{API}/{a}", json=cuerpo, headers=_empresa()).status_code == 422
    assert len(_ver(c, a)["cargos"]) == 1
    _ok(c.post(f"{API}/{a}/reactivar", headers=_empresa()))
    assert _ver(c, a)["antena"]["estado"] == "habilitada"


def test_planilla(c: TestClient) -> None:
    filas = [
        ["CUIT", "Titular", "Fecha de alta", "Descripción Servicio", "Calle", "N°", "Latitud",
         "Longitud", "eNB", "Altura"],
        [CUIT, "PRUEBA Uno", "1/9/2019", "Monoposte", "Calle A", 10, "-31.5414297", "-68.6228884",
         "PRB-1", 32],
        [CUIT, "PRUEBA Uno", "1/1/2019", "", "Calle B", "", "", "", "PRB-2", ""],
        ["30-1", "PRUEBA Mal", "", "", "Calle C", "", "", "", "PRB-3", ""],
    ]  # fmt: skip
    libro = armar_xlsx([Hoja("Estructuras", [[(v, 0) for v in f] for f in filas], [10] * 10)])
    cuerpo = {"nombre": "t.xlsx", "contenido_base64": base64.b64encode(libro).decode()}
    url = f"{API}/planilla"
    r = _ok(c.post(url, json=cuerpo, headers=_empresa()), 200)
    assert [f["codigo"] for f in r["nuevas"]] == ["PRB-1", "PRB-2"]
    assert (r["contribuyentes_nuevos"], len(r["con_problemas"])) == (1, 1)
    todo = {"q": "PRB-", "ver": "activas"}
    assert _ok(c.post(f"{API}/buscar", json=todo, headers=_empresa()), 200)["total"] == 0
    _ok(c.post(url, json=cuerpo | {"guardar": True}, headers=_empresa()), 200)
    lista = _ok(c.post(f"{API}/buscar", json=todo, headers=_empresa()), 200)
    assert [f["falta"] for f in lista["filas"]] == [
        ["Terreno o azotea"],
        ["Tipo", "Terreno o azotea", "Altura", "Ubicación en el mapa"],
    ]
    assert len(lista["puntos"]) == 1
    # Repetirla no duplica.
    r = _ok(c.post(url, json=cuerpo, headers=_empresa()), 200)
    assert (len(r["nuevas"]), r["repetidas"]) == (0, 2)
    assert c.post(url, json=cuerpo | {"guardar": True}, headers=_empresa()).status_code == 422


def _inspeccionar(c: TestClient, id_: str, cumple: bool, **otros: Any) -> Any:
    puntos = _ver(c, id_)["controles"]
    cuerpo = {
        "fecha": HOY.isoformat(),
        "inspector": "PRUEBA Inspector",
        "controles": [{"id": p["id"], "cumple": cumple} for p in puntos],
    }
    return c.post(f"{API}/{id_}/inspecciones", json=cuerpo | otros, headers=_empresa())


def test_habilitar_una_antena_nueva(c: TestClient) -> None:
    t = _titular(c)
    a = _antena(c, t)
    r = c.post(f"{API}/{a}/liquidar-habilitacion", headers=_empresa())
    assert r.status_code == 422 and "presupuesto" in r.json()["mensaje"]
    cuerpo = _ver(c, a)["antena"] | {"presupuesto": "50000000.50"}
    _ok(c.put(f"{API}/{a}", json=cuerpo, headers=_empresa()))
    _ok(c.post(f"{API}/{a}/liquidar-habilitacion", headers=_empresa()))
    cargos = {x["tipo"]: x for x in _ver(c, a)["cargos"]}
    assert cargos["habilitacion"]["importe"] == "3800000.00"
    assert cargos["obra"]["importe"] == "500000.01"  # 1 % del presupuesto
    boleta = _ok(_boleta(c, *(x["id"] for x in cargos.values())), 201)["id"]
    b = _ok(c.get(f"{API}/boletas/{boleta}", headers=_empresa()), 200)
    assert (b["importe"], b["nomenclatura"]) == ("4300000.01", "012345678900")
    assert _boleta(c, cargos["obra"]["id"]).status_code == 422  # ya tiene una para pagar
    # Rentas ve la misma boleta entre sus liquidaciones.
    r = c.get(f"/api/v1/rentas/liquidaciones/{boleta}", headers=_de("rentas"))
    assert _ok(r, 200)["numero"] == b["numero"]

    habilitar = {"fecha": HOY.isoformat()}
    assert c.post(f"{API}/{a}/habilitar", json=habilitar, headers=_empresa()).status_code == 403
    r = c.post(f"{API}/{a}/habilitar", json=habilitar, headers=_admin())
    assert r.status_code == 422 and "Seguro" in r.json()["mensaje"]
    for p in _ver(c, a)["papeles"]:
        _ok(c.post(f"{API}/{a}/papeles/{p['id']}", json=PDF, headers=_empresa()))
    malo = {"nombre": "x.pdf", "contenido_base64": base64.b64encode(b"MZ no").decode()}
    id_papel = _ver(c, a)["papeles"][0]["id"]
    assert c.post(f"{API}/{a}/papeles/{id_papel}", json=malo, headers=_empresa()).status_code == 422
    assert _inspeccionar(c, a, False).status_code == 422  # falta decir qué corregir
    _ok(_inspeccionar(c, a, False, observaciones="Falta un tensor", archivos=[PDF]))
    ficha = _ver(c, a)
    i = ficha["inspecciones"][0]
    assert i["conforme"] is False and len(i["archivos"]) == 1
    assert i["subsanar_hasta"] == (HOY + timedelta(days=30)).isoformat()
    archivo = c.get(f"{API}/archivos/{i['archivos'][0]['id']}", headers=_empresa())
    assert archivo.content.startswith(b"%PDF") and archivo.headers["cache-control"] == "no-store"
    assert "Una inspección conforme." in ficha["faltan_para_habilitar"]
    _ok(_inspeccionar(c, a, True))
    assert len(_ver(c, a)["faltan_para_habilitar"]) == 2  # los dos pagos

    dia = _caja(c)
    _ok(_cobrar(c, dia, boleta), 201)
    assert _ver(c, a)["faltan_para_habilitar"] == []
    _ok(c.post(f"{API}/{a}/habilitar", json=habilitar, headers=_admin()))
    # Paga también la inspección del mismo año.
    anual = next(x for x in _ver(c, a)["cargos"] if x["tipo"] == "anual")
    vence = max(date(HOY.year, 3, 31), HOY + timedelta(days=30))
    assert (anual["importe"], anual["vence_el"]) == ("2850000.00", vence.isoformat())
    r = c.post(f"{API}/boletas/{boleta}/anular", json={"motivo": "Error"}, headers=_admin())
    assert r.status_code == 422 and "recibo" in r.json()["mensaje"]


def test_deuda_vencida_y_boleta_con_interes(c: TestClient) -> None:
    t = _titular(c)
    a = _existente(c, t)
    al = HOY - timedelta(days=355)
    anio = al.year if al.year < HOY.year else HOY.year - 1
    al = min(al, HOY - timedelta(days=355))
    _ok(_deuda(c, a, anio, "1000000", al))
    assert _deuda(c, a, anio, "1", al).status_code == 422  # ese año ya está
    assert _deuda(c, a, HOY.year, "1", HOY).status_code == 422
    (x,) = _cuenta(c, t)["cargos"]
    assert (x["estado"], x["interes"]) == (
        "vencido",
        str((D(250000) * 355 / 365).quantize(D("0.01"))),
    )
    # La boleta lleva el interés hasta el día en que vence: 10 días más, un año justo.
    boleta = _ok(_boleta(c, x["id"]), 201)["id"]
    b = _ok(c.get(f"{API}/boletas/{boleta}", headers=_empresa()), 200)
    assert b["importe"] == "1250000.00"
    assert b["vence_el"] == (HOY + timedelta(days=10)).isoformat()
    # Vencida no se cobra y se puede hacer otra.
    _sql(
        [
            (
                "UPDATE rentas.liquidacion SET fecha = fecha - 40, vence_el = :v WHERE id = :id",
                {"v": HOY - timedelta(days=1), "id": boleta},
            )
        ]
    )
    dia = _caja(c)
    assert _cobrar(c, dia, boleta).status_code == 422
    otra = _ok(_boleta(c, x["id"]), 201)["id"]
    # La empresa no anula; el municipio sí, y lo adeudado queda libre.
    motivo = {"motivo": "Error de carga"}
    url = f"{API}/boletas/{otra}/anular"
    assert c.post(url, json=motivo, headers=_empresa()).status_code == 403
    r = c.post(f"{API}/cargos/{x['id']}/anular", json=motivo, headers=_admin())
    assert r.status_code == 422
    _ok(c.post(url, json=motivo, headers=_admin()))
    _ok(c.post(f"{API}/cargos/{x['id']}/anular", json=motivo, headers=_admin()))
    assert _cuenta(c, t)["vencida"] == "0.00"


def _plan(c: TestClient, cargos: list[str], **otros: Any) -> tuple[dict[str, Any], str]:
    cuerpo = {"cargos": cargos, "modalidad": "normal", "cuotas": 3} | otros
    p = _ok(c.post(f"{API}/planes/calcular", json=cuerpo, headers=_empresa()), 200)
    mal = cuerpo | {"total": "1"}
    assert c.post(f"{API}/planes", json=mal, headers=_empresa()).status_code == 422
    nuevo = cuerpo | {"total": p["total"]}
    return p, _ok(c.post(f"{API}/planes", json=nuevo, headers=_empresa()), 201)["id"]


def test_plan_de_pago(c: TestClient) -> None:
    t = _titular(c)
    a = _existente(c, t)
    al = HOY - timedelta(days=365)
    _ok(_deuda(c, a, al.year, "1000000", al))
    cargo = _cuenta(c, t)["cargos"][0]["id"]
    boleta = _ok(_boleta(c, cargo), 201)["id"]
    demas = {"cargos": [cargo], "modalidad": "normal", "cuotas": 25}
    assert c.post(f"{API}/planes/calcular", json=demas, headers=_empresa()).status_code == 422
    p, plan = _plan(c, [cargo])
    assert (p["capital"], p["interes_mora"], p["quita"]) == ("1000000.00", "250000.00", "0.00")
    assert sum(D(x["capital"]) for x in p["cuotas"]) == 1250000
    assert len(p["boletas"]) == 1  # la que estaba sin pagar se anula
    b = _ok(c.get(f"{API}/boletas/{boleta}", headers=_empresa()), 200)
    assert b["estado"] == "anulada"
    d = _cuenta(c, t)
    assert (d["cargos"][0]["estado"], d["vencida"]) == ("en_plan", "0.00")
    assert _boleta(c, cargo).status_code == 422

    v = _ok(c.get(f"{API}/planes/{plan}", headers=_empresa()), 200)
    cuota = v["cuotas"][0]
    dia = _caja(c)
    url = f"{API}/cuotas/{cuota['id']}/boleta"
    una = _ok(c.post(url, headers=_empresa()), 201)["id"]
    assert c.post(url, headers=_empresa()).status_code == 422
    assert (
        _ok(c.get(f"{API}/boletas/{una}", headers=_empresa()), 200)["importe"] == cuota["importe"]
    )
    _ok(_cobrar(c, dia, una), 201)
    v = _ok(c.get(f"{API}/planes/{plan}", headers=_empresa()), 200)
    assert (v["plan"]["pagadas"], v["cuotas"][0]["pagada"]) == (1, True)
    # Una cuota atrasada paga el 35 % anual desde su vencimiento.
    _sql(
        [
            (
                "UPDATE antenas.cuota SET vence_el = :v WHERE id = :id",
                {"v": HOY - timedelta(days=20), "id": v["cuotas"][1]["id"]},
            )
        ]
    )
    v = _ok(c.get(f"{API}/planes/{plan}", headers=_empresa()), 200)
    assert v["plan"]["situacion"] == "atrasado"
    atrasada = v["cuotas"][1]
    r = c.post(f"{API}/cuotas/{atrasada['id']}/boleta", headers=_empresa())
    b = _ok(c.get(f"{API}/boletas/{_ok(r, 201)['id']}", headers=_empresa()), 200)
    mora = (D(atrasada["importe"]) * 35 / 100 * 30 / 365).quantize(D("0.01"))
    assert D(b["importe"]) == D(atrasada["importe"]) + mora
    # La baja: la hace el municipio y queda como deuda solo el capital que falta.
    baja = {"motivo": "Dejó de pagar"}
    assert c.post(f"{API}/planes/{plan}/baja", json=baja, headers=_empresa()).status_code == 403
    _ok(c.post(f"{API}/planes/{plan}/baja", json=baja, headers=_admin()))
    saldo = next(x for x in _cuenta(c, t)["cargos"] if x["tipo"] == "saldo_plan")
    assert D(saldo["importe"]) == 1250000 - D(cuota["capital"])
    assert saldo["estado"] == "vencido"
    assert _ok(c.get(f"{API}/boletas/{b['id']}", headers=_empresa()), 200)["estado"] == "anulada"


def test_pago_contado_y_baja_sin_pagos(c: TestClient) -> None:
    t = _titular(c)
    a = _existente(c, t)
    al = HOY - timedelta(days=365)
    _ok(_deuda(c, a, al.year, "1000000", al))
    cargo = _cuenta(c, t)["cargos"][0]["id"]
    p, plan = _plan(c, [cargo], modalidad="contado")
    # 20 % menos de los intereses, no del capital.
    assert (p["quita"], p["total"], len(p["cuotas"])) == ("50000.00", "1200000.00", 1)
    _ok(c.post(f"{API}/planes/{plan}/baja", json={"motivo": "No pagó"}, headers=_admin()))
    (x,) = _cuenta(c, t)["cargos"]
    assert (x["estado"], x["interes"], x["plan"]) == ("vencido", "250000.00", None)
    # De otro contribuyente no se mezcla.
    t2 = _titular(c, OTRO_CUIT, "PRUEBA Otra SA")
    _ok(_deuda(c, _existente(c, t2), al.year, "10", al))
    otro = _cuenta(c, t2)["cargos"][0]["id"]
    assert _boleta(c, cargo, otro).status_code == 422


def test_inspeccion_anual_de_todas(c: TestClient) -> None:
    t = _titular(c)
    _existente(c, t)
    _existente(c, t, tipo="")
    _antena(c, t)  # en trámite: todavía no paga
    r = _ok(c.get(f"{API}/anual", headers=_empresa()), 200)
    mias = [x for x in r["renglones"] if x["titular"].startswith("PRUEBA")]
    assert [x["importe"] for x in mias] == ["2850000.00", None]
    assert "Falta el tipo" in mias[1]["problema"]
    assert c.post(f"{API}/anual", headers=_de("ajeno")).status_code == 403
    _ok(c.post(f"{API}/anual", headers=_empresa()), 200)
    assert len(_cuenta(c, t)["cargos"]) == 1
    r = _ok(c.get(f"{API}/anual", headers=_empresa()), 200)
    assert r["ya_liquidadas"] >= 1
    p = _ok(c.get(f"{API}/panel", headers=_empresa()), 200)
    assert p["cantidades"]["faltan"] >= 1 and p["cantidades"]["en_tramite"] >= 1
