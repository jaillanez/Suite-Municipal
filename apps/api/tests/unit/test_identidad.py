import time

import pytest
from fastapi.testclient import TestClient

from municipal.config import Settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from municipal.modules.identidad.domain.actor import Actor, Permiso, Rol, roles_conocidos
from municipal.modules.identidad.infrastructure.verificador import TokenInvalido
from tests.tokens import OTRA_CLAVE, emitir, verificador_de_prueba

CFG = Settings(environment="test")


def _cliente() -> TestClient:
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    return TestClient(app)


def test_permisos_por_rol() -> None:
    admin = Actor("1", "A", "a@x.test", frozenset({Rol.ADMINISTRADOR}))
    usuario = Actor("2", "U", "u@x.test", frozenset({Rol.USUARIO}))
    sin_rol = Actor("3", "S", "s@x.test", frozenset())
    assert admin.puede(Permiso.CONFIGURAR) and admin.puede(Permiso.INGRESAR)
    assert usuario.puede(Permiso.INGRESAR) and not usuario.puede(Permiso.CONFIGURAR)
    assert not sin_rol.puede(Permiso.INGRESAR)


def test_ignora_roles_desconocidos() -> None:
    assert roles_conocidos(["usuario", "cajero-tarjeta"]) == frozenset({Rol.USUARIO})


def test_verifica_token_valido() -> None:
    actor = verificador_de_prueba(CFG).verificar(emitir(CFG, ["administrador"]))
    assert actor.id == "usuario-prueba-1"
    assert actor.roles == frozenset({Rol.ADMINISTRADOR})


@pytest.mark.parametrize(
    "cambios",
    [
        {"exp": int(time.time()) - 120},
        {"iss": "https://otro-emisor.test/realms/x"},
        {"aud": "otra-api"},
    ],
)
def test_rechaza_token_vencido_de_otro_emisor_o_audiencia(cambios: dict[str, object]) -> None:
    with pytest.raises(TokenInvalido):
        verificador_de_prueba(CFG).verificar(emitir(CFG, ["usuario"], **cambios))


def test_rechaza_firma_de_otra_clave() -> None:
    with pytest.raises(TokenInvalido):
        verificador_de_prueba(CFG).verificar(emitir(CFG, ["usuario"], clave=OTRA_CLAVE))


def test_roles_de_otra_suite_no_dan_acceso() -> None:
    token = emitir(CFG, resource_access={"suite-tarjeta-web": {"roles": ["administrador"]}})
    respuesta = _cliente().get("/api/v1/sesion", headers={"Authorization": f"Bearer {token}"})
    assert respuesta.status_code == 403


def test_sin_token_responde_401_en_castellano() -> None:
    respuesta = _cliente().get("/api/v1/sesion")
    assert respuesta.status_code == 401
    assert "sesión" in respuesta.json()["mensaje"]


def test_sesion_devuelve_permisos() -> None:
    token = emitir(CFG, ["usuario"])
    respuesta = _cliente().get("/api/v1/sesion", headers={"Authorization": f"Bearer {token}"})
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["permisos"] == ["ingresar"]
    assert cuerpo["nombre"] == "Persona De Prueba"


def test_rol_contabilidad_administra_contabilidad_y_nada_mas() -> None:
    contador = Actor("4", "C", "c@x.test", frozenset({Rol.CONTABILIDAD}))
    assert contador.puede(Permiso.INGRESAR)
    assert contador.puede(Permiso.ADMINISTRAR_CONTABILIDAD)
    assert not contador.puede(Permiso.CONFIGURAR)
    admin = Actor("1", "A", "a@x.test", frozenset({Rol.ADMINISTRADOR}))
    assert not admin.puede(Permiso.ADMINISTRAR_CONTABILIDAD)


def test_correo_verificado_solo_si_el_proveedor_lo_confirma() -> None:
    v = verificador_de_prueba(CFG)
    assert v.verificar(emitir(CFG, ["usuario"], email_verified=True)).email_verificado is True
    assert v.verificar(emitir(CFG, ["usuario"])).email_verificado is False
    assert v.verificar(emitir(CFG, ["usuario"], email_verified="true")).email_verificado is False
