"""Alta, edición y baja de contribuyentes, inmuebles y comercios contra PostgreSQL real.

Datos ficticios: DNI 0000000X, nomenclaturas «99…» y nombres «PRUEBA…». Se borran al terminar.
"""

from __future__ import annotations

import base64
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import _integrantes
from tests.integration.test_gasto_db import HOY, _admin, _de, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.integration.test_rentas_db import API, _preparar
from tests.integration.test_rentas_db import cliente as _cliente_rentas  # noqa: F401
from tests.integration.test_rentas_fichas_db import DOS, INMUEBLES, PERSONAS, UNO, _solicitud
from tests.integration.test_rentas_fichas_db import cliente as cliente  # noqa: PLC0414
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_rentas_informes import padron

pytestmark = pytest.mark.integration

COMERCIOS = f"{API}/contribuyentes/comercios"
NUEVA = "990000000050"
VECINA = {
    "documento": "00000009",
    "apellido": "PRUEBA",
    "nombres": "VECINA",
    "celular": "264 4000000",
}
CALLE = {"calle": "Calle PRUEBA", "numero": "50"}
CASA = {"nomenclatura": NUEVA, "partes": CALLE, "tipo": "edificado", "categoria": "B"}
LOCAL = {
    "nombre": "PRUEBA Almacén",
    "rubro": "Almacén",
    "partes": {"calle": "Calle PRUEBA", "numero": "51"},
    "inicio_el": "2026-05-01",
    "numero": "PRUEBA-1",
}
PDF = {
    "descripcion": "Escritura",
    "nombre": "escritura prueba.pdf",
    "contenido": base64.b64encode(b"%PDF-1.7 prueba").decode(),
}


def _subir_padron(c: TestClient, quien: dict[str, str]) -> str:
    archivo = base64.b64encode(_xlsx([list(f) for f in padron()])).decode()
    r = c.post(f"{API}/informes", json={"archivo": archivo, "fecha": "2026-10-02"}, headers=quien)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_registro_completo(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _preparar(c)
    _integrantes()
    rentas, consulta, ajeno = _de("rentas"), _de("consultarentas"), _de("ajeno")

    # Carga solo Rentas o un administrador; consulta mira.
    for quien in (consulta, ajeno):
        assert c.post(PERSONAS, json=VECINA, headers=quien).status_code == 403
    assert c.post(PERSONAS, json={**VECINA, "apellido": ""}, headers=rentas).status_code == 422
    assert c.get(f"{API}/contribuyentes/listas", headers=consulta).status_code == 403
    r = c.post(PERSONAS, json=VECINA, headers=rentas)
    assert r.status_code == 201, r.text
    id_ = r.json()["id"]
    persona = f"{PERSONAS}/{id_}"
    # El mismo DNI, escrito como CUIT, es la misma persona.
    r = c.post(PERSONAS, json={**VECINA, "documento": "20-00000009-5"}, headers=rentas)
    assert r.status_code == 409 and "Ya hay un contribuyente" in r.json()["mensaje"], r.text

    def registro(url: str, quien: dict[str, str] = consulta) -> dict[str, Any]:
        r = c.get(f"{url}/registro", headers=quien)
        assert r.status_code == 200, r.text
        return dict(r.json())

    def ficha() -> dict[str, Any]:
        return dict(c.get(persona, headers=consulta).json())

    assert c.get(f"{persona}/registro", headers=ajeno).status_code == 403
    f = registro(persona)
    assert f["datos"]["version"] == 1 and f["puede_editar"] is False
    assert (ficha()["nombre"], ficha()["telefonos"]) == ("PRUEBA VECINA", ["264 4000000"])

    # Editar guarda lo anterior y lo nuevo; con una versión vieja no pisa.
    assert f["falta"] == ["Condición ante el IVA", "Domicilio real"]
    editada = {
        **VECINA,
        "documento": "20-00000009-5",
        "correo": "a@prueba.test",
        "condicion_iva": "monotributo",
        "categoria_monotributo": "C",
        "real": {"barrio": "PRUEBA", "manzana": "B", "casa": "3", "localidad": "Rivadavia"},
        "fiscal": CALLE,
        "version": 1,
    }
    assert c.put(f"{persona}/registro", json=editada, headers=consulta).status_code == 403
    assert c.put(f"{persona}/registro", json=editada, headers=rentas).status_code == 204
    assert c.put(f"{persona}/registro", json=editada, headers=rentas).status_code == 409
    f = registro(persona)
    assert f["datos"]["documento"] == "20-00000009-5"
    assert [x["que"] for x in f["cambios"]] == ["Modificación", "Alta"]
    assert f["falta"] == [] and f["datos"]["avisos"] is None
    assert f["datos"]["real"]["linea"] == "barrio PRUEBA, manzana B, casa 3, Rivadavia"
    campos = f["cambios"][0]["campos"]
    assert campos["Correo"] == ["", "a@prueba.test"]
    assert campos["Condición ante el IVA"] == ["", "Monotributo"]
    assert campos["Domicilio fiscal"] == ["", "Calle PRUEBA 50"]
    assert "Tarjeta RIVA+" not in campos
    # No se le puede poner el documento de otro contribuyente.
    otro = c.post(PERSONAS, json={**VECINA, "documento": "00000002"}, headers=rentas).json()["id"]
    r = c.put(f"{PERSONAS}/{otro}/registro", json={**VECINA, "version": 1}, headers=rentas)
    assert r.status_code == 409

    # Inmueble nuevo: queda a su nombre y se encuentra.
    r = c.post(f"{persona}/inmuebles", json=CASA, headers=consulta)
    assert r.status_code == 403
    assert c.post(f"{persona}/inmuebles", json=CASA, headers=rentas).status_code == 204
    assert c.post(f"{persona}/inmuebles", json=CASA, headers=rentas).status_code == 409
    assert [(x["nomenclatura"], x["domicilio"], x["categoria"]) for x in ficha()["inmuebles"]] == [
        (NUEVA, "Calle PRUEBA 50", "B")
    ]
    assert c.get(f"{INMUEBLES}/{NUEVA}", headers=consulta).status_code == 200
    for texto in (NUEVA, "calle prueba 50", "prueba vecina"):
        r = c.post(f"{API}/contribuyentes/buscar", json={"texto": texto}, headers=consulta)
        assert [(x["nomenclatura"], x["titular"]) for x in r.json()["filas"]] == [
            (NUEVA, "PRUEBA VECINA")
        ], texto

    # Uno del padrón se completa a mano. Volver a subir o borrar el informe no lo toca.
    informe = _subir_padron(c, rentas)
    assert (
        c.post(
            f"{persona}/inmuebles", json={**CASA, "nomenclatura": UNO}, headers=rentas
        ).status_code
        == 409
    )
    assert registro(f"{INMUEBLES}/{UNO}")["datos"] is None
    corregido = {
        "partes": {"calle": "Calle PRUEBA corregida", "barrio": "PRUEBA Barrio"},
        "tipo": "baldio",
        "distrito": "marquesado",
        "cloaca": False,
        "categoria": "C",
        "superficie": "250.50",
        "latitud": "-31.537500",
        "longitud": "-68.598000",
        "version": 0,
    }
    assert c.put(f"{INMUEBLES}/{UNO}/registro", json=corregido, headers=rentas).status_code == 204
    assert c.put(f"{INMUEBLES}/{UNO}/registro", json=corregido, headers=rentas).status_code == 409
    afuera = {**corregido, "latitud": "10", "version": 1}
    assert c.put(f"{INMUEBLES}/{UNO}/registro", json=afuera, headers=rentas).status_code == 422
    assert c.delete(f"{API}/informes/{informe}", headers=rentas).status_code == 204
    d = registro(f"{INMUEBLES}/{UNO}")["datos"]
    assert (d["partes"]["linea"], d["categoria"], d["latitud"], d["cloaca"]) == (
        "Calle PRUEBA corregida, barrio PRUEBA Barrio",
        "C",
        "-31.537500",
        False,
    )
    r = c.get(f"{API}/contribuyentes/listas", headers=rentas).json()
    assert "PRUEBA Barrio" in r["barrios"] and "Constancia de CUIT" in r["papeles"]
    _subir_padron(c, rentas)
    assert registro(f"{INMUEBLES}/{UNO}")["datos"] == d
    assert c.get(f"{INMUEBLES}/{DOS}/registro", headers=rentas).json()["datos"] is None

    # Comercio sin trámite en 1908, y otro unido a su habilitación, que no se repite.
    r = c.post(f"{persona}/comercios", json=LOCAL, headers=rentas)
    assert r.status_code == 201, r.text
    comercio = f"{COMERCIOS}/{r.json()['id']}"
    assert c.post(f"{persona}/comercios", json=LOCAL, headers=rentas).status_code == 409
    assert [(x["nombre"], x["numero"], x["encuadre"]) for x in ficha()["comercios"]] == [
        ("PRUEBA Almacén", "PRUEBA-1", "Monotributo, categoría C")
    ]
    _solicitud("00000009", DOS)
    por_unir = registro(persona, rentas)["por_unir"]
    assert [x["nombre"] for x in por_unir] == ["PRUEBA-Kiosco"]
    assert registro(persona)["por_unir"] == []  # consulta no carga
    unido = {
        "solicitud_id": por_unir[0]["id"],
        "regimen": "bebidas",
        "zona": "A",
        "ingresos": "1500000.50",
        "anuncios": [{"tipo": "led", "m2": "4", "cantidad": 2}],
        "mesas_m2": "12",
    }
    assert (
        c.post(f"{PERSONAS}/{otro}/comercios", json=unido, headers=rentas).status_code == 422
    )  # es de otra persona
    r = c.post(f"{persona}/comercios", json=unido, headers=rentas)
    assert r.status_code == 201, r.text
    assert c.post(f"{persona}/comercios", json=unido, headers=rentas).status_code == 409
    # Lo que ya dice Habilitaciones sale de ahí. Los papeles, solo para quien ve ese módulo.
    f = registro(f"{COMERCIOS}/{r.json()['id']}", _admin())
    assert (f["datos"]["nombre"], f["datos"]["nomenclatura"]) == ("PRUEBA-Kiosco", DOS)
    assert f["datos"]["ingresos"] == "1500000.50"
    assert f["datos"]["anuncios"][0]["linea"] == "Pantalla LED: 2 de 4 m²"
    assert f["encuadre"].endswith("cigarrillos, Zona A")
    assert f["falta"] == [
        "Inicio de actividades",
        "Fecha de inscripción municipal",
        "Superficie del local",
    ]
    assert f["estado_solicitud"] == "Recibida" and f["habilitacion"] is None
    assert [x["presentado"] for x in f["papeles"] if x["nombre"] == "Constancia de CUIT"] == [False]
    f = registro(f"{COMERCIOS}/{r.json()['id']}")
    assert (f["estado_solicitud"], f["papeles"]) == ("", [])
    for quien in (_admin(), consulta):
        f = c.get(persona, headers=quien).json()
        assert sorted(x["nombre"] for x in f["comercios"]) == ["PRUEBA Almacén", "PRUEBA-Kiosco"]
    d = c.get(f"{INMUEBLES}/{DOS}/movimientos", headers=_admin()).json()
    assert [x["nombre"] for x in d["comercios"]] == ["PRUEBA-Kiosco"]

    # Baja con fecha y motivo; el historial queda.
    baja = {"desde": HOY.isoformat(), "motivo": "Cerró"}
    for url in (persona, f"{INMUEBLES}/{UNO}", comercio):
        assert c.post(f"{url}/baja", json=baja, headers=consulta).status_code == 403
        assert c.post(f"{url}/baja", json={**baja, "motivo": ""}, headers=rentas).status_code == 422
        assert c.post(f"{url}/baja", json=baja, headers=rentas).status_code == 204
        assert c.post(f"{url}/baja", json=baja, headers=rentas).status_code == 422
        f = registro(url)
        assert (f["datos"]["baja_el"], f["cambios"][0]["que"]) == (HOY.isoformat(), "Baja")
        assert c.delete(f"{url}/baja", headers=rentas).status_code == 204
        assert registro(url)["datos"]["baja_el"] is None
    antes = {"desde": "2026-04-30", "motivo": "Cerró"}
    assert c.post(f"{comercio}/baja", json=antes, headers=rentas).status_code == 422
    # Un inmueble que solo está en el padrón no tiene qué dar de baja.
    assert c.post(f"{INMUEBLES}/{DOS}/baja", json=baja, headers=rentas).status_code == 422

    # Documentos de los tres.
    for url in (persona, f"{INMUEBLES}/{UNO}", comercio):
        assert c.post(f"{url}/documentos", json=PDF, headers=consulta).status_code == 403
        malo = {**PDF, "contenido": base64.b64encode(b"<script>").decode()}
        assert c.post(f"{url}/documentos", json=malo, headers=rentas).status_code == 422
        r = c.post(f"{url}/documentos", json=PDF, headers=rentas)
        assert r.status_code == 201, r.text
        (doc,) = registro(url)["documentos"]
        assert (doc["descripcion"], doc["tipo"]) == ("Escritura", "application/pdf")
        archivo = f"{API}/contribuyentes/documentos/{doc['id']}"
        assert c.get(archivo, headers=ajeno).status_code == 403
        r = c.get(f"{archivo}?ver=true", headers=consulta)
        assert r.content == b"%PDF-1.7 prueba"
        assert r.headers["content-disposition"].startswith("inline")
        assert c.get(archivo, headers=consulta).headers["content-disposition"].startswith("attach")
        assert c.delete(archivo, headers=consulta).status_code == 403
        assert c.delete(archivo, headers=rentas).status_code == 204
        assert c.get(archivo, headers=rentas).status_code == 404
        assert registro(url)["documentos"] == []
        assert registro(url)["cambios"][0]["que"] == "Quitó el documento «Escritura»"
    n = _sql([("SELECT count(*) FROM rentas.documento WHERE quitado_en IS NOT NULL", {})])
    assert n[0][0][0] >= 3  # quitar no borra

    # La auditoría general dice qué campos cambiaron, no los datos.
    n = _sql(
        [
            (
                "SELECT count(*) FILTER (WHERE datos::text ~ 'VECINA|00000009|a@prueba'), count(*) "
                "FROM auditoria.evento WHERE accion = 'rentas.registro_cambiado'",
                {},
            )
        ]
    )
    assert n[0][0][0] == 0 and n[0][0][1] > 0
