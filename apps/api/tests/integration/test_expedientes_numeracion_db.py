"""Numeración automática de expedientes contra PostgreSQL real.

Usa años de prueba lejanos (2097 y 2098) para no tocar el contador del año en curso, y la letra
«ZZZ» de los demás tests de expedientes (más las oficinas de prueba PRBZZZ y PRBLETRA). Al
terminar se borran esos expedientes, contadores y oficinas con el rol dueño del esquema (la API
no puede borrar). Los eventos de auditoría no se borran nunca.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.expedientes.api import rutas
from municipal.modules.expedientes.application import servicio
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.identidad.api.deps import get_verificador
from municipal.modules.identidad.domain.actor import Actor, Rol
from municipal.shared.infrastructure.database import crear_engine
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
API = "/api/v1/expedientes"
CONFIG = "/api/v1/expedientes-config"
ANIO_API = 2098
ANIO_CONCURRENCIA = 2097


def _sql(sentencias: list[str]) -> None:
    engine = create_engine(str(CFG.database_migrator_url))
    with engine.begin() as c:
        for s in sentencias:
            c.execute(text(s))
    engine.dispose()


def _limpiar() -> None:
    cual = "letra = 'ZZZ' OR oficina_iniciadora IN ('PRBLETRA', 'PRBZZZ')"
    sub = f"SELECT id FROM expedientes.expediente WHERE {cual}"
    _sql(
        [
            f"DELETE FROM expedientes.pase WHERE expediente_id IN ({sub})",
            f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({sub})",
            f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({sub})",
            f"DELETE FROM expedientes.expediente WHERE {cual}",
            f"DELETE FROM expedientes.numerador WHERE anio IN ({ANIO_API}, {ANIO_CONCURRENCIA})",
            "DELETE FROM expedientes.oficina WHERE codigo IN ('PRBLETRA', 'PRBZZZ')",
        ]
    )


def _oficina_de_prueba() -> None:
    """Oficina iniciadora de prueba con letra ZZZ (la carátula automática usa esa letra)."""
    _sql(
        [
            "INSERT INTO expedientes.oficina (codigo, nombre, letra, activa, actualizado_en, "
            "actualizado_por) VALUES ('PRBZZZ', 'PRUEBA Numeración', 'ZZZ', true, now(), "
            "'prueba')"
        ]
    )


def _mesa() -> dict[str, str]:
    t = emitir(
        CFG, ["expedientes"], sub="mesa-prueba", email="mesa@prueba.test", name="PRUEBA Mesa"
    )
    return {"Authorization": f"Bearer {t}"}


def _usuario() -> dict[str, str]:
    t = emitir(CFG, ["usuario"], sub="otro-prueba", email="otro@prueba.test", name="PRUEBA Otro")
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    _limpiar()
    _oficina_de_prueba()
    # «Hoy» en un año de prueba: el contador real del año en curso no se toca.
    monkeypatch.setattr(rutas, "_hoy", lambda: date(ANIO_API, 3, 10))
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c
    _limpiar()


def _nuevo(c: TestClient, **cambios: Any) -> dict[str, Any]:
    datos: dict[str, Any] = {
        "letra": "zzz",
        "asunto": "PRUEBA-Numeración automática",
        "oficina_iniciadora": "PRBZZZ",
    }
    datos.update(cambios)
    r = c.post(API, json=datos, headers=_mesa())
    assert r.status_code == 201, r.text
    resultado: dict[str, Any] = r.json()
    return resultado


def test_el_sistema_da_el_numero_desde_1_en_el_anio(cliente: TestClient) -> None:
    acceso = cliente.get(f"{API}/acceso", headers=_mesa()).json()
    assert acceso["proximo_numero"] == 1
    assert acceso["hoy"] == f"{ANIO_API}-03-10"

    a = _nuevo(cliente)
    b = _nuevo(cliente, fojas_iniciales=0)
    assert (a["numero"], a["anio"], a["identificacion"]) == (1, ANIO_API, f"1-ZZZ-{ANIO_API}")
    assert a["numero_automatico"] is True
    assert a["fecha_caratula"] == f"{ANIO_API}-03-10"  # fecha de hoy
    assert b["numero"] == 2
    # Si el usuario manda año o fecha con número automático, valen los de hoy.
    c = _nuevo(cliente, anio=2001, fecha_caratula="2001-01-01")
    assert (c["numero"], c["anio"]) == (3, ANIO_API)


def test_expediente_anterior_con_su_numero_y_el_automatico_no_lo_repite(
    cliente: TestClient,
) -> None:
    viejo = _nuevo(cliente, numero=1, anio=ANIO_API, fecha_caratula=f"{ANIO_API}-01-05")
    assert viejo["numero_automatico"] is False
    _nuevo(cliente, numero=2, letra="ZZZ", anio=ANIO_API, fecha_caratula=f"{ANIO_API}-01-06")
    assert cliente.get(f"{API}/acceso", headers=_mesa()).json()["proximo_numero"] == 3
    assert _nuevo(cliente)["numero"] == 3
    # El número anterior exige año y fecha.
    r = cliente.post(
        API,
        json={
            "numero": 7,
            "letra": "ZZZ",
            "asunto": "PRUEBA-Sin año",
            "oficina_iniciadora": "PRBZZZ",
        },
        headers=_mesa(),
    )
    assert r.status_code == 422
    # Un número anterior repetido se rechaza.
    r = cliente.post(
        API,
        json={
            "numero": 1,
            "letra": "ZZZ",
            "anio": ANIO_API,
            "fecha_caratula": f"{ANIO_API}-01-05",
            "asunto": "PRUEBA-Repetido",
            "oficina_iniciadora": "PRBZZZ",
        },
        headers=_mesa(),
    )
    assert r.status_code == 409


def test_la_letra_automatica_es_la_de_la_oficina_iniciadora(cliente: TestClient) -> None:
    r = cliente.post(
        f"{CONFIG}/oficinas",
        json={"codigo": "PRBLETRA", "nombre": "PRUEBA-E2E Oficina con letra", "letra": "zz"},
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    assert r.json()["letra"] == "ZZ"
    # Sin escribir la letra: sale la de la oficina. Si se escribe otra, igual vale la de la oficina.
    a = _nuevo(cliente, letra="", oficina_iniciadora="PRBLETRA")
    assert a["identificacion"] == f"1-ZZ-{ANIO_API}"
    b = _nuevo(cliente, letra="Q", oficina_iniciadora="PRBLETRA")
    assert b["letra"] == "ZZ"
    # Cambiar la letra de la oficina no cambia los expedientes ya registrados.
    r = cliente.put(
        f"{CONFIG}/oficinas/PRBLETRA",
        json={"nombre": "PRUEBA-E2E Oficina con letra", "activa": True, "letra": "ZZZ"},
        headers=_mesa(),
    )
    assert r.status_code == 200, r.text
    assert _nuevo(cliente, letra="", oficina_iniciadora="PRBLETRA")["letra"] == "ZZZ"
    assert cliente.get(f"{API}/{a['id']}", headers=_mesa()).json()["expediente"]["letra"] == "ZZ"
    # Un expediente anterior conserva la letra que traía.
    viejo = _nuevo(
        cliente,
        numero=500,
        letra="ZZZ",
        anio=ANIO_API,
        fecha_caratula=f"{ANIO_API}-01-05",
        oficina_iniciadora="PRBLETRA",
    )
    assert viejo["identificacion"] == f"500-ZZZ-{ANIO_API}"
    # Letra de oficina inválida.
    r = cliente.put(
        f"{CONFIG}/oficinas/PRBLETRA",
        json={"nombre": "PRUEBA-E2E Oficina con letra", "activa": True, "letra": "Z1"},
        headers=_mesa(),
    )
    assert r.status_code == 422
    # Sin letra, la oficina vuelve a tener su código como letra.
    r = cliente.put(
        f"{CONFIG}/oficinas/PRBLETRA",
        json={"nombre": "PRUEBA-E2E Oficina con letra", "activa": True, "letra": ""},
        headers=_mesa(),
    )
    # PRBLETRA tiene más de 6 letras: no sirve de letra y queda vacía.
    assert r.json()["letra"] is None
    # Oficina sin letra: hay que escribirla.
    r = cliente.post(
        API,
        json={"letra": "", "asunto": "PRUEBA-Sin letra", "oficina_iniciadora": "PRBLETRA"},
        headers=_mesa(),
    )
    assert r.status_code == 422
    assert "letra" in r.json()["mensaje"]


def test_mesa_de_entradas_fija_el_proximo_numero(cliente: TestClient) -> None:
    r = cliente.put(
        f"{CONFIG}/numeracion", json={"anio": ANIO_API, "proximo": 8193}, headers=_usuario()
    )
    assert r.status_code == 403
    assert cliente.get(f"{CONFIG}/numeracion", headers=_usuario()).status_code == 403

    r = cliente.put(
        f"{CONFIG}/numeracion", json={"anio": ANIO_API, "proximo": 8193}, headers=_mesa()
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"anio": ANIO_API, "proximo": 8193}
    assert _nuevo(cliente)["numero"] == 8193
    # No puede volver por debajo de un número que ya dio el sistema.
    r = cliente.put(
        f"{CONFIG}/numeracion", json={"anio": ANIO_API, "proximo": 8193}, headers=_mesa()
    )
    assert r.status_code == 422
    assert "mayor que 8193" in r.json()["mensaje"]
    r = cliente.get(f"{CONFIG}/numeracion", params={"anio": ANIO_API}, headers=_mesa())
    assert r.json()["proximo"] == 8194


async def test_registros_simultaneos_reciben_numeros_distintos_y_sin_huecos() -> None:
    """20 carátulas a la vez, cada una en su propia conexión: números 1 a 20, sin repetir."""
    _limpiar()
    _oficina_de_prueba()
    cantidad = 20
    engine = crear_engine(CFG)
    fabrica = async_sessionmaker(engine, expire_on_commit=False)
    actor = Actor(
        id="mesa-prueba",
        nombre="PRUEBA Mesa",
        email="mesa@prueba.test",
        roles=frozenset({Rol.EXPEDIENTES}),
        email_verificado=True,
    )
    hoy = date(ANIO_CONCURRENCIA, 6, 1)

    async def registrar(i: int) -> int:
        async with fabrica() as s:
            alcance = await servicio.alcance_de(s, actor)
            assert isinstance(alcance, Alcance) and alcance.gestiona
            fila = await servicio.caratular(
                s,
                alcance,
                numero=None,
                letra="ZZZ",
                anio=None,
                asunto=f"PRUEBA-Simultáneo {i}",
                fecha=None,
                fojas_iniciales=0,
                oficina_iniciadora="PRBZZZ",
                hoy=hoy,
            )
            return fila.numero

    try:
        numeros = await asyncio.gather(*(registrar(i) for i in range(cantidad)))
        assert sorted(numeros) == list(range(1, cantidad + 1))

        # Un registro que falla después de tomar el número no deja hueco: el rollback lo devuelve.
        async with fabrica() as s:
            contador = await servicio._bloquear_numerador(s, ANIO_CONCURRENCIA)
            contador.ultimo += 1
            await s.flush()
            await s.rollback()
        async with fabrica() as s:
            assert await servicio.proximo_numero(s, ANIO_CONCURRENCIA) == cantidad + 1
    finally:
        await engine.dispose()
        _limpiar()
