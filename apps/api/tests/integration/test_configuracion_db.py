"""Datos fijos del municipio contra PostgreSQL real: se leen, pero no se pueden modificar."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c


def _auth(roles: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {emitir(CFG, roles)}"}


@pytest.mark.parametrize("clave", ["municipio_nombre", "municipio_provincia"])
def test_ni_el_administrador_puede_modificar_el_municipio(cliente: TestClient, clave: str) -> None:
    r = cliente.put(
        f"/api/v1/configuracion/parametros/{clave}",
        json={"valor": "Otro"},
        headers=_auth(["administrador"]),
    )
    assert r.status_code in (404, 405)
    assert cliente.get("/api/v1/publico/municipio").json()[clave] in ("Rivadavia", "San Juan")


def test_datos_publicos_sin_sesion(cliente: TestClient) -> None:
    r = cliente.get("/api/v1/publico/municipio")
    assert r.status_code == 200
    assert r.json() == {"municipio_nombre": "Rivadavia", "municipio_provincia": "San Juan"}
