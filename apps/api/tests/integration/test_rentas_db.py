"""Rentas contra PostgreSQL real: permisos, valores con vigencia, normas y calculadora.

Datos de prueba identificables: oficinas «PRBRE» y «PRBCR», integrantes `@prueba.test` y normas
«PRUEBA-…» con vigencia en 2090. Todo se borra al terminar y la configuración vuelve a como estaba.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import _admin, _de, _mesa, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401

pytestmark = pytest.mark.integration
API = "/api/v1/rentas"
CONFIG = "/api/v1/expedientes-config"


def _limpiar_rentas() -> None:
    _sql([("DELETE FROM rentas.norma WHERE nombre LIKE 'PRUEBA-%'", {})])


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
                "redondeo = :r, orden_baldio = :b",
                {
                    "of": cfg["oficina_rentas"],
                    "oc": cfg["oficinas_consulta"],
                    "r": cfg["redondeo"],
                    "b": cfg["orden_baldio"],
                },
            )
        ]
    )


def _preparar(c: TestClient) -> None:
    for codigo, quien in (("PRBRE", "rentas"), ("PRBCR", "consultarentas")):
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
    assert r["sin_confirmar"] == ["OTA 2027"]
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
    # El criterio de redondeo elegido en Configuración se respeta.
    bonif = {"responsable": True, "riva": True}
    assert _inmueble(c, "2027-01-04", categoria="C", bonificaciones=bonif)["total"] == "10600.00"
    assert _config(c, _de("rentas"), redondeo="antes") == 200
    assert _inmueble(c, "2027-01-04", categoria="C", bonificaciones=bonif)["total"] == "10640.00"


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

    # Se confirma con el número y queda cerrada.
    assert c.put(norma, json=decreto | {"confirmada": True}, headers=h).status_code == 422
    firme = decreto | {"numero": "PRUEBA 1", "confirmada": True}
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
