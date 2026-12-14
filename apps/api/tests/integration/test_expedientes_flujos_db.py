"""Flujos por tipo de trámite contra PostgreSQL real: pase guiado, requisitos, devolución.

Datos de prueba identificables: oficinas «PRBA/PRBB/PRBC» («PRUEBA-…»), tipo «PRBFLU», expedientes
con letra «ZZZ», integrantes «@prueba.test». Se borran al terminar con el rol dueño del esquema.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
API = "/api/v1/expedientes"
CONFIG = "/api/v1/expedientes-config"
PDF = b"%PDF-1.7\n% nota de prueba\n"


def _token(roles: list[str], sub: str, email: str) -> dict[str, str]:
    t = emitir(CFG, roles, sub=sub, email=email, email_verified=True, name=f"PRUEBA {sub}")
    return {"Authorization": f"Bearer {t}"}


def _mesa() -> dict[str, str]:
    return _token(["expedientes"], "mesa-prueba", "mesa@prueba.test")


def _ana() -> dict[str, str]:  # PRBA
    return _token(["usuario"], "ana-prueba", "ana@prueba.test")


def _beto() -> dict[str, str]:  # PRBB
    return _token(["usuario"], "beto-prueba", "beto@prueba.test")


def _carla() -> dict[str, str]:  # PRBC
    return _token(["usuario"], "carla-prueba", "carla@prueba.test")


def _sql(sentencias: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    engine = create_engine(str(CFG.database_migrator_url))
    resultados: list[Any] = []
    with engine.begin() as c:
        for s, p in sentencias:
            r = c.execute(text(s), p)
            resultados.append(r.fetchall() if r.returns_rows else None)
    engine.dispose()
    return resultados


def _limpiar() -> None:
    sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'"
    flujos = "SELECT id FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU'"
    _sql(
        [
            (f"DELETE FROM expedientes.pase WHERE expediente_id IN ({sub})", {}),
            (f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({sub})", {}),
            (f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({sub})", {}),
            ("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'", {}),
            (f"DELETE FROM expedientes.flujo_flecha WHERE flujo_id IN ({flujos})", {}),
            (f"DELETE FROM expedientes.flujo_paso WHERE flujo_id IN ({flujos})", {}),
            ("DELETE FROM expedientes.flujo WHERE tipo_codigo = 'PRBFLU'", {}),
            ("DELETE FROM expedientes.tipo_tramite WHERE codigo = 'PRBFLU'", {}),
            ("DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRB%'", {}),
            ("UPDATE expedientes.configuracion SET conservacion_sin_tipo_anios = NULL", {}),
        ]
    )


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        _preparar(c)
        yield c
    _limpiar()


PASOS: tuple[tuple[str | None, str, list[dict[str, str]]], ...] = (
    (None, "Nota", [{"requisito": "actuacion"}]),
    ("PRBB", "Da el OK", [{"requisito": "aprobacion", "oficina": "PRBB"}]),
    ("PRBC", "Informe con documentación", [{"requisito": "adjunto"}]),
    ("PRBB", "Cierre", []),
)


def _preparar(c: TestClient) -> None:
    for codigo, nombre in [("PRBA", "A"), ("PRBB", "B"), ("PRBC", "C")]:
        r = c.post(
            f"{CONFIG}/oficinas",
            json={"codigo": codigo, "nombre": f"PRUEBA-Oficina {nombre}"},
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text
    for oficina, email in [
        ("PRBA", "ana@prueba.test"),
        ("PRBB", "beto@prueba.test"),
        ("PRBC", "carla@prueba.test"),
    ]:
        r = c.post(
            f"{CONFIG}/integrantes",
            json={"oficina_codigo": oficina, "email": email, "nombre": f"PRUEBA {email}"},
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text
    id_flujo = uuid.uuid4()
    ahora = datetime.now(UTC)
    sentencias: list[tuple[str, dict[str, Any]]] = [
        (
            "INSERT INTO expedientes.tipo_tramite VALUES ('PRBFLU', 'PRUEBA-Trámite', true, :t, "
            "'prueba')",
            {"t": ahora},
        ),
        (
            "INSERT INTO expedientes.flujo VALUES (:id, 'PRBFLU', 1, :t, 'prueba')",
            {"id": id_flujo, "t": ahora},
        ),
    ]
    for i, (of, tarea, req) in enumerate(PASOS, start=1):
        sentencias.append(
            (
                "INSERT INTO expedientes.flujo_paso VALUES (:f, :o, :of, :t, CAST(:r AS jsonb))",
                {"f": id_flujo, "o": i, "of": of, "t": tarea, "r": json.dumps(req)},
            )
        )
    _sql(sentencias)


def _caratular(c: TestClient, numero: int, tipo: str | None) -> dict[str, Any]:
    r = c.post(
        API,
        json={
            "numero": numero,
            "letra": "zzz",
            "anio": 2026,
            "asunto": "PRUEBA-Trámite con flujo",
            "fecha_caratula": "2026-10-20",
            "oficina_iniciadora": "PRBA",
            "tipo": tipo,
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    datos: dict[str, Any] = r.json()
    return datos


def _actuar(c: TestClient, id_: str, h: dict[str, str], **extra: Any) -> Any:
    return c.post(f"{API}/{id_}/actuaciones", json={"texto": "PRUEBA nota", **extra}, headers=h)


def _pase(c: TestClient, id_: str, h: dict[str, str], destino: str) -> Any:
    return c.post(
        f"{API}/{id_}/pases",
        json={"hacia_oficina": destino, "texto": "Pasen las actuaciones."},
        headers=h,
    )


def _recibir(c: TestClient, id_: str, h: dict[str, str]) -> dict[str, Any]:
    d = c.get(f"{API}/{id_}", headers=h).json()
    r = c.post(f"{API}/{id_}/pases/{d['pase_pendiente']['id']}/recibir", headers=h)
    assert r.status_code == 200, r.text
    datos: dict[str, Any] = r.json()
    return datos


def test_recorrido_guiado_con_requisitos_y_devolucion(cliente: TestClient) -> None:
    c = cliente
    acceso = c.get(f"{API}/acceso", headers=_mesa()).json()
    assert "PRBFLU" in [t["codigo"] for t in acceso["tipos_tramite"]]
    exp = _caratular(c, 99971, "PRBFLU")
    assert exp["tipo_codigo"] == "PRBFLU"
    id_ = exp["id"]

    d = c.get(f"{API}/{id_}", headers=_ana()).json()
    f = d["flujo"]
    assert f["paso_actual"] == 1 and f["siguiente"] == "PRBB"
    assert f["listo_para_pasar"] is False
    assert f["requisitos"][0]["texto"] == "Falta que PRUEBA-Oficina A agregue una actuación"
    assert d["acciones"]["devolver"] is False and d["acciones"]["asignar_tipo"] is False

    # Sin la actuación no sale; y solo a la oficina que sigue.
    r = _pase(c, id_, _ana(), "PRBB")
    assert r.status_code == 422 and "agregue una actuación" in r.json()["mensaje"]
    r = _pase(c, id_, _ana(), "PRBC")
    assert r.status_code == 422 and "el pase es a PRUEBA-Oficina B" in r.json()["mensaje"]

    assert _actuar(c, id_, _ana()).status_code == 201
    assert c.get(f"{API}/{id_}", headers=_ana()).json()["flujo"]["listo_para_pasar"] is True
    assert _pase(c, id_, _ana(), "PRBB").status_code == 201
    d = _recibir(c, id_, _beto())
    assert d["flujo"]["paso_actual"] == 2 and d["flujo"]["falta_aprobacion_aqui"] is True

    # Una actuación común no es la aprobación.
    assert _actuar(c, id_, _beto()).status_code == 201
    r = _pase(c, id_, _beto(), "PRBC")
    assert r.status_code == 422 and "Falta la aprobación de PRUEBA-Oficina B" in r.json()["mensaje"]
    r = _actuar(c, id_, _beto(), aprobacion=True)
    assert r.status_code == 201
    assert r.json()["actuaciones"][-1]["tipo_etiqueta"] == "Aprobación"
    assert _pase(c, id_, _beto(), "PRBC").status_code == 201
    d = _recibir(c, id_, _carla())
    assert d["flujo"]["paso_actual"] == 3
    assert d["flujo"]["devolver_a"] == ["PRBB", "PRBA"]
    assert d["acciones"]["devolver"] is True

    # Pide una actuación con archivo: una sin archivo no alcanza.
    assert _actuar(c, id_, _carla()).status_code == 201
    assert _pase(c, id_, _carla(), "PRBB").status_code == 422

    # Devolver: motivo obligatorio, solo a oficinas anteriores, y solo la oficina que lo tiene.
    r = c.post(
        f"{API}/{id_}/devoluciones",
        json={"hacia_oficina": "PRBA", "motivo": "x"},
        headers=_carla(),
    )
    assert r.status_code == 422
    r = c.post(
        f"{API}/{id_}/devoluciones",
        json={"hacia_oficina": "PRBA", "motivo": "Falta la firma en la nota."},
        headers=_mesa(),
    )
    assert r.status_code == 403
    r = c.post(
        f"{API}/{id_}/devoluciones",
        json={"hacia_oficina": "PRBA", "motivo": "Falta la firma en la nota."},
        headers=_carla(),
    )
    assert r.status_code == 201, r.text
    assert r.json()["actuaciones"][-1]["tipo_etiqueta"] == "Devolución"
    assert r.json()["pase_pendiente"]["devolucion"] is True
    d = _recibir(c, id_, _ana())
    assert d["flujo"]["paso_actual"] == 1
    # Al volver, tiene que agregar una actuación nueva antes del pase.
    assert d["flujo"]["listo_para_pasar"] is False
    assert _actuar(c, id_, _ana()).status_code == 201
    assert _pase(c, id_, _ana(), "PRBB").status_code == 201
    d = _recibir(c, id_, _beto())
    # La aprobación de B ya estaba: puede pasar directo a C.
    assert d["flujo"]["listo_para_pasar"] is True
    assert _pase(c, id_, _beto(), "PRBC").status_code == 201
    _recibir(c, id_, _carla())
    archivo = {"nombre_archivo": "nota.pdf", "contenido_base64": "JVBERi0xLjcKJSBub3RhCg=="}
    assert _actuar(c, id_, _carla(), archivos=[archivo]).status_code == 201
    assert _pase(c, id_, _carla(), "PRBB").status_code == 201
    d = _recibir(c, id_, _beto())
    assert d["flujo"]["paso_actual"] == 4 and d["flujo"]["siguiente"] is None
    r = _pase(c, id_, _beto(), "PRBA")
    assert r.status_code == 422 and "último paso" in r.json()["mensaje"]


def test_expediente_sin_tipo_pase_libre_y_se_le_puede_dar_tipo(cliente: TestClient) -> None:
    c = cliente
    exp = _caratular(c, 99972, None)
    id_ = exp["id"]
    d = c.get(f"{API}/{id_}", headers=_ana()).json()
    assert d["flujo"] is None and d["acciones"]["asignar_tipo"] is True
    # Beto no lo tiene: no puede darle tipo.
    r = c.put(f"{API}/{id_}/tipo", json={"tipo": "PRBFLU"}, headers=_beto())
    assert r.status_code in (403, 404)
    r = c.put(f"{API}/{id_}/tipo", json={"tipo": "NOEXISTE"}, headers=_ana())
    assert r.status_code == 422
    r = c.put(f"{API}/{id_}/tipo", json={"tipo": "PRBFLU"}, headers=_ana())
    assert r.status_code == 200, r.text
    assert r.json()["flujo"]["paso_actual"] == 1
    r = c.put(f"{API}/{id_}/tipo", json={"tipo": "PRBFLU"}, headers=_ana())
    assert r.status_code == 422  # ya tiene tipo

    # Otro sin tipo: pase libre a cualquier oficina, sin requisitos.
    otro = _caratular(c, 99973, None)
    assert _pase(c, otro["id"], _ana(), "PRBC").status_code == 201
    # Devolver no corresponde sin tipo.
    _recibir(c, otro["id"], _carla())
    r = c.post(
        f"{API}/{otro['id']}/devoluciones",
        json={"hacia_oficina": "PRBA", "motivo": "Corresponde a otra oficina."},
        headers=_carla(),
    )
    assert r.status_code == 422


def test_flujo_de_compra_cargado(cliente: TestClient) -> None:
    c = cliente
    flujos = c.get(f"{CONFIG}/flujos", headers=_ana()).json()
    compra = next(f for f in flujos if f["tipo"]["codigo"] == "COMPRA")
    assert len(compra["pasos"]) == 14
    assert compra["pasos"][0]["oficina"] is None
    assert compra["pasos"][1]["requisitos"] == ["Tiene la aprobación de Intendencia"]
    exp = _caratular(c, 99974, "COMPRA")
    d = c.get(f"{API}/{exp['id']}", headers=_ana()).json()
    assert d["flujo"]["siguiente"] == "INT"
    assert [r["texto"] for r in d["flujo"]["requisitos"]] == [
        "Falta que PRUEBA-Oficina A agregue una actuación",
        "Falta confirmar el pedido",
    ]
    circuito = c.get(f"/api/v1/asistente/expedientes/{exp['id']}/circuito", headers=_ana())
    assert circuito.status_code == 200, circuito.text
    assert circuito.json()["proximo"]["accion"] == "Agregar la nota inicial"


def test_plazo_por_paso_y_vencido(cliente: TestClient) -> None:
    c = cliente
    flujo = next(
        f
        for f in c.get(f"{CONFIG}/flujos", headers=_ana()).json()
        if f["tipo"]["codigo"] == "PRBFLU"
    )
    assert [p["plazo_dias"] for p in flujo["pasos"]] == [None, None, None, None]
    url_plazo = f"{CONFIG}/flujos/{flujo['id']}/pasos/1/plazo"
    # Solo Mesa de Entradas lo carga; y con un valor razonable.
    assert c.put(url_plazo, json={"dias": 3}, headers=_ana()).status_code == 403
    r = c.put(url_plazo, json={"dias": 0}, headers=_mesa())
    assert r.status_code == 422 and "de 1 a 365" in r.json()["mensaje"]

    exp = _caratular(c, 99974, "PRBFLU")
    id_ = exp["id"]
    assert c.get(f"{API}/{id_}", headers=_ana()).json()["flujo"]["plazo"] is None

    r = c.put(url_plazo, json={"dias": 3}, headers=_mesa())
    assert r.status_code == 200 and r.json() == {"orden": 1, "plazo_dias": 3}
    # Rige para el que ya está en ese paso.
    plazo = c.get(f"{API}/{id_}", headers=_ana()).json()["flujo"]["plazo"]
    assert plazo["dias"] == 3 and plazo["vencido"] is False and plazo["restantes"] >= 0

    # Llegó hace un mes: venció. Se ve en la bandeja y en el tablero.
    _sql(
        [
            (
                "UPDATE expedientes.expediente SET llego_en = now() - interval '30 days' "
                "WHERE id = :id",
                {"id": id_},
            )
        ]
    )
    plazo = c.get(f"{API}/{id_}", headers=_ana()).json()["flujo"]["plazo"]
    assert plazo["vencido"] is True and plazo["restantes"] > 0
    bandeja = c.get(f"{API}/bandeja", headers=_ana()).json()
    fila = next(e for e in bandeja["en_mi_oficina"] if e["id"] == id_)
    assert fila["plazo"]["vencido"] is True
    assert c.get(f"{API}/bandeja/resumen", headers=_ana()).json()["vencidos"] == 1

    # Al pasar a la oficina siguiente, el plazo viejo ya no corre (B no tiene plazo cargado).
    assert _actuar(c, id_, _ana()).status_code == 201
    assert _pase(c, id_, _ana(), "PRBB").status_code == 201
    assert c.get(f"{API}/{id_}", headers=_ana()).json()["flujo"]["plazo"] is None
    _recibir(c, id_, _beto())
    assert c.get(f"{API}/{id_}", headers=_beto()).json()["flujo"]["plazo"] is None

    # Vaciarlo lo saca.
    r = c.put(url_plazo, json={"dias": None}, headers=_mesa())
    assert r.status_code == 200 and r.json()["plazo_dias"] is None


def test_conservacion_de_archivados(cliente: TestClient) -> None:
    c = cliente
    CONS = f"{CONFIG}/conservacion"
    assert c.get(CONS, headers=_ana()).json() == {"sin_tipo_anios": None}
    assert c.put(CONS, json={"tipo": None, "anios": 5}, headers=_ana()).status_code == 403
    r = c.put(CONS, json={"tipo": None, "anios": 0}, headers=_mesa())
    assert r.status_code == 422 and "de 1 a 100 años" in r.json()["mensaje"]
    assert c.put(CONS, json={"tipo": "NOEXISTE", "anios": 5}, headers=_mesa()).status_code == 404
    r = c.put(CONS, json={"tipo": "PRBFLU", "anios": 10}, headers=_mesa())
    assert r.status_code == 200
    flujo = next(
        f
        for f in c.get(f"{CONFIG}/flujos", headers=_ana()).json()
        if f["tipo"]["codigo"] == "PRBFLU"
    )
    assert flujo["tipo"]["conservacion_anios"] == 10

    # Sin tipo y sin plazo definido: se archiva igual, sin fecha de conservación.
    id_ = _caratular(c, 99975, None)["id"]
    r = c.post(f"{API}/{id_}/archivar", json={"motivo": "Trámite terminado."}, headers=_ana())
    assert r.status_code == 200, r.text
    e = r.json()["expediente"]
    assert e["archivado_en"] is not None
    assert e["conservacion"] == {"anios": None, "hasta": None, "cumplido": False}

    # Con 5 años para los sin tipo, y archivado hace 6: cumplió el plazo (no se borra nada).
    assert c.put(CONS, json={"tipo": None, "anios": 5}, headers=_mesa()).json() == {
        "sin_tipo_anios": 5
    }
    e = c.get(f"{API}/{id_}", headers=_ana()).json()["expediente"]
    assert e["conservacion"]["anios"] == 5 and e["conservacion"]["cumplido"] is False
    _sql(
        [
            (
                "UPDATE expedientes.expediente SET archivado_en = now() - interval '6 years' "
                "WHERE id = :id",
                {"id": id_},
            )
        ]
    )
    assert c.get(f"{API}/archivo", headers=_ana()).status_code == 403
    cumplidos = c.get(f"{API}/archivo", params={"cumplidos": True}, headers=_mesa()).json()
    assert [x["id"] for x in cumplidos if x["letra"] == "ZZZ"] == [id_]
    assert all(x["conservacion"]["cumplido"] for x in cumplidos)

    # Al desarchivar deja de contar.
    r = c.post(f"{API}/{id_}/desarchivar", json={"motivo": "Se reabre."}, headers=_mesa())
    assert r.status_code == 200 and r.json()["expediente"]["conservacion"] is None
