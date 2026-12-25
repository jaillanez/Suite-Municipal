"""El registro que comparten Rentas y Comercio, contra PostgreSQL real: qué puede cada oficina.

Datos ficticios: DNI 0000000X, nomenclaturas «99…» y nombres «PRUEBA…». Se borran al terminar.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import _integrantes
from tests.integration.test_gasto_db import CONFIG, HOY, _admin, _de, _mesa, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.integration.test_rentas_db import API, SELLADO, _config, _emitir, _preparar, _rige_hoy
from tests.integration.test_rentas_db import cliente as _cliente_rentas  # noqa: F401
from tests.integration.test_rentas_fichas_db import DOS, INMUEBLES, PERSONAS, UNO, _solicitud
from tests.integration.test_rentas_fichas_db import cliente as _cliente_fichas  # noqa: F401
from tests.integration.test_rentas_registro_db import CASA, COMERCIOS, LOCAL, NUEVA, PDF, VECINA
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_rentas_informes import cuenta, padron, planes

pytestmark = pytest.mark.integration

HABILITACIONES = "/api/v1/habilitaciones"


@pytest.fixture
def cliente(_cliente_fichas: TestClient) -> Iterator[TestClient]:  # noqa: F811
    antes = _sql([("SELECT oficina_comercio FROM habilitaciones.configuracion", {})])[0][0][0]
    yield _cliente_fichas
    _sql([("UPDATE habilitaciones.configuracion SET oficina_comercio = :o", {"o": antes})])


def _comercio(c: TestClient) -> dict[str, str]:
    """Una oficina de Comercio que no es de Rentas ni la consulta."""
    r = c.post(
        f"{CONFIG}/oficinas", json={"codigo": "PRBCO", "nombre": "PRUEBA-comercio"}, headers=_mesa()
    )
    assert r.status_code == 201, r.text
    r = c.post(
        f"{CONFIG}/integrantes",
        json={"oficina_codigo": "PRBCO", "email": "comercio@prueba.test", "nombre": "PRUEBA com"},
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    _sql([("UPDATE habilitaciones.configuracion SET oficina_comercio = 'PRBCO'", {})])
    return _de("comercio")


def test_registro_compartido(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    _integrantes()
    _rige_hoy(c)
    rentas, ajeno = _de("rentas"), _de("ajeno")
    comercio = _comercio(c)
    for filas in (padron(), cuenta(), planes()):
        archivo = base64.b64encode(_xlsx([list(f) for f in filas])).decode()
        cuerpo = {"archivo": archivo, "fecha": "2026-10-02"}
        assert c.post(f"{API}/informes", json=cuerpo, headers=rentas).status_code == 201

    a = c.get(f"{API}/acceso", headers=comercio).json()
    assert (a["ve"], a["ve_contribuyentes"], a["ve_registro"]) == (False, False, True)
    assert (a["edita_contribuyentes"], a["edita_comercios"]) == (True, True)
    assert (a["edita_inmuebles"], a["ve_deuda"]) == (False, False)

    # Lo que carga una oficina lo ve la otra: es la misma persona.
    r = c.post(PERSONAS, json=VECINA, headers=comercio)
    assert r.status_code == 201, r.text
    persona = f"{PERSONAS}/{r.json()['id']}"
    assert c.post(PERSONAS, json=VECINA, headers=rentas).status_code == 409
    r = c.post(f"{persona}/comercios", json=LOCAL, headers=comercio)
    assert r.status_code == 201, r.text
    local = f"{COMERCIOS}/{r.json()['id']}"
    segundo = {**LOCAL, "nombre": "PRUEBA Bazar", "rubro": "Bazar", "numero": "PRUEBA-2"}
    assert c.post(f"{persona}/comercios", json=segundo, headers=comercio).status_code == 201

    # Los inmuebles los carga Rentas; Comercio los ve en la ficha.
    assert c.post(f"{persona}/inmuebles", json=CASA, headers=comercio).status_code == 403
    assert c.post(f"{persona}/inmuebles", json=CASA, headers=rentas).status_code == 204
    assert c.put(f"{persona}/inmuebles/{UNO}", headers=comercio).status_code == 403
    assert c.put(f"{persona}/inmuebles/{UNO}", headers=rentas).status_code == 204
    r = c.put(f"{INMUEBLES}/{NUEVA}/registro", json={**CASA, "version": 1}, headers=comercio)
    assert r.status_code == 403
    titular = {"documento": "00000009"}
    r = c.post(f"{INMUEBLES}/{DOS}/titular", json=titular, headers=comercio)
    assert r.status_code == 403

    def ficha(quien: dict[str, str]) -> dict[str, Any]:
        r = c.get(persona, headers=quien)
        assert r.status_code == 200, r.text
        return dict(r.json())

    liq = _emitir(
        c, "rentas", SELLADO, contribuyente="PRUEBA", documento="00000009", objeto_numero=DOS
    ).json()
    f = ficha(comercio)
    assert len(f["comercios"]) == 2
    assert {x["nomenclatura"] for x in f["inmuebles"]} == {UNO, NUEVA}
    # Sin permiso, nada que hable de la deuda.
    assert f["ve_deuda"] is False
    assert f["planes"] == f["tramites"] == f["pagos"] == []
    assert {(x["planes"], x["impagas"], x["cuotas"]) for x in f["inmuebles"]} == {(0, 0, None)}
    assert {x["que"] for x in f["movimientos"]} == {"Comercio"}
    i = c.get(f"{INMUEBLES}/{UNO}", headers=comercio).json()
    assert i["inmueble"] and i["planes"] == i["cuotas"] == [] and i["cuenta_al"] is None
    d = c.get(f"{INMUEBLES}/{DOS}/movimientos", headers=comercio).json()
    assert d["tramites"] == [] and d["ve_deuda"] is False
    r = c.post(f"{API}/contribuyentes/buscar", json={"texto": UNO}, headers=comercio)
    assert [(x["planes"], x["con_cuenta"]) for x in r.json()["filas"]] == [(0, False)]
    solo = {"texto": "", "solo_con_cuenta": True}
    assert c.post(f"{API}/contribuyentes/buscar", json=solo, headers=comercio).status_code == 403
    for ruta in ("contribuyentes/planes", "contribuyentes/resumen", "informes", "liquidaciones"):
        assert c.get(f"{API}/{ruta}", headers=comercio).status_code == 403, ruta
    assert c.get(f"{API}/liquidaciones/{liq['id']}", headers=comercio).status_code == 403
    r = c.post(f"{API}/personas/historial", json=titular, headers=comercio)
    assert r.status_code == 403
    f = ficha(rentas)
    assert f["ve_deuda"] and len(f["planes"]) == 1 and len(f["tramites"]) == 1

    # Documentos: cada uno en lo que carga. La baja del contribuyente es de Rentas.
    assert c.post(f"{persona}/documentos", json=PDF, headers=comercio).status_code == 201
    r = c.post(f"{INMUEBLES}/{NUEVA}/documentos", json=PDF, headers=rentas)
    escritura = f"{API}/contribuyentes/documentos/{r.json()['id']}"
    assert c.post(f"{INMUEBLES}/{NUEVA}/documentos", json=PDF, headers=comercio).status_code == 403
    assert c.get(escritura, headers=comercio).status_code == 200
    assert c.delete(escritura, headers=comercio).status_code == 403
    assert c.delete(escritura, headers=ajeno).status_code == 403
    baja = {"desde": HOY.isoformat(), "motivo": "PRUEBA cierre"}
    assert c.post(f"{persona}/baja", json=baja, headers=comercio).status_code == 403
    assert c.post(f"{local}/baja", json=baja, headers=comercio).status_code == 204
    assert c.delete(f"{local}/baja", headers=comercio).status_code == 204

    # Propietarios y comercios, con los que están solo en Habilitaciones.
    _solicitud("00000002", DOS)

    def buscar(que: str, texto: str, quien: dict[str, str]) -> list[dict[str, Any]]:
        r = c.post(f"{API}/contribuyentes/{que}", json={"texto": texto}, headers=quien)
        assert r.status_code == 200, r.text
        return [x for x in r.json()["filas"] if "PRUEBA" in x["nombre"]]

    assert [
        (x["nombre"], x["documento"], x["comercios"], x["inmuebles"])
        for x in buscar("propietarios", "", comercio)
    ] == [("PRUEBA VECINA", "00000009", 2, 2), ("PRUEBA VECINO", "00000002", 1, 0)]
    # Con texto aparece también quien todavía no tiene comercio.
    assert ("PRUEBA SUSCRIPTORA", 0) in {
        (x["nombre"], x["comercios"]) for x in buscar("propietarios", "suscriptora", comercio)
    }
    # Rentas no entra a Habilitaciones: ve solo los inscriptos.
    assert len(buscar("propietarios", "", rentas)) == 1
    todos = [x["nombre"] for x in buscar("comercios/buscar", "", comercio)]
    assert todos == ["PRUEBA Almacén", "PRUEBA Bazar", "PRUEBA-Kiosco"]
    for texto, esperado in (
        ("bazar", ["PRUEBA Bazar"]),
        ("PRUEBA-1", ["PRUEBA Almacén"]),
        ("vecina almac", ["PRUEBA Almacén"]),
        ("20-00000009-5", ["PRUEBA Almacén", "PRUEBA Bazar"]),
        ("00000002", ["PRUEBA-Kiosco"]),
        ("100%", []),
    ):
        assert [x["nombre"] for x in buscar("comercios/buscar", texto, comercio)] == esperado, texto
    for que in ("propietarios", "comercios/buscar"):
        r = c.post(f"{API}/contribuyentes/{que}", json={"texto": ""}, headers=ajeno)
        assert r.status_code == 403
    assert c.get(f"{HABILITACIONES}/inspecciones", headers=rentas).status_code == 403
    assert c.get(f"{HABILITACIONES}/inspecciones", headers=comercio).status_code == 200

    # Lo que puede Comercio lo elige un administrador.
    assert _config(c, rentas, comercio_ve_deuda=True) == 403
    assert _config(c, _admin(), comercio_carga=False, comercio_ve_deuda=True) == 200
    f = ficha(comercio)
    assert f["ve_deuda"] and len(f["planes"]) == 1 and len(f["tramites"]) == 1
    assert c.get(f"{INMUEBLES}/{UNO}", headers=comercio).json()["cuotas"]
    assert c.post(f"{persona}/comercios", json=LOCAL, headers=comercio).status_code == 403
    assert (
        c.put(f"{persona}/registro", json={**VECINA, "version": 1}, headers=comercio).status_code
        == 403
    )
    assert c.post(f"{local}/baja", json=baja, headers=comercio).status_code == 403
