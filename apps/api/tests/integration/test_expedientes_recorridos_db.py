"""Editor de recorridos (lienzo) contra PostgreSQL real: crear tipos, guardar el dibujo con
decisiones, versiones, permisos y pase por una rama de la decisión.

Datos de prueba identificables: oficinas «PRBA/PRBB/PRBC» («PRUEBA-…»), tipo «PRBDIB»,
expedientes con letra «ZZZ», integrantes «@prueba.test». Se borran al terminar.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from tests.integration.test_expedientes_flujos_db import (
    API,
    CFG,
    CONFIG,
    _actuar,
    _ana,
    _beto,
    _mesa,
    _recibir,
    _sql,
)
from tests.tokens import verificador_de_prueba

pytestmark = pytest.mark.integration
TIPO = "PRBDIB"


def _limpiar() -> None:
    sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'"
    flujos = f"SELECT id FROM expedientes.flujo WHERE tipo_codigo = '{TIPO}'"
    _sql(
        [
            (f"DELETE FROM expedientes.pase WHERE expediente_id IN ({sub})", {}),
            (f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({sub})", {}),
            (f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({sub})", {}),
            ("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'", {}),
            (f"DELETE FROM expedientes.flujo_flecha WHERE flujo_id IN ({flujos})", {}),
            (f"DELETE FROM expedientes.flujo_paso WHERE flujo_id IN ({flujos})", {}),
            (f"DELETE FROM expedientes.flujo WHERE tipo_codigo = '{TIPO}'", {}),
            (f"DELETE FROM expedientes.tipo_tramite WHERE codigo = '{TIPO}'", {}),
            ("DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRB%'", {}),
        ]
    )


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        for codigo, nombre in [("PRBA", "A"), ("PRBB", "B"), ("PRBC", "C")]:
            r = c.post(
                f"{CONFIG}/oficinas",
                json={"codigo": codigo, "nombre": f"PRUEBA-Oficina {nombre}"},
                headers=_mesa(),
            )
            assert r.status_code == 201, r.text
        for oficina, email in [("PRBA", "ana@prueba.test"), ("PRBB", "beto@prueba.test")]:
            r = c.post(
                f"{CONFIG}/integrantes",
                json={"oficina_codigo": oficina, "email": email, "nombre": f"PRUEBA {email}"},
                headers=_mesa(),
            )
            assert r.status_code == 201, r.text
        yield c
    _limpiar()


def _dibujo(x_inicio: int = 0) -> dict[str, Any]:
    """Inicio → Nota (la que inicia) → ¿Necesita informe? Sí → Informe (C) → Cierre (B) → Fin;
    No → Cierre (B)."""
    return {
        "nodos": [
            {"orden": 1, "clase": "inicio", "tarea": "Inicio", "x": x_inicio, "y": 0},
            {
                "orden": 2,
                "clase": "paso",
                "oficina": None,
                "tarea": "Nota",
                "condiciones": [{"requisito": "actuacion"}],
                "x": 200,
                "y": 0,
            },
            {"orden": 3, "clase": "decision", "tarea": "¿Necesita informe?", "x": 400, "y": 0},
            {
                "orden": 4,
                "clase": "paso",
                "oficina": "PRBC",
                "tarea": "Informe",
                "condiciones": [{"requisito": "adjunto"}],
                "plazo_dias": 5,
                "x": 600,
                "y": -120,
            },
            {"orden": 5, "clase": "paso", "oficina": "PRBB", "tarea": "Cierre", "x": 800, "y": 0},
            {"orden": 6, "clase": "fin", "tarea": "Fin", "x": 1000, "y": 0},
        ],
        "flechas": [
            {"desde": 1, "hacia": 2},
            {"desde": 2, "hacia": 3},
            {"desde": 3, "hacia": 4, "etiqueta": "Sí"},
            {"desde": 3, "hacia": 5, "etiqueta": "No"},
            {"desde": 4, "hacia": 5},
            {"desde": 5, "hacia": 6},
        ],
    }


def test_crear_tipo_dibujar_y_dar_pase_por_una_rama(cliente: TestClient) -> None:
    c = cliente
    # Solo Mesa de Entradas crea tipos y edita recorridos; las oficinas los ven.
    r = c.post(f"{CONFIG}/tipos", json={"codigo": TIPO, "nombre": "PRUEBA-X"}, headers=_ana())
    assert r.status_code == 403
    r = c.post(
        f"{CONFIG}/tipos", json={"codigo": "prbdib", "nombre": "PRUEBA-Dibujado"}, headers=_mesa()
    )
    assert r.status_code == 201, r.text
    nuevo = r.json()
    assert nuevo["tipo"]["codigo"] == TIPO and nuevo["version"] == 1
    assert [n["clase"] for n in nuevo["dibujo"]["nodos"]] == ["inicio", "paso", "fin"]
    r = c.post(
        f"{CONFIG}/tipos", json={"codigo": "OTRO1", "nombre": "prueba-dibujado"}, headers=_mesa()
    )
    assert r.status_code == 409 or "mismo nombre" in r.text or "ese nombre" in r.text

    vista = c.get(f"{CONFIG}/recorridos", headers=_ana()).json()
    assert vista["puede_editar"] is False
    assert c.get(f"{CONFIG}/recorridos", headers=_mesa()).json()["puede_editar"] is True

    r = c.put(f"{CONFIG}/recorridos/{TIPO}", json={"version_base": 1, **_dibujo()}, headers=_ana())
    assert r.status_code == 403
    # Una decisión con una sola salida no se guarda.
    malo = _dibujo()
    malo["flechas"] = [f for f in malo["flechas"] if f.get("etiqueta") != "No"]
    r = c.put(f"{CONFIG}/recorridos/{TIPO}", json={"version_base": 1, **malo}, headers=_mesa())
    assert r.status_code == 422 and "al menos dos flechas" in r.json()["mensaje"]

    r = c.put(f"{CONFIG}/recorridos/{TIPO}", json={"version_base": 1, **_dibujo()}, headers=_mesa())
    assert r.status_code == 200, r.text
    assert r.json()["version_nueva"] is True and r.json()["flujo"]["version"] == 2
    # Con la versión vieja: otra persona ya guardó.
    r = c.put(f"{CONFIG}/recorridos/{TIPO}", json={"version_base": 1, **_dibujo()}, headers=_mesa())
    assert r.status_code == 422 and "Otra persona" in r.json()["mensaje"]
    # Mover cajas no crea versión nueva.
    r = c.put(
        f"{CONFIG}/recorridos/{TIPO}",
        json={"version_base": 2, **_dibujo(x_inicio=-50)},
        headers=_mesa(),
    )
    assert r.status_code == 200 and r.json()["version_nueva"] is False
    inicio = r.json()["flujo"]["dibujo"]["nodos"][0]
    assert inicio["clase"] == "inicio" and inicio["x"] == -50
    eventos = _sql(
        [
            (
                "SELECT accion FROM auditoria.evento WHERE accion LIKE 'expedientes.%recorrido' "
                "AND datos->>'tipo' = :t",
                {"t": TIPO},
            )
        ]
    )[0]
    assert {e[0] for e in eventos} == {
        "expedientes.guardar_recorrido",
        "expedientes.acomodar_recorrido",
    }

    # Expediente del tipo nuevo: la oficina que inicia elige la rama al dar el pase.
    r = c.post(
        API,
        json={
            "numero": 99981,
            "letra": "zzz",
            "anio": 2026,
            "asunto": "PRUEBA-Recorrido dibujado",
            "fecha_caratula": "2026-10-20",
            "oficina_iniciadora": "PRBA",
            "tipo": TIPO,
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    id_ = r.json()["id"]
    assert _actuar(c, id_, _ana()).status_code == 201
    f = c.get(f"{API}/{id_}", headers=_ana()).json()["flujo"]
    assert f["paso_actual"] == 2 and f["siguiente"] is None
    caminos = {(x["respuestas"], x["oficina"], x["paso"]) for x in f["caminos"]}
    assert caminos == {
        ("¿Necesita informe? Sí", "PRBC", 4),
        ("¿Necesita informe? No", "PRBB", 5),
    }
    assert f["dibujo"]["flechas"] and f["listo_para_pasar"] is True
    # A una oficina que no es de ninguna rama, no.
    r = c.post(
        f"{API}/{id_}/pases",
        json={"hacia_oficina": "PRBB", "texto": "Pasen las actuaciones.", "paso_destino": 4},
        headers=_ana(),
    )
    assert r.status_code == 422
    r = c.post(
        f"{API}/{id_}/pases",
        json={"hacia_oficina": "PRBB", "texto": "Pasen las actuaciones.", "paso_destino": 5},
        headers=_ana(),
    )
    assert r.status_code == 201, r.text
    d = _recibir(c, id_, _beto())
    assert d["flujo"]["paso_actual"] == 5
    estados = {p["orden"]: p["estado"] for p in d["flujo"]["pasos"]}
    assert estados == {2: "hecho", 4: "pendiente", 5: "actual"}  # no pasó por el Informe
    assert d["flujo"]["devolver_a"] == ["PRBA"]
    pase = _sql(
        [
            (
                "SELECT datos->>'respuestas' FROM auditoria.evento WHERE accion = "
                "'expedientes.pase' AND entidad_id = :e",
                {"e": id_},
            )
        ]
    )[0]
    assert pase[0][0] == "¿Necesita informe? No"

    # Dar de baja el tipo: deja de ofrecerse en la carátula.
    r = c.put(
        f"{CONFIG}/tipos/{TIPO}",
        json={"nombre": "PRUEBA-Dibujado", "activo": False},
        headers=_mesa(),
    )
    assert r.status_code == 200 and r.json()["activo"] is False
    acceso = c.get(f"{API}/acceso", headers=_mesa()).json()
    assert TIPO not in [t["codigo"] for t in acceso["tipos_tramite"]]
