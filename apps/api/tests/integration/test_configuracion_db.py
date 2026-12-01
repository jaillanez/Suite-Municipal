"""Configuración contra PostgreSQL real, con permisos y auditoría."""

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


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c


def _auth(roles: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {emitir(CFG, roles)}"}


def _eventos(clave: str) -> int:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        n = c.execute(
            text("SELECT count(*) FROM auditoria.evento WHERE entidad_id = :c"), {"c": clave}
        ).scalar_one()
    engine.dispose()
    return int(n)


def test_lista_parametros_con_sesion(cliente: TestClient) -> None:
    r = cliente.get("/api/v1/configuracion/parametros", headers=_auth(["usuario"]))
    assert r.status_code == 200
    claves = {p["clave"] for p in r.json()}
    assert {"municipio_nombre", "municipio_provincia"} <= claves


def test_usuario_sin_rol_administrador_no_puede_modificar(cliente: TestClient) -> None:
    r = cliente.put(
        "/api/v1/configuracion/parametros/municipio_provincia",
        json={"valor": "Otra"},
        headers=_auth(["usuario"]),
    )
    assert r.status_code == 403


def test_administrador_modifica_y_queda_auditado(cliente: TestClient) -> None:
    antes = _eventos("municipio_provincia")
    r = cliente.put(
        "/api/v1/configuracion/parametros/municipio_provincia",
        json={"valor": "  San   Juan (prueba) "},
        headers=_auth(["administrador"]),
    )
    assert r.status_code == 200
    assert r.json()["valor"] == "San Juan (prueba)"
    assert _eventos("municipio_provincia") == antes + 1
    # Vuelve al valor original (también queda auditado).
    r = cliente.put(
        "/api/v1/configuracion/parametros/municipio_provincia",
        json={"valor": "San Juan"},
        headers=_auth(["administrador"]),
    )
    assert r.status_code == 200
    assert _eventos("municipio_provincia") == antes + 2


def test_mismo_valor_no_genera_evento(cliente: TestClient) -> None:
    antes = _eventos("municipio_nombre")
    actual = cliente.get("/api/v1/publico/municipio").json()["municipio_nombre"]
    r = cliente.put(
        "/api/v1/configuracion/parametros/municipio_nombre",
        json={"valor": actual},
        headers=_auth(["administrador"]),
    )
    assert r.status_code == 200
    assert _eventos("municipio_nombre") == antes


@pytest.mark.parametrize(
    ("clave", "valor", "estado"),
    [
        ("municipio_nombre", "   ", 422),
        ("municipio_provincia", "x" * 61, 422),
        ("no_existe", "a", 404),
    ],
)
def test_valores_invalidos(cliente: TestClient, clave: str, valor: str, estado: int) -> None:
    r = cliente.put(
        f"/api/v1/configuracion/parametros/{clave}",
        json={"valor": valor},
        headers=_auth(["administrador"]),
    )
    assert r.status_code == estado
    assert r.json()["mensaje"]


def test_datos_publicos_sin_sesion(cliente: TestClient) -> None:
    r = cliente.get("/api/v1/publico/municipio")
    assert r.status_code == 200
    assert r.json() == {"municipio_nombre": "Rivadavia", "municipio_provincia": "San Juan"}
