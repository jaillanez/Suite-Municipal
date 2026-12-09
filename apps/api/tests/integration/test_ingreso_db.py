"""Ingreso con DNI y contraseña (Riva+ simulado y usuarios de prueba) contra PostgreSQL real.

Datos ficticios: DNI 99000001-99000009 (usuarios de prueba) y 98xxxxxx (Riva+ simulado). Al
terminar se borran los usuarios 98xxxxxx y los intentos fallidos que se crearon.
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Iterator
from datetime import timedelta

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from http_message_signatures import HTTPMessageVerifier, HTTPSignatureKeyResolver, algorithms
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.domain.ingreso import IdentidadNoDisponible, IngresoLimitado
from municipal.modules.identidad.infrastructure.verificadores import (
    COMPONENTES,
    ETIQUETA,
    VerificadorRivaplus,
)
from municipal.modules.identidad.usuarios_prueba import cargar

pytestmark = pytest.mark.integration

PRIVADA = Ed25519PrivateKey.generate()
PRIVADA_B64 = base64.b64encode(PRIVADA.private_bytes_raw()).decode()
API_KEY = "clave-de-prueba-de-1908"
DNI_RIVA = "98000001"
CLAVE_RIVA = "Clave-Riva-Prueba-1"


class _Resolver(HTTPSignatureKeyResolver):
    def resolve_public_key(self, key_id: str):  # type: ignore[no-untyped-def]
        assert key_id == "gestion-1908"
        return PRIVADA.public_key()


def _riva_falso(pedidos: list[dict[str, object]]) -> httpx.MockTransport:
    """Simula el endpoint de Riva+ verificando la firma con la MISMA librería que usa Riva+."""

    def manejar(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == f"ApiKey {API_KEY}"
        HTTPMessageVerifier(
            signature_algorithm=algorithms.ED25519, key_resolver=_Resolver()
        ).verify(
            request,
            body=request.content,
            max_age=timedelta(seconds=90),
            expect_tag=ETIQUETA,
            require_components=COMPONENTES,
        )
        cuerpo = json.loads(request.content)
        pedidos.append(cuerpo)
        if cuerpo["dni"] == "98000099":
            return httpx.Response(429, headers={"Retry-After": "30"})
        if cuerpo["dni"] == "98000098":
            return httpx.Response(500)
        if cuerpo == {"dni": DNI_RIVA, "password": CLAVE_RIVA}:
            return httpx.Response(
                200,
                json={
                    "valido": True,
                    "persona": {
                        "id": "0f6a2c1e-0000-4000-8000-000000000001",
                        "nombre": "Persona",
                        "apellido": "De Riva Ficticia",
                        "email": "Persona.Riva@Ejemplo.test",
                        "email_verificado": True,
                    },
                },
            )
        return httpx.Response(200, json={"valido": False})

    return httpx.MockTransport(manejar)


def _cfg(**cambios: object) -> Settings:
    base = get_settings()
    return base.model_copy(
        update={
            "usuarios_prueba": True,
            "rivaplus_url": "https://rivaplus.test/api/integracion/v1/gestion/verificar-credencial",
            "rivaplus_api_key": SecretStr(API_KEY),
            "rivaplus_clave_privada": SecretStr(PRIVADA_B64),
            **cambios,
        }
    )


def _limpiar() -> None:
    engine = create_engine(str(get_settings().database_migrator_url))
    hashes = [hashlib.sha256(f"98{n:06d}".encode()).hexdigest() for n in range(100)]
    hashes += [hashlib.sha256(f"99{n:06d}".encode()).hexdigest() for n in range(100)]
    with engine.begin() as cx:
        cx.execute(text("DELETE FROM identidad.usuario WHERE dni LIKE '98%'"))
        cx.execute(
            text("DELETE FROM identidad.intento_fallido WHERE dni_hash = ANY(:h)"), {"h": hashes}
        )
        cx.execute(
            text(
                "UPDATE identidad.usuario SET activo = true, "
                "roles = ARRAY['usuario','contabilidad'] WHERE dni = '99000004'"
            )
        )
    engine.dispose()


@pytest.fixture
def pedidos() -> list[dict[str, object]]:
    return []


@pytest.fixture
def cliente(
    pedidos: list[dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    cargar()
    _limpiar()
    cfg = _cfg(administradores_dni=["98000002"])
    transporte = _riva_falso(pedidos)
    original = VerificadorRivaplus.__init__

    def con_transporte(self, settings, transporte_=None):  # type: ignore[no-untyped-def]
        original(self, settings, transporte)

    monkeypatch.setattr(VerificadorRivaplus, "__init__", con_transporte)
    app = crear_app(cfg)
    app.dependency_overrides[get_settings] = lambda: cfg
    with TestClient(app) as c:
        yield c
    _limpiar()


def _ingresar(c: TestClient, dni: str, clave: str) -> httpx.Response:
    return c.post("/api/v1/sesion/ingresar", json={"dni": dni, "password": clave})


def _bearer(r: httpx.Response) -> dict[str, str]:
    return {"Authorization": f"Bearer {r.json()['acceso']}"}


def test_usuario_de_prueba_entra_con_sus_roles(cliente: TestClient) -> None:
    r = _ingresar(cliente, "99.000.004", "Prueba-Contador-2026")
    assert r.status_code == 200
    s = cliente.get("/api/v1/sesion", headers=_bearer(r)).json()
    assert s["roles"] == ["contabilidad", "usuario"]
    assert s["email"] == "contador.prueba@rivadavia.test"


def test_clave_incorrecta_no_dice_que_fallo_y_frena_a_los_5(cliente: TestClient) -> None:
    for _ in range(5):
        r = _ingresar(cliente, "99000004", "otra")
        assert r.status_code == 401
        assert "DNI o contraseña incorrectos" in r.json()["mensaje"]
    r = _ingresar(cliente, "99000004", "Prueba-Contador-2026")
    assert r.status_code == 429
    assert int(r.headers["retry-after"]) > 0


def test_dni_inexistente_responde_igual_que_clave_incorrecta(cliente: TestClient) -> None:
    assert (
        _ingresar(cliente, "99000077", "x").json()["mensaje"]
        == (_ingresar(cliente, "99000004", "x").json()["mensaje"])
    )


def test_persona_de_riva_entra_y_queda_sin_acceso_hasta_que_le_den_roles(
    cliente: TestClient, pedidos: list[dict[str, object]]
) -> None:
    r = _ingresar(cliente, DNI_RIVA, CLAVE_RIVA)
    assert r.status_code == 200, r.text
    assert pedidos == [{"dni": DNI_RIVA, "password": CLAVE_RIVA}]
    assert cliente.get("/api/v1/sesion", headers=_bearer(r)).status_code == 403

    admin = _bearer(_ingresar(cliente, "99000001", "Prueba-Admin-2026"))
    usuarios = cliente.get("/api/v1/usuarios", headers=admin).json()
    nuevo = next(u for u in usuarios if u["nombre"] == "Persona De Riva Ficticia")
    assert nuevo["dni"] == "98.***.001"
    assert nuevo["email"] == "persona.riva@ejemplo.test"
    assert nuevo["ingreso"] is True
    m = cliente.put(
        f"/api/v1/usuarios/{nuevo['id']}",
        json={"roles": ["usuario", "expedientes"], "activo": True},
        headers=admin,
    )
    assert m.status_code == 200
    # Al renovar se releen los roles.
    nueva = cliente.post("/api/v1/sesion/renovar", json={"renovacion": r.json()["renovacion"]})
    assert nueva.status_code == 200
    s = cliente.get("/api/v1/sesion", headers=_bearer(nueva)).json()
    assert s["roles"] == ["expedientes", "usuario"]


def test_riva_dice_no_valido(cliente: TestClient) -> None:
    assert _ingresar(cliente, DNI_RIVA, "mala").status_code == 401


def test_riva_caido_o_limitado(cliente: TestClient) -> None:
    assert _ingresar(cliente, "98000098", "x").status_code == 503
    r = _ingresar(cliente, "98000099", "x")
    assert r.status_code == 429 and r.headers["retry-after"] == "30"


def test_administrador_fijo_por_dni(cliente: TestClient) -> None:
    # 98000002 no está en Riva+ simulado: probamos con alta previa y el verificador de prueba
    # no aplica (no es 99). Se agrega con el administrador y se ve marcado como fijo.
    admin = _bearer(_ingresar(cliente, "99000001", "Prueba-Admin-2026"))
    r = cliente.post(
        "/api/v1/usuarios",
        json={"dni": "98000002", "nombre": "Ricarda Ficticia", "roles": []},
        headers=admin,
    )
    assert r.status_code == 201
    assert r.json()["administrador_fijo"] is True
    assert r.json()["ingreso"] is False
    repetido = cliente.post(
        "/api/v1/usuarios",
        json={"dni": "98.000.002", "nombre": "Otra", "roles": []},
        headers=admin,
    )
    assert repetido.status_code == 422


def test_desactivar_corta_la_renovacion_y_el_ingreso(cliente: TestClient) -> None:
    contador = _ingresar(cliente, "99000004", "Prueba-Contador-2026")
    admin = _bearer(_ingresar(cliente, "99000001", "Prueba-Admin-2026"))
    fila = next(
        u
        for u in cliente.get("/api/v1/usuarios", headers=admin).json()
        if u["email"] == "contador.prueba@rivadavia.test"
    )
    cliente.put(
        f"/api/v1/usuarios/{fila['id']}",
        json={"roles": ["usuario"], "activo": False},
        headers=admin,
    )
    renovar = cliente.post(
        "/api/v1/sesion/renovar", json={"renovacion": contador.json()["renovacion"]}
    )
    assert renovar.status_code == 401
    assert _ingresar(cliente, "99000004", "Prueba-Contador-2026").status_code == 403


def test_administrador_no_se_quita_a_si_mismo(cliente: TestClient) -> None:
    admin_r = _ingresar(cliente, "99000001", "Prueba-Admin-2026")
    admin = _bearer(admin_r)
    yo = cliente.get("/api/v1/sesion", headers=admin).json()["id"]
    r = cliente.put(
        f"/api/v1/usuarios/{yo}", json={"roles": ["usuario"], "activo": True}, headers=admin
    )
    assert r.status_code == 422


def test_solo_el_administrador_ve_usuarios(cliente: TestClient) -> None:
    mesa = _bearer(_ingresar(cliente, "99000007", "Prueba-Mesa-2026"))
    assert cliente.get("/api/v1/usuarios", headers=mesa).status_code == 403
    assert cliente.get("/api/v1/usuarios").status_code == 401


def test_usuarios_de_prueba_apagados_van_a_riva(pedidos: list[dict[str, object]]) -> None:
    import asyncio

    from municipal.modules.identidad.application.ingreso import verificador_para

    cfg = _cfg(usuarios_prueba=False)
    v = verificador_para(cfg, None, "99000001")  # type: ignore[arg-type]
    assert isinstance(v, VerificadorRivaplus)
    sin_config = VerificadorRivaplus(cfg.model_copy(update={"rivaplus_url": ""}))
    with pytest.raises(IdentidadNoDisponible):
        asyncio.run(sin_config.verificar("20123456", "x"))
    assert IngresoLimitado(1).segundos == 1
