"""Contabilidad contra PostgreSQL real: datos cargados desde suite-tarjeta, permisos, altas,
modificaciones, reglas del árbol de cuentas, importación CSV y auditoría.

Datos de prueba identificables: nombres "PRUEBA-", sector "PRB", objeto del gasto 29999, partidas
2-99-99-… y cuentas 9xx. Se borran al terminar con el rol dueño del esquema (la API no
puede borrar). Los eventos de auditoría no se borran nunca: se cuentan antes y después.
"""

from __future__ import annotations

import random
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
API = "/api/v1/contabilidad"
CONTADOR = ["contabilidad"]
USUARIO = ["usuario"]
ADMIN = ["administrador", "usuario"]


def _auth(roles: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {emitir(CFG, roles)}"}


def _limpiar() -> None:
    engine = create_engine(str(CFG.database_migrator_url))
    with engine.begin() as c:
        # Un solo DELETE: la referencia a la cuenta superior se controla al final de la sentencia.
        c.execute(text("DELETE FROM contabilidad.cuenta WHERE nombre LIKE 'PRUEBA-%'"))
        c.execute(
            text(
                "DELETE FROM contabilidad.partida "
                "WHERE codigo LIKE '29999%' OR codigo LIKE '19999%'"
            )
        )
        c.execute(text("DELETE FROM contabilidad.objeto_gasto WHERE prefijo = '29999'"))
        c.execute(text("DELETE FROM contabilidad.sector WHERE codigo = 'PRB'"))
    engine.dispose()


def _eventos(accion: str, clave: str) -> int:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        n = c.execute(
            text("SELECT count(*) FROM auditoria.evento WHERE accion = :a AND entidad_id = :c"),
            {"a": accion, "c": clave},
        ).scalar_one()
    engine.dispose()
    return int(n)


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c
    _limpiar()


def test_datos_reales_cargados_desde_suite_tarjeta(cliente: TestClient) -> None:
    sectores = cliente.get(f"{API}/sectores", headers=_auth(USUARIO)).json()
    assert {"INT", "GOB", "HAC", "OBR", "SER", "AS", "CD", "JFM", "AGM"} <= {
        s["codigo"] for s in sectores
    }
    objetos = {
        o["prefijo"]: o["nombre"]
        for o in cliente.get(f"{API}/objetos-gasto", headers=_auth(USUARIO)).json()
    }
    assert objetos["20101"] == "Personal" and objetos["20202"] == "Bienes de Capital"
    partidas = cliente.get(f"{API}/partidas?tipo=gasto", headers=_auth(USUARIO)).json()
    origen = [p for p in partidas if p["origen"].startswith("Presupuesto y ejecución oficiales")]
    assert len(origen) == 151
    sueldos = next(p for p in partidas if p["codigo"] == "20101010101")
    assert sueldos["codigo_formateado"] == "2-01-01-01-01-01"
    assert sueldos["asignacion"] == "compartida" and sueldos["sector_codigo"] is None
    seguros = next(p for p in partidas if p["codigo"] == "20102010207")
    assert seguros["asignacion"] == "directa" and seguros["sector_codigo"] == "HAC"


def test_filtros_de_partidas(cliente: TestClient) -> None:
    h = _auth(USUARIO)
    por_texto = cliente.get(f"{API}/partidas", params={"q": "útiles de oficina"}, headers=h).json()
    assert "20102010102" in {p["codigo"] for p in por_texto}
    assert all("UTILES DE OFICINA" in p["descripcion"] for p in por_texto)
    por_codigo = cliente.get(f"{API}/partidas", params={"q": "2-01-01"}, headers=h).json()
    assert por_codigo and all(p["codigo"].startswith("20101") for p in por_codigo)
    cd = cliente.get(f"{API}/partidas", params={"sector": "CD"}, headers=h).json()
    assert cd and all(p["sector_codigo"] == "CD" for p in cd)
    compartidas = cliente.get(f"{API}/partidas", params={"sector": "compartida"}, headers=h).json()
    assert all(p["asignacion"] == "compartida" for p in compartidas)
    objeto = cliente.get(f"{API}/partidas", params={"objeto": "20202"}, headers=h).json()
    assert objeto and all(p["objeto_prefijo"] == "20202" for p in objeto)


def test_sin_sesion_o_sin_rol_no_se_modifica(cliente: TestClient) -> None:
    assert cliente.get(f"{API}/partidas").status_code == 401
    cuerpo = {"codigo": "PRB", "nombre": "PRUEBA-Sector"}
    assert cliente.post(f"{API}/sectores", json=cuerpo, headers=_auth(USUARIO)).status_code == 403
    # Ser administrador de la configuración no alcanza: hace falta el rol de contabilidad.
    assert cliente.post(f"{API}/sectores", json=cuerpo, headers=_auth(ADMIN)).status_code == 403
    r = cliente.post(f"{API}/cuentas/importar", json={"contenido": "x"}, headers=_auth(USUARIO))
    assert r.status_code == 403


def test_sector_objeto_y_partida(cliente: TestClient) -> None:
    h = _auth(CONTADOR)
    antes_sector = _eventos("crear_sector", "PRB")
    antes_partida = _eventos("modificar_partida", "29999010101")
    r = cliente.post(
        f"{API}/sectores", json={"codigo": "prb", "nombre": "PRUEBA-Sector"}, headers=h
    )
    assert r.status_code == 201 and r.json()["codigo"] == "PRB"
    assert _eventos("crear_sector", "PRB") == antes_sector + 1
    r = cliente.post(f"{API}/sectores", json={"codigo": "PRB", "nombre": "Otro"}, headers=h)
    assert r.status_code == 409

    # Una partida de un objeto del gasto que no existe se rechaza.
    partida = {
        "codigo": "2-99-99-01-01-01",
        "descripcion": "PRUEBA-Partida",
        "asignacion": "directa",
        "sector_codigo": "PRB",
    }
    r = cliente.post(f"{API}/partidas", json=partida, headers=h)
    assert r.status_code == 422 and "objeto del gasto" in r.json()["mensaje"]

    r = cliente.post(
        f"{API}/objetos-gasto", json={"prefijo": "2-99-99", "nombre": "PRUEBA-Objeto"}, headers=h
    )
    assert r.status_code == 201 and r.json()["prefijo_formateado"] == "2-99-99"

    r = cliente.post(f"{API}/partidas", json=partida, headers=h)
    assert r.status_code == 201, r.text
    creada = r.json()
    assert creada["codigo"] == "29999010101" and creada["objeto_prefijo"] == "29999"
    assert creada["origen"] == "Alta manual"
    assert cliente.post(f"{API}/partidas", json=partida, headers=h).status_code == 409

    # Con partidas activas, ni el sector ni el objeto se pueden desactivar.
    r = cliente.put(
        f"{API}/sectores/PRB", json={"nombre": "PRUEBA-Sector", "activo": False}, headers=h
    )
    assert r.status_code == 422 and "partidas directas activas" in r.json()["mensaje"]
    r = cliente.put(
        f"{API}/objetos-gasto/29999", json={"nombre": "PRUEBA-Objeto", "activo": False}, headers=h
    )
    assert r.status_code == 422

    # Pasa a compartida (sin sector) y luego se desactiva.
    cambio = {**partida, "asignacion": "compartida", "sector_codigo": None}
    r = cliente.put(f"{API}/partidas/29999010101", json=cambio, headers=h)
    assert r.status_code == 200 and r.json()["sector_codigo"] is None
    assert _eventos("modificar_partida", "29999010101") == antes_partida + 1
    r = cliente.put(
        f"{API}/partidas/29999010101", json={**cambio, "codigo": "29999010102"}, headers=h
    )
    assert r.status_code == 422 and "no se puede cambiar" in r.json()["mensaje"]
    r = cliente.put(
        f"{API}/sectores/PRB", json={"nombre": "PRUEBA-Sector", "activo": False}, headers=h
    )
    assert r.status_code == 200 and r.json()["activo"] is False

    # Mismo dato: no genera evento.
    cliente.put(f"{API}/partidas/29999010101", json=cambio, headers=h)
    assert _eventos("modificar_partida", "29999010101") == antes_partida + 1


def test_partida_de_recurso(cliente: TestClient) -> None:
    h = _auth(CONTADOR)
    r = cliente.post(
        f"{API}/partidas",
        json={"codigo": "19999010100", "descripcion": "PRUEBA-Recurso"},
        headers=h,
    )
    assert r.status_code == 201 and r.json()["tipo"] == "recurso"
    r = cliente.post(
        f"{API}/partidas",
        json={"codigo": "19999010200", "descripcion": "PRUEBA-Recurso", "asignacion": "directa"},
        headers=h,
    )
    assert r.status_code == 422


def test_arbol_de_cuentas(cliente: TestClient) -> None:
    h = _auth(CONTADOR)
    base = f"9{random.randint(10, 99)}"

    def crear(codigo: str, padre: str | None, imputable: bool) -> dict[str, object]:
        r = cliente.post(
            f"{API}/cuentas",
            json={
                "codigo": codigo,
                "nombre": f"PRUEBA-{codigo}",
                "padre_id": padre,
                "imputable": imputable,
            },
            headers=h,
        )
        assert r.status_code == 201, r.text
        return dict(r.json())

    raiz = crear(base, None, False)
    hija = crear(f"{base}.1", str(raiz["id"]), True)
    assert hija["nivel"] == 2
    assert _eventos("crear_cuenta", str(hija["id"])) == 1

    # Debajo de una imputable no se puede.
    r = cliente.post(
        f"{API}/cuentas",
        json={
            "codigo": f"{base}.1.1",
            "nombre": "PRUEBA-x",
            "padre_id": hija["id"],
            "imputable": True,
        },
        headers=h,
    )
    assert r.status_code == 422 and "imputable" in r.json()["mensaje"]
    # Código repetido.
    r = cliente.post(
        f"{API}/cuentas", json={"codigo": base, "nombre": "PRUEBA-x", "imputable": False}, headers=h
    )
    assert r.status_code == 409
    # Una cuenta con hijas no puede volverse imputable ni desactivarse con hijas activas.
    url = f"{API}/cuentas/{raiz['id']}"
    r = cliente.put(
        url, json={"nombre": f"PRUEBA-{base}", "imputable": True, "activo": True}, headers=h
    )
    assert r.status_code == 422
    r = cliente.put(
        url, json={"nombre": f"PRUEBA-{base}", "imputable": False, "activo": False}, headers=h
    )
    assert r.status_code == 422 and "activas debajo" in r.json()["mensaje"]
    # Desactivar primero la hija y después la raíz.
    r = cliente.put(
        f"{API}/cuentas/{hija['id']}",
        json={"nombre": f"PRUEBA-{base}.1 renombrada", "imputable": True, "activo": False},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["nombre"].endswith("renombrada")
    r = cliente.put(
        url, json={"nombre": f"PRUEBA-{base}", "imputable": False, "activo": False}, headers=h
    )
    assert r.status_code == 200
    # Reactivar la hija con la superior inactiva no se puede.
    r = cliente.put(
        f"{API}/cuentas/{hija['id']}",
        json={"nombre": f"PRUEBA-{base}.1", "imputable": True, "activo": True},
        headers=h,
    )
    assert r.status_code == 422 and "superior" in r.json()["mensaje"]

    listado = cliente.get(f"{API}/cuentas", headers=_auth(USUARIO)).json()
    propias = [c for c in listado if c["codigo"].startswith(base)]
    assert [c["codigo"] for c in propias] == [base, f"{base}.1"]
    assert propias[0]["tiene_hijas"] is True


def test_importacion_csv(cliente: TestClient) -> None:
    h = _auth(CONTADOR)
    base = f"9{random.randint(10, 99)}"
    csv_ok = (
        "Código;Nombre;Código padre;Imputable\n"
        f"{base}.1.01;PRUEBA-Caja;{base}.1;sí\n"
        f"{base}.1;PRUEBA-Corriente;{base};no\n"
        f"{base};PRUEBA-Activo;;no\n"
    )
    # Revisar sin confirmar no crea nada.
    r = cliente.post(f"{API}/cuentas/importar", json={"contenido": csv_ok}, headers=h)
    assert r.json() == {"cuentas": 3, "errores": [], "importado": False}
    codigos = {c["codigo"] for c in cliente.get(f"{API}/cuentas", headers=h).json()}
    assert base not in codigos

    # Con un error no se importa ninguna.
    malo = csv_ok + f"{base}.2;PRUEBA-Mal;{base}.1.01;no\n"
    r = cliente.post(
        f"{API}/cuentas/importar", json={"contenido": malo, "confirmar": True}, headers=h
    )
    cuerpo = r.json()
    assert cuerpo["importado"] is False and cuerpo["cuentas"] == 0
    assert "Fila 5" in cuerpo["errores"][0]
    codigos = {c["codigo"] for c in cliente.get(f"{API}/cuentas", headers=h).json()}
    assert base not in codigos

    r = cliente.post(
        f"{API}/cuentas/importar", json={"contenido": csv_ok, "confirmar": True}, headers=h
    )
    assert r.json() == {"cuentas": 3, "errores": [], "importado": True}
    cuentas = {c["codigo"]: c for c in cliente.get(f"{API}/cuentas", headers=h).json()}
    assert cuentas[f"{base}.1.01"]["nivel"] == 3 and cuentas[f"{base}.1.01"]["imputable"] is True
    assert cuentas[f"{base}.1"]["padre_id"] == cuentas[base]["id"]

    # Importar lo mismo otra vez: ya existen.
    r = cliente.post(
        f"{API}/cuentas/importar", json={"contenido": csv_ok, "confirmar": True}, headers=h
    )
    assert r.json()["importado"] is False and "ya existe" in r.json()["errores"][0]
