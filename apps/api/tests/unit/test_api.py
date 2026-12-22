from datetime import date
from typing import Annotated

from fastapi import Query
from fastapi.testclient import TestClient

from municipal.config import Settings
from municipal.main import crear_app
from municipal.shared.api.errores import MENSAJE_ERROR_INTERNO


def _cliente() -> TestClient:
    app = crear_app(Settings(environment="test"))

    @app.get("/prueba/falla")
    async def falla() -> None:
        raise RuntimeError("detalle interno que no debe verse")

    return TestClient(app, raise_server_exceptions=False)


def test_salud() -> None:
    respuesta = _cliente().get("/health")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "ok"}


def test_error_interno_no_expone_detalles() -> None:
    respuesta = _cliente().get("/prueba/falla")
    assert respuesta.status_code == 500
    cuerpo = respuesta.json()
    assert cuerpo["mensaje"] == MENSAJE_ERROR_INTERNO
    assert cuerpo["codigo_error"]
    assert "detalle interno" not in respuesta.text


def test_ruta_inexistente_responde_en_castellano() -> None:
    respuesta = _cliente().get("/no-existe")
    assert respuesta.status_code == 404
    assert "codigo_error" in respuesta.json()


def test_documentacion_oculta_en_produccion() -> None:
    app = crear_app(Settings(environment="prod"))
    cliente = TestClient(app)
    assert cliente.get("/docs").status_code == 404
    assert cliente.get("/openapi.json").status_code == 404


def test_errores_del_marco_en_castellano() -> None:
    cliente = _cliente()
    assert cliente.get("/no-existe").json()["mensaje"] == "No encontramos lo que buscás."
    assert cliente.post("/health").json()["mensaje"] == "Esta operación no está permitida."


def test_errores_de_validacion_en_castellano() -> None:
    app = crear_app(Settings(environment="test"))

    @app.get("/prueba/datos")
    async def datos(
        fecha: date, nombre: Annotated[str, Query(min_length=3)], n: Annotated[int, Query(le=5)]
    ) -> None: ...

    cliente = TestClient(app)
    respuesta = cliente.get("/prueba/datos?fecha=22/12&nombre=a&n=9")
    assert respuesta.status_code == 422
    assert [c["detalle"] for c in respuesta.json()["campos"]] == [
        "No es una fecha u hora válida.",
        "Es demasiado corto (mínimo 3).",
        "Tiene que ser 5 o menos.",
    ]
    faltan = cliente.get("/prueba/datos").json()["campos"]
    assert {c["detalle"] for c in faltan} == {"Falta este dato."}
