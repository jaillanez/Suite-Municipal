"""Pedido completo, bandeja, buscador y seguimiento de Compras contra PostgreSQL real.

Usa los datos de prueba de `test_gasto_db` (oficina «PRBA», expedientes «ZZZ», partida ficticia
29999999901) y además el rubro «PRUEBA-Tablero», el sector «PRB» y dos necesidades «PRUEBA-…» del
año. Todo se borra al terminar; la configuración de Compras y del asistente vuelve a como estaba.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import (
    ANIO,
    COMPRAS,
    CONFIG,
    EXP,
    HOY,
    OFICINAS,
    PARTIDA,
    _admin,
    _datos_base,
    _de,
    _mesa,
    _pase,
    _pedido_adjudicado,
    _seguimiento,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

RUBRO = str(uuid.uuid4())
NECESIDAD = str(uuid.uuid4())
NECESIDAD_AJENA = str(uuid.uuid4())
NECESIDAD_SQL = (
    "INSERT INTO presupuesto.necesidad (id, anio, sector_codigo, dependencia, programa, tipo, "
    "rubro, descripcion, fundamentacion, unidad, cantidad, frecuencia, multiplicador, "
    "cantidad_anual, prioridad, costo_unitario, costo_total, costo_total_manual, "
    "motivo_costo_manual, fuente_costo, ubicacion, observaciones, partida_codigo, estado, "
    "observacion_hacienda, creado_en, creado_por, actualizado_en, actualizado_por) VALUES "
    "(:id, :a, :s, '', '', '', '', :d, '', 'Unidad', 1, 'Anual', 1, 1, 'alta', 80000, 80000, "
    "false, '', '', '', '', :p, 'aprobada', '', now(), 'PRUEBA', now(), 'PRUEBA')"
)


def _borrar_extras() -> None:
    _sql(
        [
            (
                "UPDATE compras.pedido SET necesidad_id = NULL, rubro_id = NULL WHERE "
                "expediente_id IN (SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ')",
                {},
            ),
            ("DELETE FROM presupuesto.necesidad WHERE descripcion LIKE 'PRUEBA-Tablero%'", {}),
            ("DELETE FROM presupuesto.ejercicio WHERE actualizado_por = 'PRUEBA-Tablero'", {}),
            ("DELETE FROM presupuesto.responsable WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM contabilidad.sector WHERE codigo IN ('PRB', 'PRB2')", {}),
            ("DELETE FROM proveedores.rubro WHERE nombre LIKE 'PRUEBA-Tablero%'", {}),
        ]
    )


@pytest.fixture
def extras(cliente: TestClient) -> Iterator[TestClient]:  # noqa: F811
    cfg, asistente = (
        x[0]
        for x in _sql(
            [
                ("SELECT datos_obligatorios FROM compras.configuracion", {}),
                ("SELECT dias_parado FROM asistente.configuracion", {}),
            ]
        )
    )
    _borrar_extras()
    _sql(
        [
            (
                "INSERT INTO contabilidad.sector VALUES "
                "('PRB', 'PRUEBA-Sector', true, now(), 'PRUEBA'), "
                "('PRB2', 'PRUEBA-Otro sector', true, now(), 'PRUEBA')",
                {},
            ),
            (
                "INSERT INTO presupuesto.responsable (id, email, nombre, sector_codigo, activo, "
                "actualizado_en, actualizado_por) VALUES (:id, 'pide@prueba.test', 'PRUEBA pide', "
                "'PRB', true, now(), 'PRUEBA')",
                {"id": str(uuid.uuid4())},
            ),
            (
                "INSERT INTO presupuesto.ejercicio (anio, estado, pauta_porcentaje, version, "
                "actualizado_en, actualizado_por) VALUES (:a, 'preparacion', 0, 1, now(), "
                "'PRUEBA-Tablero') ON CONFLICT DO NOTHING",
                {"a": ANIO},
            ),
            (
                "INSERT INTO proveedores.rubro (id, nombre, activo, actualizado_en, "
                "actualizado_por) VALUES (:id, 'PRUEBA-Tablero Alimentos', true, now(), 'PRUEBA')",
                {"id": RUBRO},
            ),
        ]
    )
    yield cliente
    _borrar_extras()
    _sql(
        [
            (
                "UPDATE compras.configuracion SET datos_obligatorios = CAST(:d AS jsonb)",
                {"d": json.dumps(cfg[0])},
            ),
            ("UPDATE asistente.configuracion SET dias_parado = :d", {"d": asistente[0]}),
        ]
    )


def _necesidades() -> None:
    """Van después de crear las partidas de prueba."""
    for i, sector in ((NECESIDAD, "PRB"), (NECESIDAD_AJENA, "PRB2")):
        _sql(
            [
                (
                    NECESIDAD_SQL,
                    {
                        "id": i,
                        "a": ANIO,
                        "s": sector,
                        "d": f"PRUEBA-Tablero necesidad {sector}",
                        "p": PARTIDA,
                    },
                )
            ]
        )


def _expediente(c: TestClient, numero: int, asunto: str) -> str:
    r = c.post(
        EXP,
        json={
            "numero": numero,
            "letra": "ZZZ",
            "anio": ANIO,
            "asunto": asunto,
            "fecha_caratula": f"{ANIO}-01-02",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _oficinas(c: TestClient) -> None:
    r = c.post(
        f"{CONFIG}/oficinas", json={"codigo": "PRBA", "nombre": "PRUEBA-Pide"}, headers=_mesa()
    )
    assert r.status_code == 201, r.text
    for quien in ("pide", "compras"):
        r = c.post(
            f"{CONFIG}/integrantes",
            json={
                "oficina_codigo": OFICINAS[quien],
                "email": f"{quien}@prueba.test",
                "nombre": f"PRUEBA {quien}",
            },
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text


def _tablero(c: TestClient, quien: str = "compras", **filtros: Any) -> dict[str, Any]:
    r = c.get(f"{COMPRAS}/tablero", params=filtros, headers=_de(quien))
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_pedido_completo_y_bandeja(extras: TestClient) -> None:
    c = extras
    _datos_base()
    _necesidades()
    _oficinas(c)
    exp = _expediente(c, 99961, "PRUEBA-Tablero azúcar para el comedor")

    # La oficina elige entre las necesidades aprobadas de su sector, no las de otro.
    r = c.get(f"{COMPRAS}/necesidades", params={"anio": ANIO}, headers=_de("pide"))
    assert [n["id"] for n in r.json()] == [NECESIDAD], r.text
    r = c.get(f"{COMPRAS}/necesidades", params={"anio": ANIO}, headers=_de("compras"))
    assert r.json() == []
    assert RUBRO in [x["id"] for x in c.get(f"{COMPRAS}/rubros", headers=_de("pide")).json()]

    nuevo: dict[str, Any] = {"expediente_id": exp, "oficina_destino": "PRBA"}
    for mal in (
        {"necesidad_id": NECESIDAD_AJENA},
        {"rubro_id": str(uuid.uuid4())},
        {"partida_codigo": "00000000000"},
        {"valor_estimado": "0"},
        {"fecha_necesaria": (HOY - timedelta(days=1)).isoformat()},
    ):
        r = c.post(f"{COMPRAS}/pedidos", json={**nuevo, **mal}, headers=_de("pide"))
        assert r.status_code == 422, (mal, r.text)

    # Al elegir la necesidad, la partida y el valor salen de ella si no se cargaron.
    r = c.post(f"{COMPRAS}/pedidos", json={**nuevo, "necesidad_id": NECESIDAD}, headers=_de("pide"))
    assert r.status_code == 201, r.text
    ped = r.json()
    url = f"{COMPRAS}/pedidos/{ped['id']}"
    assert (ped["partida_codigo"], ped["valor_estimado"]) == (PARTIDA, "80000.00")
    assert ped["faltan"] == ["para qué se necesita"] and ped["acciones"]["confirmar"] is False
    s = _seguimiento(c, exp, ped["id"])
    assert s["partida"]["saldo"] == "100000.00" and s["necesidad"]["id"] == NECESIDAD
    assert s["fila"]["grupo"] == "preparacion" and s["fila"]["adjudicado"] is None

    item = {"descripcion": "PRUEBA Azúcar", "cantidad": "50", "unidad": "Kilogramo"}
    assert c.post(f"{url}/items", json=item, headers=_de("pide")).status_code == 201
    r = c.post(f"{url}/confirmar", json={"fojas": 1}, headers=_de("pide"))
    assert r.status_code == 422 and "para qué se necesita" in r.json()["mensaje"], r.text
    entrega = HOY + timedelta(days=20)
    datos = {
        "oficina_destino": "PRBA",
        "justificacion": "PRUEBA-Merienda del curso ficticio",
        "lugar_entrega": "PRUEBA-Depósito 1",
        "valor_estimado": "75.000,00",
        "fecha_necesaria": entrega.isoformat(),
        "rubro_id": RUBRO,
        "partida_codigo": PARTIDA,
        "necesidad_id": NECESIDAD,
    }
    r = c.put(url, json=datos, headers=_de("pide"))
    assert r.status_code == 200 and r.json()["faltan"] == [], r.text
    assert r.json()["rubro"] == "PRUEBA-Tablero Alimentos"
    r = c.post(f"{url}/confirmar", json={"fojas": 1}, headers=_de("pide"))
    assert r.status_code == 200, r.text
    texto = c.get(f"{EXP}/{exp}", headers=_de("pide")).json()["actuaciones"][-1]["texto"]
    for dato in ("Merienda", "Depósito 1", "$ 75.000,00", "Tablero Alimentos", "necesidad PRB"):
        assert dato in texto, texto

    # Compras no lo ve hasta que el expediente llega; en el pase le toca recibirlo.
    assert _tablero(c, q="99961-ZZZ")["total"] == 0
    assert _tablero(c, "pide", ver="en_camino", q="99961-ZZZ")["total"] == 1
    _pase(c, exp, "pide", "compras")
    t = _tablero(c, ver="para_cotizar", q="99961-ZZZ")
    assert t["total"] == 1 and t["te_toca"] == 1 and t["demorados"] == 0
    fila = t["filas"][0]
    assert fila["id"] == ped["id"] and fila["te_toca"] and fila["paso_oficina"] == "COMP"
    assert {g["grupo"]: g["cantidad"] for g in t["grupos"]}["para_cotizar"] == 1
    assert _tablero(c, "pide", ver="te_toca", q="99961-ZZZ")["total"] == 0

    # Días de espera: solo avisa si el administrador fijó un plazo.
    _sql(
        [
            ("UPDATE asistente.configuracion SET dias_parado = 5", {}),
            (
                "UPDATE expedientes.expediente SET llego_en = now() - interval '7 days' "
                "WHERE id = :i",
                {"i": exp},
            ),
        ]
    )
    t = _tablero(c, ver="demorados", q="99961-ZZZ")
    assert t["total"] == 1 and t["filas"][0]["dias"] == 7 and t["dias_parado"] == 5


def test_buscador(extras: TestClient) -> None:
    c = extras
    exp, pedido = _pedido_adjudicado(c, 99971)
    n = c.get(f"{COMPRAS}/pedidos/{pedido}", headers=_admin()).json()["numero"]
    base = {"oficina": "PRBA"}
    assert _tablero(c, **base)["total"] == 1
    for filtros, total in (
        ({"q": f"{n}/{ANIO}"}, 1),
        ({"q": "99971-zzz"}, 1),
        ({"q": "azúcar ficticios"}, 1),  # renglón + asunto
        ({"q": "gasto proveedor"}, 1),
        ({"q": "azúcar inexistente"}, 0),
        ({"q": "100%"}, 0),
        ({"importe_desde": "50.000", "importe_hasta": "50.000,00"}, 1),
        ({"importe_desde": "50.000,01"}, 0),
        ({"desde": HOY.isoformat(), "hasta": HOY.isoformat()}, 1),
        ({"desde": (HOY + timedelta(days=1)).isoformat()}, 0),
        ({"rubro": RUBRO}, 0),
        ({"ver": "autorizacion"}, 1),
        ({"ver": "terminada"}, 0),
    ):
        assert _tablero(c, **base, **filtros)["total"] == total, filtros
    for mal in (
        {"ver": "cualquiera"},
        {"importe_desde": "mucho"},
        {"desde": "2026-02-01", "hasta": "2026-01-01"},
    ):
        r = c.get(f"{COMPRAS}/tablero", params=mal, headers=_de("compras"))
        assert r.status_code == 422, (mal, r.text)
    ajeno = _de("ajeno")
    assert c.get(f"{COMPRAS}/tablero", headers=ajeno).status_code == 403
    assert c.get(f"{COMPRAS}/pedidos/{pedido}/seguimiento", headers=ajeno).status_code in (403, 404)
    s = _seguimiento(c, exp, pedido)
    assert s["fila"]["adjudicado"] == "50000.00" and s["preventiva"] is None


def test_datos_obligatorios_configurables(extras: TestClient) -> None:
    c = extras
    cfg = c.get(f"{COMPRAS}/acceso", headers=_admin()).json()
    cuerpo = {
        "oficina_compras": cfg["oficina_compras"],
        "max_presupuestos": cfg["max_presupuestos"],
        "datos_obligatorios": ["rubro", "justificacion"],
    }
    r = c.put(f"{COMPRAS}/configuracion", json=cuerpo, headers=_admin())
    assert r.status_code == 200, r.text
    r = c.get(f"{COMPRAS}/acceso", headers=_admin())
    assert r.json()["datos_obligatorios"] == ["justificacion", "rubro"]
    mal = {**cuerpo, "datos_obligatorios": ["otro"]}
    assert c.put(f"{COMPRAS}/configuracion", json=mal, headers=_admin()).status_code == 422
