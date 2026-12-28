"""Rentas contra PostgreSQL real: permisos, valores con vigencia, calculadora, liquidación de
aranceles y su cobro en la caja.

Datos de prueba identificables: oficinas «PRB..», integrantes `@prueba.test` y normas
«PRUEBA-…». Todo se borra al terminar y la configuración vuelve a como estaba.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.modules.rentas.domain.vigencia import fecha_de_trabajo
from tests.integration.test_bancos_caja_db import CAJA, _integrantes
from tests.integration.test_gasto_db import HOY, _admin, _de, _mesa, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.unit.test_caja_boleta import armar

pytestmark = pytest.mark.integration
API = "/api/v1/rentas"
CONFIG = "/api/v1/expedientes-config"
TRABAJO = fecha_de_trabajo(HOY)
OFICINAS = (("PRBRE", "rentas"), ("PRBCR", "consultarentas"), ("PRBOB", "obras"))


def _limpiar_rentas() -> None:
    liquidaciones = "SELECT id FROM rentas.liquidacion WHERE creada_por LIKE 'PRUEBA%'"
    _sql(
        [
            (f"DELETE FROM caja.liquidacion_cobrada WHERE liquidacion_id IN ({liquidaciones})", {}),
            (f"DELETE FROM rentas.liquidacion_linea WHERE liquidacion_id IN ({liquidaciones})", {}),
            ("DELETE FROM rentas.liquidacion WHERE creada_por LIKE 'PRUEBA%'", {}),
            (
                "UPDATE rentas.numerador n SET ultimo = COALESCE((SELECT max(numero) "
                "FROM rentas.liquidacion l WHERE l.anio = n.anio), 0)",
                {},
            ),
            ("DELETE FROM rentas.rubro_oficina WHERE oficina_codigo LIKE 'PRB%'", {}),
            ("DELETE FROM rentas.norma WHERE nombre LIKE 'PRUEBA-%'", {}),
        ]
    )


@pytest.fixture
def cliente(_cliente_base: TestClient) -> Iterator[TestClient]:  # noqa: F811
    cfg = _sql([("SELECT row_to_json(c) FROM rentas.configuracion c", {})])[0][0][0]
    _limpiar_rentas()
    yield _cliente_base
    _limpiar_rentas()
    _sql(
        [
            (
                "UPDATE rentas.configuracion SET oficina_rentas = :of, oficinas_consulta = :oc, "
                "redondeo = :r, orden_baldio = :b, aplica_tope = :t, dias_vencimiento = :d, "
                "comercio_carga = :cc, comercio_ve_deuda = :cd",
                {
                    "of": cfg["oficina_rentas"],
                    "oc": cfg["oficinas_consulta"],
                    "r": cfg["redondeo"],
                    "b": cfg["orden_baldio"],
                    "t": cfg["aplica_tope"],
                    "d": cfg["dias_vencimiento"],
                    "cc": cfg["comercio_carga"],
                    "cd": cfg["comercio_ve_deuda"],
                },
            )
        ]
    )


def _preparar(c: TestClient) -> None:
    for codigo, quien in OFICINAS:
        r = c.post(
            f"{CONFIG}/oficinas",
            json={"codigo": codigo, "nombre": f"PRUEBA-{quien}"},
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text
        r = c.post(
            f"{CONFIG}/integrantes",
            json={
                "oficina_codigo": codigo,
                "email": f"{quien}@prueba.test",
                "nombre": f"PRUEBA {quien}",
            },
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text
    assert _config(c, _admin()) == 200


def _config(c: TestClient, quien: dict[str, str], **cambios: object) -> int:
    cuerpo = {
        "oficina_rentas": "PRBRE",
        "oficinas_consulta": ["PRBCR"],
        "redondeo": "al_final",
        "orden_baldio": "tope_primero",
        "aplica_tope": False,
        "dias_vencimiento": 30,
        "comercio_carga": True,
        "comercio_ve_deuda": False,
    }
    return c.put(f"{API}/configuracion", json=cuerpo | cambios, headers=quien).status_code


def _inmueble(c: TestClient, fecha: str, **datos: object) -> dict[str, object]:
    r = c.post(
        f"{API}/calcular/inmueble",
        json={"fecha": fecha, "categoria": "B", **datos},
        headers=_de("consultarentas"),
    )
    return {"status": r.status_code, **r.json()}


def test_permisos_y_configuracion(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    rentas, consulta, ajeno = _de("rentas"), _de("consultarentas"), _de("ajeno")
    assert c.get(f"{API}/vigentes").status_code == 401
    for ruta in ("vigentes", "normas", "configuracion"):
        assert c.get(f"{API}/{ruta}", headers=ajeno).status_code == 403
        assert c.get(f"{API}/{ruta}", headers=consulta).status_code == 200
    r = c.post(
        f"{API}/calcular/inmueble", json={"fecha": "2027-01-04", "categoria": "B"}, headers=ajeno
    )
    assert r.status_code == 403
    a = c.get(f"{API}/acceso", headers=rentas).json()
    assert (a["ve"], a["opera"], a["configura"]) == (True, True, False)
    # Rentas cambia los criterios, pero las oficinas las elige el administrador.
    assert _config(c, rentas, redondeo="antes") == 200
    assert _config(c, rentas, oficinas_consulta=[]) == 403
    assert _config(c, consulta) == 403
    assert _config(c, _admin(), oficina_rentas="NOEXISTE") == 422
    # La consulta no opera.
    norma = {"nombre": "PRUEBA-x", "vigente_desde": "2090-01-01"}
    assert c.post(f"{API}/normas", json=norma, headers=consulta).status_code == 403
    ota = c.get(f"{API}/normas", headers=consulta).json()[-1]["id"]
    r = c.put(f"{API}/normas/{ota}/valores/utm", json={"valor": "1"}, headers=consulta)
    assert r.status_code == 403
    assert c.delete(f"{API}/normas/{ota}/valores/utm", headers=consulta).status_code == 403
    assert c.delete(f"{API}/normas/{ota}", headers=consulta).status_code == 403
    assert c.put(f"{API}/normas/{ota}", json=norma, headers=consulta).status_code == 403


def test_calculadora(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    r = _inmueble(c, "2027-01-04")
    assert r["total"] == "10400.00"
    antes = _inmueble(c, "2026-12-31")
    assert antes["status"] == 422
    assert "01/01/2027" in str(antes["mensaje"])
    r2 = c.post(
        f"{API}/calcular/comercio",
        json={
            "fecha": "2027-01-04",
            "regimen": "general",
            "zona": "A",
            "facturacion": "30.000.000",
        },
        headers=_de("rentas"),
    )
    assert r2.json()["total"] == "66500.00", r2.text
    r3 = c.post(
        f"{API}/calcular/arancel",
        json={
            "fecha": "2027-01-04",
            "codigo": "publicidad:avisos",
            "cantidades": ["2,3", "2", "1"],
        },
        headers=_de("rentas"),
    )
    assert r3.json()["total"] == "57000.00", r3.text
    r4 = c.post(
        f"{API}/calcular/arancel",
        json={"fecha": "2027-01-04", "codigo": "utm", "cantidades": []},
        headers=_de("rentas"),
    )
    assert r4.status_code == 422
    # Obra privada: 80 m² menos si es la primera y única vivienda familiar (artículo 42).
    obra = {
        "fecha": "2027-01-04",
        "codigo": "obra:privada",
        "cantidades": ["1.000.000", "220"],
    }
    for vivienda, esperado in (
        ({"vivienda_unica": True}, "1400000.00"),
        ({"vivienda_unica": True, "metros_construidos": "50"}, "1900000.00"),
        ({"vivienda_unica": False}, "2200000.00"),
    ):
        r5 = c.post(f"{API}/calcular/arancel", json=obra | vivienda, headers=_de("rentas"))
        assert r5.json()["total"] == esperado, r5.text
    r5 = c.post(f"{API}/calcular/arancel", json=obra, headers=_de("rentas"))
    assert r5.status_code == 422
    # El tope del 40 % corta solo si está activado.
    todas = {"responsable": True, "riva": True, "electronico": True}
    anual: dict[str, object] = {"pago": "anual", "bonificaciones": todas}
    assert _inmueble(c, "2027-01-04", **anual)["total"] == "73100.00"
    assert _config(c, _de("rentas"), aplica_tope=True) == 200
    assert _inmueble(c, "2027-01-04", **anual)["total"] == "75200.00"
    # El criterio de redondeo elegido en Configuración se respeta.
    bonif = {"responsable": True, "riva": True}
    assert _inmueble(c, "2027-01-04", categoria="C", bonificaciones=bonif)["total"] == "10900.00"
    assert _config(c, _de("rentas"), redondeo="antes") == 200
    assert _inmueble(c, "2027-01-04", categoria="C", bonificaciones=bonif)["total"] == "10944.00"


def test_normas_con_vigencia(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    h = _de("rentas")
    decreto = {"nombre": "PRUEBA-decreto", "vigente_desde": "2090-07-01"}
    r = c.post(f"{API}/normas", json=decreto, headers=h)
    assert r.status_code == 201, r.text
    norma = f"{API}/normas/{r.json()['id']}"
    assert c.post(f"{API}/normas", json=decreto, headers=h).status_code == 409
    # Solo cambia la UTM, y solo desde su fecha.
    datos = {"valor": "110", "articulo": "1"}
    assert c.put(f"{norma}/valores/utm", json=datos, headers=h).status_code == 204
    assert c.put(f"{norma}/valores/noexiste", json=datos, headers=h).status_code == 404
    assert c.put(f"{norma}/valores/utm", json={"valor": "0"}, headers=h).status_code == 422
    assert _inmueble(c, "2090-06-30")["total"] == "10400.00"
    assert _inmueble(c, "2090-07-01")["total"] == "12100.00"

    # Se confirma, aunque no tenga número, y queda cerrada.
    firme = decreto | {"confirmada": True}
    assert c.put(norma, json=firme, headers=h).status_code == 204
    assert c.put(f"{norma}/valores/utm", json=datos, headers=h).status_code == 422
    assert c.delete(f"{norma}/valores/utm", headers=h).status_code == 422
    assert c.delete(norma, headers=h).status_code == 422
    otra_fecha = firme | {"vigente_desde": "2090-08-01"}
    assert c.put(norma, json=otra_fecha, headers=h).status_code == 422

    # Copiar trae todos los valores; quitar uno devuelve el de la norma anterior.
    origen = c.get(f"{API}/normas", headers=h).json()[-1]
    copia = {"nombre": "PRUEBA-copia", "vigente_desde": "2091-01-01", "copiar_de": origen["id"]}
    nueva = f"{API}/normas/{c.post(f'{API}/normas', json=copia, headers=h).json()['id']}"
    assert c.get(f"{nueva}/valores", headers=h).json()["norma"]["cantidad"] == origen["cantidad"]
    assert _inmueble(c, "2091-01-01")["total"] == "10400.00"
    assert c.delete(f"{nueva}/valores/utm", headers=h).status_code == 204
    assert c.delete(f"{nueva}/valores/utm", headers=h).status_code == 404
    assert _inmueble(c, "2091-01-01")["total"] == "12100.00"
    assert c.delete(nueva, headers=h).status_code == 204
    assert c.get(f"{nueva}/valores", headers=h).status_code == 404

    acciones = {
        f[0]
        for f in _sql(
            [
                (
                    "SELECT accion FROM auditoria.evento WHERE entidad = 'norma' "
                    "AND ocurrido_en > now() - interval '5 minutes'",
                    {},
                )
            ]
        )[0]
    }
    assert {
        "rentas.norma_creada",
        "rentas.norma_modificada",
        "rentas.norma_borrada",
        "rentas.valor_guardado",
        "rentas.valor_quitado",
    } <= acciones


# --- Liquidación de aranceles y caja -----------------------------------------------------------

INMUEBLE = {"objeto": "inmueble", "objeto_numero": "01-23-456789-00"}
VECINO = {"contribuyente": "PRUEBA-Vecino Ficticio", "documento": "20-00000000-1"}
SELLADO = {"codigo": "admin:sellado", "cantidades": []}
AVISO = {"codigo": "publicidad:avisos", "cantidades": ["2,3", "2", "1"]}


def _emitir(c: TestClient, quien: str, *renglones: dict[str, Any], **otros: str) -> Any:
    return c.post(
        f"{API}/liquidaciones",
        json=VECINO | INMUEBLE | {"renglones": list(renglones)} | otros,
        headers=_de(quien),
    )


def _estado(c: TestClient, id_liq: str) -> dict[str, Any]:
    r = c.get(f"{API}/liquidaciones/{id_liq}", headers=_de("rentas"))
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_liquidar_aranceles(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    assert _config(c, _admin(), rubros={"administrativos": ["PRBOB"]}) == 200
    # Sin mandar los rubros, Rentas no puede borrarlos; con los mismos, cambia el plazo.
    assert _config(c, _de("rentas"), dias_vencimiento=10) == 403
    propios = {"administrativos": ["PRBOB"]}
    assert _config(c, _de("rentas"), dias_vencimiento=10, rubros=propios) == 200
    assert _config(c, _admin(), rubros={"inmuebles": ["PRBOB"]}) == 422
    assert _config(c, _admin(), rubros={"administrativos": ["NOEXISTE"]}) == 422
    assert _config(c, _admin(), dias_vencimiento=366, rubros=propios) == 422

    r = _emitir(c, "rentas", SELLADO, AVISO, referencia="  Expediente   ficticio ")
    assert r.status_code == 201, r.text
    ambos = r.json()
    d = _estado(c, ambos["id"])
    assert (d["importe"], d["estado"], d["recibo"]) == ("58900.00", "pendiente", None)
    assert d["documento"] == "20-00000000-1" and d["referencia"] == "Expediente ficticio"
    assert d["vence_el"] == (TRABAJO + timedelta(days=10)).isoformat()
    assert [x["importe"] for x in d["lineas"]] == ["1900.00", "57000.00"]
    assert (d["objeto"], d["objeto_numero"]) == ("inmueble", "012345678900")
    assert d["lineas"][1]["pasos"] and d["puede_anular"] is True
    assert d["numero"] == ambos["numero"] and d["numero"].endswith(f"/{TRABAJO.year}")

    obra = {
        "codigo": "obra:privada",
        "cantidades": ["1.000.000", "220"],
        "vivienda_unica": True,
    }
    r = _emitir(c, "rentas", obra)
    assert r.status_code == 201, r.text
    linea = _estado(c, r.json()["id"])["lineas"][0]
    assert linea["importe"] == "1400000.00"
    assert any("pagan 140 m²" in p["detalle"] for p in linea["pasos"])
    # Con 80 m² o menos no hay nada para cobrar, y sin decir si es la vivienda no se emite.
    assert _emitir(c, "rentas", obra | {"cantidades": ["1.000.000", "80"]}).status_code == 422
    assert _emitir(c, "rentas", obra | {"vivienda_unica": None}).status_code == 422

    # Otra oficina: solo sus rubros, y ve las que tienen alguno.
    assert _emitir(c, "obras", AVISO).status_code == 403
    assert _emitir(c, "consultarentas", SELLADO).status_code == 403
    assert _emitir(c, "ajeno", SELLADO).status_code == 403
    r = _emitir(c, "obras", SELLADO)
    assert r.status_code == 201, r.text
    propia = r.json()
    n1, n2 = (int(x["numero"][2:8]) for x in (ambos, propia))
    assert n2 == n1 + 2  # la de la obra va en el medio; los rechazados no saltean números
    r = _emitir(c, "rentas", AVISO)
    solo_publicidad = r.json()["id"]
    lista = c.get(f"{API}/liquidaciones", headers=_de("obras")).json()
    assert {x["id"] for x in lista["filas"]} == {ambos["id"], propia["id"]}
    url = f"{API}/liquidaciones/{solo_publicidad}"
    assert c.get(url, headers=_de("obras")).status_code == 404
    motivo = {"motivo": "PRUEBA mal cargada"}
    assert c.post(f"{url}/anular", json=motivo, headers=_de("obras")).status_code == 404
    # Lleva un arancel de otro rubro: la ve, pero no la anula.
    url = f"{API}/liquidaciones/{ambos['id']}"
    assert c.get(url, headers=_de("obras")).json()["puede_anular"] is False
    assert c.post(f"{url}/anular", json=motivo, headers=_de("obras")).status_code == 403
    assert c.get(url, headers=_de("ajeno")).status_code == 403
    assert c.get(f"{API}/liquidaciones", headers=_de("ajeno")).status_code == 403
    assert c.post(f"{url}/anular", json=motivo, headers=_de("consultarentas")).status_code == 403

    # Datos que faltan o no van.
    assert _emitir(c, "rentas").status_code == 422
    assert _emitir(c, "rentas", SELLADO, documento="123").status_code == 422
    assert _emitir(c, "rentas", SELLADO, contribuyente=" ").status_code == 422
    r = _emitir(c, "rentas", SELLADO, {"codigo": "publicidad:avisos", "cantidades": ["2"]})
    assert r.status_code == 422 and "Renglón 2" in r.json()["mensaje"]

    # Buscar por número, documento y estado; anular.
    def buscar(**p: str) -> set[str]:
        r = c.get(f"{API}/liquidaciones", params=p, headers=_de("rentas"))
        assert r.status_code == 200, r.text
        return {x["id"] for x in r.json()["filas"]}

    assert buscar(texto=f"{n1}/{TRABAJO.year}") == {ambos["id"]}
    assert buscar(texto="ficticio", estado="pendiente") >= {ambos["id"], propia["id"]}
    assert ambos["id"] in buscar(texto="20-00000000-1")
    assert buscar(texto="PRUEBA-nadie") == set()
    assert buscar(texto="012345678900", estado="pendiente") >= {ambos["id"], propia["id"]}
    r = _emitir(c, "rentas", AVISO, objeto="comercio", objeto_numero=" 45-b ")
    assert buscar(texto="45-B") == {r.json()["id"]}
    r = _emitir(c, "rentas", SELLADO, objeto="ninguno", objeto_numero="")
    assert r.status_code == 201, r.text
    assert _emitir(c, "rentas", SELLADO, objeto_numero="123").status_code == 422
    assert _emitir(c, "rentas", SELLADO, objeto="comercio", objeto_numero="").status_code == 422
    assert _emitir(c, "rentas", SELLADO, objeto="otro").status_code == 422
    propia_url = f"{API}/liquidaciones/{propia['id']}/anular"
    assert c.post(propia_url, json={"motivo": ""}, headers=_de("obras")).status_code == 422
    assert c.post(propia_url, json=motivo, headers=_de("obras")).status_code == 204
    assert c.post(propia_url, json=motivo, headers=_de("obras")).status_code == 422
    assert propia["id"] in buscar(estado="anulada")
    # El registro de eventos no lleva a nombre de quién va.
    eventos = _sql(
        [
            (
                "SELECT row_to_json(e)::text FROM auditoria.evento e "
                "WHERE entidad = 'liquidacion' AND ocurrido_en > now() - interval '5 minutes'",
                {},
            )
        ]
    )[0]
    assert eventos and not any("Ficticio" in f[0] or "20000000001" in f[0] for f in eventos)


def test_cobrar_liquidacion_en_la_caja(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    _integrantes()
    teso = _de("tesoreria")
    ids: dict[str, str] = {}
    for nombre, rubros in (("Sellados", ["administrativos"]), ("Publicidad", [])):
        r = c.post(
            f"{CAJA}/configuracion/conceptos",
            json={"nombre": f"PRUEBA-{nombre}", "rubros": rubros},
            headers=_admin(),
        )
        assert r.status_code == 201 and r.json()["rubros"] == rubros, r.text
        ids[nombre] = r.json()["id"]
    r = c.post(f"{CAJA}/configuracion/cajas", json={"nombre": "PRUEBA-Caja A"}, headers=teso)
    r = c.post(f"{CAJA}/cajas/{r.json()['id']}/abrir", json={"fondo_inicial": "0"}, headers=teso)
    assert r.status_code == 201, r.text
    dia = f"{CAJA}/dias/{r.json()['id']}"

    liq = _emitir(c, "rentas", SELLADO, SELLADO, AVISO).json()
    leer = f"{CAJA}/liquidaciones/leer"
    numero = {"numero": liq["numero"]}
    assert c.post(leer, json=numero, headers=_de("rentas")).status_code == 403
    r = c.post(leer, json=numero, headers=teso)
    assert r.status_code == 422 and "Publicidad" in r.json()["mensaje"]
    concepto = f"{CAJA}/configuracion/conceptos/{ids['Publicidad']}"
    cuerpo = {"nombre": "PRUEBA-Publicidad"}
    r = c.put(concepto, json=cuerpo | {"rubros": ["administrativos"]}, headers=_admin())
    assert r.status_code == 409 and "PRUEBA-Sellados" in r.json()["mensaje"]
    r = c.put(concepto, json=cuerpo | {"rubros": ["inmuebles"]}, headers=_admin())
    assert r.status_code == 422
    r = c.put(concepto, json=cuerpo | {"rubros": ["publicidad"]}, headers=_admin())
    assert r.status_code == 200, r.text
    # Sin mandar los rubros, quedan como estaban.
    assert c.put(concepto, json=cuerpo, headers=_admin()).json()["rubros"] == ["publicidad"]

    leida = c.post(leer, json=numero, headers=teso).json()
    assert leida["contribuyente"] == "PRUEBA-Vecino Ficticio"
    assert leida["objeto"] == "Nomenclatura catastral 012345678900"
    assert [(x["concepto"], x["importe"]) for x in leida["renglones"]] == [
        ("PRUEBA-Sellados", "3800.00"),
        ("PRUEBA-Publicidad", "57000.00"),
    ]
    # El lector escribe el código de barras del impreso: es la misma liquidación.
    barras = _estado(c, liq["id"])["codigo_barras"]
    assert c.post(leer, json={"numero": barras}, headers=teso).json() == leida
    mal = barras[:-1] + str((int(barras[-1]) + 1) % 10)
    for malo in ("999999/2020", "sin número", "", mal):
        assert c.post(leer, json={"numero": malo}, headers=teso).status_code == 422

    # Se cobra una sola vez, por el importe liquidado, y queda en el parte de caja.
    cobro = {"medio": "efectivo", **VECINO, "lineas": [], "liquidaciones": [liq["id"], liq["id"]]}
    r = c.post(f"{dia}/cobros", json=cobro | {"documento": ""}, headers=teso)
    assert r.status_code == 422
    r = c.post(f"{dia}/cobros", json=cobro, headers=teso)
    assert r.status_code == 201, r.text
    recibo = c.get(f"{CAJA}/recibos/{r.json()['id']}", headers=teso).json()
    assert recibo["importe"] == "60800.00"
    assert [x["importe"] for x in recibo["lineas"]] == ["3800.00", "57000.00"]
    assert liq["numero"] in recibo["lineas"][0]["detalle"]
    assert "Nomenclatura catastral 012345678900" in recibo["lineas"][0]["detalle"]
    r = c.post(f"{dia}/cobros", json=cobro, headers=teso)
    assert r.status_code == 422 and recibo["recibo"] in r.json()["mensaje"]
    assert "60800.00" in c.get(dia, headers=teso).text
    d = _estado(c, liq["id"])
    assert (d["estado"], d["recibo"], d["puede_anular"]) == ("cobrada", recibo["recibo"], False)
    anular = f"{API}/liquidaciones/{liq['id']}/anular"

    # Lo que ya pagó: con el CUIT o el DNI, según lo que ve cada oficina.
    debe = _emitir(c, "rentas", SELLADO, contribuyente="PRUEBA-Vecino Actualizado").json()

    def historial(quien: str, documento: str = "20-00000000-1") -> dict[str, Any]:
        r = c.post(f"{API}/personas/historial", json={"documento": documento}, headers=_de(quien))
        assert r.status_code == 200, r.text
        return dict(r.json())

    for quien, documento in (("rentas", "00000000"), ("consultarentas", "20-00000000-1")):
        h = historial(quien, documento)
        assert (h["nombre"], h["solo_propios"]) == ("PRUEBA-Vecino Actualizado", False)
        pago = next(x for x in h["pagos"] if x["recibo"] == recibo["recibo"])
        assert pago["importe"] == "60800.00" and len(pago["lineas"]) == 2
        assert [x["numero"] for x in h["pendientes"]] == [debe["numero"]]
    # Obras, sin rubros, no consulta; con uno, ve solo sus aranceles y no el resto del recibo.
    url = f"{API}/personas/historial"
    for quien in ("obras", "ajeno"):
        r = c.post(url, json={"documento": "00000000"}, headers=_de(quien))
        assert r.status_code == 403
    assert _config(c, _admin(), rubros={"administrativos": ["PRBOB"]}) == 200
    h = historial("obras")
    assert h["solo_propios"] is True
    assert [(x["recibo"], x["importe"]) for x in h["pagos"]] == [(recibo["recibo"], "3800.00")]
    assert liq["numero"] in h["pagos"][0]["lineas"][0]["detalle"]
    assert historial("rentas", "30-00000000-1")["pagos"] == []
    assert historial("obras", "9999999")["nombre"] == ""
    assert c.post(url, json={"documento": "12"}, headers=_de("rentas")).status_code == 422
    motivo = {"motivo": "PRUEBA de anulación"}
    assert c.post(anular, json=motivo, headers=_de("rentas")).status_code == 422
    # Al anular el cobro se libera; anulada, no se cobra.
    r = c.post(f"{dia}/cobros/{recibo['id']}/anular", json=motivo, headers=teso)
    assert r.status_code in (200, 204), r.text
    assert _estado(c, liq["id"])["estado"] == "pendiente"
    h = historial("rentas")
    assert recibo["recibo"] not in {x["recibo"] for x in h["pagos"]}
    assert {x["numero"] for x in h["pendientes"]} == {liq["numero"], debe["numero"]}
    assert c.post(anular, json=motivo, headers=_de("rentas")).status_code == 204
    r = c.post(f"{dia}/cobros", json=cobro, headers=teso)
    assert r.status_code == 422 and "anulada" in r.json()["mensaje"]

    # Vencida, tampoco.
    otra = _emitir(c, "rentas", SELLADO).json()
    _sql(
        [
            (
                "UPDATE rentas.liquidacion SET fecha = fecha - 40, vence_el = fecha - 10 "
                "WHERE id = :id",
                {"id": otra["id"]},
            )
        ]
    )
    assert _estado(c, otra["id"])["estado"] == "vencida"
    r = c.post(leer, json={"numero": otra["numero"]}, headers=teso)
    assert r.status_code == 422 and "venció" in r.json()["mensaje"]

    # Una boleta de sellado del sistema actual, con el valor de la ordenanza: propone el concepto.
    vto = HOY + timedelta(days=20)

    def propuesto(centavos: int, numero: int) -> str | None:
        codigo = armar(
            importe_centavos=centavos,
            anio=vto.year,
            dia_del_anio=vto.timetuple().tm_yday,
            boleta=numero,
        )
        r = c.post(f"{CAJA}/boletas/leer", json={"codigo": codigo}, headers=teso)
        assert r.status_code == 200, r.text
        return str(r.json()["concepto_id"])

    assert propuesto(190000, 9900301) == ids["Sellados"]
    assert propuesto(570000, 9900302) == ids["Sellados"]
    assert propuesto(191000, 9900303) != ids["Sellados"]
