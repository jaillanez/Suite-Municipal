"""El sitio comercio.rivadavia.gob.ar guardando en 1908, con el mismo contrato que ya usa.

Los campos que se controlan son los que leen sus pantallas (habilitacion, seguimiento y
verificar-habilitacion de suite-tarjeta).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.modules.habilitaciones.api import sitio_comercio
from tests.integration.test_habilitaciones_db import (
    API,
    PDF,
    CorreoDePrueba,
    _admin,
    _b64,
    _config,
    _de,
    _id_solicitud,
    _oficinas,
    _sql,
    cliente,
    correo,
)

__all__ = ["cliente", "correo"]  # pytest los toma como fixtures
pytestmark = pytest.mark.integration
SITIO = "/api/v1/sitio-comercio"
CODIGO = re.compile(r"SOL-[A-HJ-NP-TV-Z2-9]{4}-[A-HJ-NP-TV-Z2-9]{4}")


@pytest.fixture(autouse=True)
def _sin_topes_usados() -> Iterator[None]:
    sitio_comercio._usos.clear()
    yield
    sitio_comercio._usos.clear()


def _solicitud(**cambios: Any) -> dict[str, Any]:
    return {
        "propietario_nombre": "Ana",
        "propietario_apellido": "PRUEBA",
        "dni": "30.123.456",
        "nombre_fantasia": "PRUEBA-Kiosco",
        "razon_social": "PRUEBA-Sitio SRL",
        "calle": "PRUEBA-Cabot",
        "cardinal": "ESTE",
        "numero": "100",
        "nomenclatura_catastral": "04-1234-567890",
        "rubro": "PRUEBA rubro escrito a mano",
        "telefono": "2644000000",
        "email": "titular@prueba.test",
        "id_comercio": None,
        "apodo": "",
    } | cambios


def test_tramite_desde_el_sitio(cliente: TestClient, correo: CorreoDePrueba) -> None:
    c = cliente
    com = _de("comercio")
    _oficinas(c)
    assert _config(c, _admin(), oficina_comercio="PRBHC") == 200
    r = c.post(f"{API}/callejero", json={"nombre": "PRUEBA-Cabot", "cardinal": "ESTE"}, headers=com)
    assert r.status_code == 201, r.text
    assert {"nombre": "PRUEBA-Cabot", "cardinal": "ESTE"} in c.get(
        f"{SITIO}/solicitudes/calles", params={"q": "prueba cabot"}
    ).json()
    assert c.get(f"{SITIO}/solicitudes/calles", params={"q": "pr"}).json() == []

    # Se presenta sin papeles y con el rubro escrito a mano, como hoy en el sitio.
    r = c.post(f"{SITIO}/solicitudes", json=_solicitud())
    assert r.status_code == 201, r.text
    codigo = r.json()["codigo"]
    assert CODIGO.fullmatch(codigo) and r.json()["codigo_enviado_email"] is True
    assert codigo in correo.para("titular@prueba.test")[-1].texto
    seg = c.get(f"{SITIO}/solicitudes/seguimiento/{codigo.lower().replace('-', '')}").json()
    assert seg["codigo"] == codigo and seg["estado"] == "Recibida" and seg["documentos"] == []
    assert seg["nombre"] == "PRUEBA-Kiosco" and seg["domicilio"] == "PRUEBA-Cabot (Este) 100"
    assert "30123456" not in str(seg)

    # Los papeles van de a uno, con el nombre que dio la lista.
    pedidos = c.get(f"{SITIO}/solicitudes/documentos").json()
    obligatorios = [d["nombre"] for d in pedidos if d["obligatorio"]]
    assert obligatorios
    subir = f"{SITIO}/solicitudes/{codigo}/documento"

    def papel(nombre: str, datos: bytes = PDF, a: str = subir) -> Any:
        return c.post(
            a,
            json={"tipo": nombre, "nombre_archivo": "papel.pdf", "contenido_base64": _b64(datos)},
        )

    assert papel(obligatorios[0]).json() == {"nombre_archivo": "papel.pdf"}
    assert papel(obligatorios[0], b"no es un papel").status_code == 422
    assert papel("PRUEBA que no se pide").status_code == 422
    otro = f"{SITIO}/solicitudes/SOL-ZZZZ-ZZZZ/documento"
    assert papel(obligatorios[0], a=otro).status_code == 404
    assert papel(obligatorios[0], b"%PDF-" + b"0" * (8 * 1024 * 1024)).status_code == 422

    # Comercio la ve en su bandeja y pide lo que falta: el código sigue sirviendo.
    sid = _id_solicitud(c, "PRUEBA-Sitio SRL")
    assert c.post(f"{API}/solicitudes/{sid}/tomar", headers=com).status_code == 200
    falta = {"estado": "FALTA_DOCUMENTACION", "motivo": "Falta la boleta PRUEBA."}
    r = c.post(f"{API}/solicitudes/{sid}/estado", json=falta, headers=com)
    assert r.status_code == 200, r.text
    seg = c.get(f"{SITIO}/solicitudes/seguimiento/{codigo}").json()
    assert seg["estado"] == "Falta documentación" and seg["falta"] == "Falta la boleta PRUEBA."
    for nombre in obligatorios[1:]:
        assert papel(nombre).status_code == 200
    if len(obligatorios) == 1:
        assert papel(obligatorios[0]).status_code == 200
    seg = c.get(f"{SITIO}/solicitudes/seguimiento/{codigo}").json()
    assert seg["estado"] == "En revisión" and seg["falta"] == ""

    # Vencido no es lo mismo que desconocido: el proxy solo busca en Riva+ los desconocidos.
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET codigo_vence_en = now() - interval '1 day' "
                "WHERE id = :i",
                {"i": sid},
            )
        ]
    )
    assert c.get(f"{SITIO}/solicitudes/seguimiento/{codigo}").status_code == 410
    assert papel(obligatorios[0]).status_code == 410
    assert c.get(f"{SITIO}/solicitudes/seguimiento/SOL-ZZZZ-ZZZZ").status_code == 404


def test_datos_que_faltan_robots_y_topes(cliente: TestClient) -> None:
    c = cliente
    antes = _sql([("SELECT count(*) FROM habilitaciones.solicitud", {})])[0][0][0]
    r = c.post(f"{SITIO}/solicitudes", json=_solicitud(nomenclatura_catastral="123"))
    assert r.status_code == 422 and "catastral" in r.json()["mensaje"]
    # Un programa que llena el campo oculto recibe un código que no existe.
    r = c.post(f"{SITIO}/solicitudes", json=_solicitud(apodo="robot"))
    assert r.status_code == 201
    codigo = r.json()["codigo"]
    assert c.get(f"{SITIO}/solicitudes/seguimiento/{codigo}").status_code == 404
    assert _sql([("SELECT count(*) FROM habilitaciones.solicitud", {})])[0][0][0] == antes

    # Cinco por hora y por dirección. Inventar un salto anterior no lo esquiva.
    for n in range(4):
        c.post(
            f"{SITIO}/solicitudes",
            json=_solicitud(dni=""),
            headers={"X-Forwarded-For": f"10.0.0.{n}, 203.0.113.9"},
        )
    ip = {"X-Forwarded-For": "10.0.0.99, 203.0.113.9"}
    assert c.post(f"{SITIO}/solicitudes", json=_solicitud(dni=""), headers=ip).status_code == 422
    assert c.post(f"{SITIO}/solicitudes", json=_solicitud(dni=""), headers=ip).status_code == 429
    assert c.get(f"{SITIO}/habilitaciones/verificar/HAB-ZZZZ-ZZZZ").status_code == 404


def test_sugerencias_sin_datos_personales(cliente: TestClient) -> None:
    insertar = (
        "INSERT INTO habilitaciones.padron (id, inscripcion, cuit, razon_social, nombre_titular, "
        "nombre_fantasia, rubro, localidad, domicilio_declarado, domicilio_encontrado, "
        "revisar_domicilio, nomenclatura, telefono, instagram, facebook, web, whatsapp, "
        "investigado, posible_nuevo, origen, procedencia, busqueda, version, creado_en, "
        "actualizado_en) VALUES (gen_random_uuid(), :i, '30999999991', '', 'Titular Reservado', "
        "'Zapatería Pruebaxyz', 'Calzado', '', 'Calle 1', '', false, '', '', '', '', '', '', "
        "false, :p, 'PADRON', '{}', 'zapateria pruebaxyz', 1, now(), now())"
    )
    try:
        _sql([(insertar, {"i": "PRUEBA-S1", "p": False}), (insertar, {"i": "CAP-S2", "p": True})])
        r = cliente.get(f"{SITIO}/solicitudes/sugerencias", params={"q": "zapateria pruebaxyz"})
        assert r.status_code == 200, r.text
        assert [s["nombre"] for s in r.json()] == ["Zapatería Pruebaxyz"] * 2
        # Solo el inscripto se puede unir al padrón.
        assert [s["id_padron"] is not None for s in r.json()] == [True, False]
        assert "Reservado" not in r.text and "30999999991" not in r.text
    finally:
        borrar = "DELETE FROM habilitaciones.padron WHERE inscripcion IN ('PRUEBA-S1', 'CAP-S2')"
        _sql([(borrar, {})])
