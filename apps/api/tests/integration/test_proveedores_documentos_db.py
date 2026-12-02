"""Documentación exigida a proveedores contra PostgreSQL real: permisos, validación y auditoría.

Usa nombres con el prefijo "PRUEBA-" y un sufijo al azar: son datos de prueba identificables.
"""

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
RUTA = "/api/v1/proveedores/documentos-requeridos"


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c


def _auth(roles: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {emitir(CFG, roles)}"}


def _eventos(id_documento: str) -> list[str]:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        filas = c.execute(
            text(
                "SELECT accion FROM auditoria.evento WHERE entidad = 'documento_requerido' "
                "AND entidad_id = :i ORDER BY ocurrido_en"
            ),
            {"i": id_documento},
        ).scalars()
        resultado = list(filas)
    engine.dispose()
    return resultado


def _nombre() -> str:
    return f"PRUEBA-{uuid.uuid4().hex[:8]} constancia"


def _cuerpo(nombre: str, **cambios: object) -> dict[str, object]:
    datos: dict[str, object] = {
        "nombre": nombre,
        "descripcion": "Documento de prueba",
        "obligatorio": True,
        "exige_vencimiento": True,
    }
    datos.update(cambios)
    return datos


def test_sin_sesion_no_lista(cliente: TestClient) -> None:
    assert cliente.get(RUTA).status_code == 401


def test_usuario_lista_pero_no_crea(cliente: TestClient) -> None:
    assert cliente.get(RUTA, headers=_auth(["usuario"])).status_code == 200
    r = cliente.post(RUTA, json=_cuerpo(_nombre()), headers=_auth(["usuario"]))
    assert r.status_code == 403


def test_administrador_crea_modifica_y_desactiva_con_auditoria(cliente: TestClient) -> None:
    admin = _auth(["administrador", "usuario"])
    nombre = _nombre()
    r = cliente.post(RUTA, json=_cuerpo(nombre), headers=admin)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["activo"] is True
    assert doc["actualizado_por"] == "Persona De Prueba"

    r = cliente.put(
        f"{RUTA}/{doc['id']}",
        json=_cuerpo(nombre, obligatorio=False, activo=False),
        headers=admin,
    )
    assert r.status_code == 200
    assert r.json()["obligatorio"] is False
    assert r.json()["activo"] is False

    # Guardar sin cambios no genera un evento nuevo.
    cliente.put(
        f"{RUTA}/{doc['id']}",
        json=_cuerpo(nombre, obligatorio=False, activo=False),
        headers=admin,
    )
    assert _eventos(doc["id"]) == ["crear_documento_requerido", "modificar_documento_requerido"]

    listado = cliente.get(RUTA, headers=admin).json()
    assert any(d["id"] == doc["id"] and d["activo"] is False for d in listado)


def test_nombre_repetido_sin_importar_mayusculas(cliente: TestClient) -> None:
    admin = _auth(["administrador", "usuario"])
    nombre = _nombre()
    creado = cliente.post(
        RUTA, json=_cuerpo(nombre, obligatorio=False, activo=False), headers=admin
    )
    assert creado.status_code == 201
    r = cliente.post(RUTA, json=_cuerpo(nombre.upper()), headers=admin)
    assert r.status_code == 409
    assert r.json()["mensaje"] == "Ya existe un documento con ese nombre."


def test_validacion_y_documento_inexistente(cliente: TestClient) -> None:
    admin = _auth(["administrador", "usuario"])
    r = cliente.post(RUTA, json=_cuerpo("ab"), headers=admin)
    assert r.status_code == 422
    assert "al menos 3" in r.json()["mensaje"]
    r = cliente.put(f"{RUTA}/{uuid.uuid4()}", json=_cuerpo(_nombre()), headers=admin)
    assert r.status_code == 404


def test_la_app_no_puede_borrar_documentos() -> None:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        puede = c.execute(
            text(
                "SELECT has_table_privilege(current_user, "
                "'proveedores.documento_requerido', 'DELETE')"
            )
        ).scalar_one()
    engine.dispose()
    assert puede is False
