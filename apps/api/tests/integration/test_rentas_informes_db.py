"""Contribuyentes de Rentas contra PostgreSQL real: subir, consultar y borrar los informes.

Informes ficticios con nomenclaturas «99…» y nombres «PRUEBA…». Se borran al terminar.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.modules.rentas.cargar_informe import cargar
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.shared.infrastructure.database import cerrar_engine
from tests.integration.test_gasto_db import HOY, _admin, _de, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.integration.test_rentas_db import API, _config, _preparar
from tests.integration.test_rentas_db import cliente as _cliente_rentas  # noqa: F401
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_rentas_informes import cuenta, padron, planes

pytestmark = pytest.mark.integration


def _limpiar() -> None:
    _sql([("DELETE FROM rentas.informe WHERE subido_por LIKE 'PRUEBA%'", {})])


@pytest.fixture
def cliente(_cliente_rentas: TestClient) -> Iterator[TestClient]:  # noqa: F811
    _limpiar()
    yield _cliente_rentas
    _limpiar()


def _archivo(filas: Sequence[Sequence[str]]) -> str:
    return base64.b64encode(_xlsx([list(f) for f in filas])).decode()


def test_informes_de_contribuyentes(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    assert _config(c, _admin(), rubros={"administrativos": ["PRBOB"]}) == 200
    rentas, consulta = _de("rentas"), _de("consultarentas")

    def subir(filas: Sequence[Sequence[str]], fecha: str, quien: dict[str, str] = rentas) -> Any:
        cuerpo = {"archivo": _archivo(filas), "fecha": fecha}
        return c.post(f"{API}/informes", json=cuerpo, headers=quien)

    # Revisar no guarda; la cuenta corriente no trae fecha.
    antes = len(c.get(f"{API}/informes", headers=rentas).json())
    r = c.post(f"{API}/informes/revisar", json={"archivo": _archivo(padron())}, headers=rentas)
    assert r.status_code == 200, r.text
    assert (r.json()["tipo"], r.json()["fecha"]) == ("padron", "2026-10-02")
    assert (r.json()["cantidad"], r.json()["sin_leer"]) == (2, 1)
    r = c.post(f"{API}/informes/revisar", json={"archivo": _archivo(cuenta())}, headers=rentas)
    assert r.json()["fecha"] is None
    assert len(c.get(f"{API}/informes", headers=rentas).json()) == antes
    r = c.post(f"{API}/informes/revisar", json={"archivo": "aG9sYQ=="}, headers=rentas)
    assert r.status_code == 422 and "Excel" in r.json()["mensaje"]

    # Solo Rentas y los administradores suben; la fecha tiene que ser la del archivo.
    for quien in (consulta, _de("obras"), _de("ajeno")):
        assert subir(padron(), "2026-10-02", quien).status_code == 403
    assert subir(padron(), "2026-10-03").status_code == 422
    assert subir(cuenta(), (HOY + timedelta(days=1)).isoformat()).status_code == 422
    ids = []
    for filas in (padron(), cuenta(), planes()):
        r = subir(filas, "2026-10-02")
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    assert subir(padron(), "2026-10-02").status_code == 409
    # Un informe posterior de planes: vale el más nuevo, y el que no figura queda con su fecha.
    nuevo = planes()
    nuevo[0][12] = "46327"  # 01/11/2026
    nuevo = [f for f in nuevo if "107002" not in f]
    next(f for f in nuevo if "107001" in f)[9] = "3"
    assert subir(nuevo, "2026-11-01").status_code == 201

    # Buscar, por nombre, nomenclatura, DNI o CUIT.
    def buscar(texto: str) -> dict[str, tuple[int, int]]:
        r = c.post(f"{API}/contribuyentes/buscar", json={"texto": texto}, headers=consulta)
        assert r.status_code == 200, r.text
        return {x["nomenclatura"]: (x["planes"], x["impagas"]) for x in r.json()["filas"]}

    uno, dos, nueve = "990000000001", "990000000002", "990000000009"
    assert buscar("vecino uno prueba") == {uno: (1, 3), nueve: (1, 0)}
    assert buscar("dos y otro") == {dos: (0, 0)}
    assert buscar("99-0000000002") == {dos: (0, 0)}
    assert buscar("prueba suscriptora") == {uno: (1, 3), nueve: (1, 0)}
    assert buscar("00.000.001") == buscar("20-00000001-9") == {uno: (1, 3)}
    assert buscar("PRUEBA nadie") == {}
    assert buscar("100%") == {}

    # Se distingue cuál tiene la cuenta corriente, y se pueden pedir solo esos.
    def con_cuenta(texto: str) -> dict[str, bool]:
        cuerpo = {"texto": texto, "solo_con_cuenta": True}
        r = c.post(f"{API}/contribuyentes/buscar", json=cuerpo, headers=consulta)
        return {x["nomenclatura"]: x["con_cuenta"] for x in r.json()["filas"]}

    r = c.post(f"{API}/contribuyentes/buscar", json={"texto": "vecino"}, headers=consulta)
    marcas = {x["nomenclatura"]: x["con_cuenta"] for x in r.json()["filas"]}
    assert (marcas[uno], marcas[dos]) == (True, False)
    assert con_cuenta("vecino") == con_cuenta("20-00000001-9") == {uno: True}
    assert con_cuenta("dos y otro") == {}
    assert con_cuenta("").get(uno) is True and dos not in con_cuenta("")
    r = c.get(f"{API}/contribuyentes/resumen", headers=consulta)
    assert r.json()["cuentas"] >= 1

    f = c.get(f"{API}/contribuyentes/inmuebles/{uno}", headers=consulta).json()
    assert f["inmueble"]["barrio"] == "PRUEBA" and f["inmueble"]["al"] == "2026-10-02"
    assert [(p["numero"], p["impagas"], p["al"]) for p in f["planes"]] == [
        (107001, 3, "2026-11-01")
    ]
    assert [(q["anio"], q["cuota"], q["pagada_el"]) for q in f["cuotas"]] == [
        (2026, 12, None),
        (2026, 11, "2026-04-09"),
    ]
    assert f["cuotas"][1]["importe"] == "8250.00" and f["cuenta_al"] == "2026-10-02"
    f = c.get(f"{API}/contribuyentes/inmuebles/{nueve}", headers=consulta).json()
    assert f["inmueble"] is None and f["cuenta_al"] is None
    assert [(p["numero"], p["al"]) for p in f["planes"]] == [(107002, "2026-10-02")]
    url = f"{API}/contribuyentes/inmuebles"
    assert c.get(f"{url}/990000000077", headers=consulta).status_code == 404
    assert c.get(f"{url}/123", headers=consulta).status_code == 422
    ruta = f"{API}/contribuyentes/planes"

    def numeros(**p: str) -> set[int]:
        filas = c.get(ruta, params=p, headers=consulta).json()["filas"]
        return {x["numero"] for x in filas}

    assert 107001 in numeros() and 107002 not in numeros()
    if c.get(ruta, params={"solo_impagas": "false"}, headers=consulta).json()["total"] <= 50:
        assert {107001, 107002} <= numeros(solo_impagas="false")

    # Una oficina que solo liquida sus rubros no ve contribuyentes.
    for quien in (_de("obras"), _de("ajeno")):
        for ver in ("informes", "contribuyentes/resumen", "contribuyentes/planes"):
            assert c.get(f"{API}/{ver}", headers=quien).status_code == 403
        assert c.get(f"{url}/{uno}", headers=quien).status_code == 403
        r = c.post(f"{API}/contribuyentes/buscar", json={"texto": "a"}, headers=quien)
        assert r.status_code == 403
    assert c.get(f"{API}/acceso", headers=_de("obras")).json()["ve_contribuyentes"] is False
    assert c.get(f"{API}/acceso", headers=consulta).json()["ve_contribuyentes"] is True

    # Al borrar un informe se va todo lo que trajo, y nada más.
    assert c.delete(f"{API}/informes/{ids[0]}", headers=consulta).status_code == 403
    assert c.delete(f"{API}/informes/{ids[0]}", headers=rentas).status_code == 204
    assert c.delete(f"{API}/informes/{ids[0]}", headers=rentas).status_code == 404
    assert buscar("dos y otro") == {}
    assert uno in buscar("vecino uno")
    quedan = _sql(
        [
            (
                "SELECT count(*) FROM rentas.informe_inmueble WHERE informe_id = CAST(:i AS uuid)",
                {"i": ids[0]},
            )
        ]
    )
    assert quedan[0][0][0] == 0
    eventos = _sql(
        [
            (
                "SELECT row_to_json(e)::text FROM auditoria.evento e WHERE entidad = 'informe' "
                "AND ocurrido_en > now() - interval '5 minutes'",
                {},
            )
        ]
    )[0]
    assert len(eventos) >= 5
    assert not any(t in f[0] for f in eventos for t in ("VECINO", "990000000001", "2640000000"))


def test_cargar_desde_el_servidor(cliente: TestClient) -> None:
    """El comando del servidor sube por el mismo camino que la pantalla, y se borra desde ahí."""
    c = cliente
    archivo = base64.b64decode(_archivo(cuenta()))

    def correr(fecha: date | None, *, aplicar: bool) -> str:
        async def _una() -> str:
            try:
                return await cargar(archivo, "PRUEBA servidor", fecha, aplicar)
            finally:
                await cerrar_engine()

        return asyncio.run(_una())

    def subidos() -> list[dict[str, Any]]:
        todos = c.get(f"{API}/informes", headers=_admin()).json()
        return [x for x in todos if x["subido_por"] == "PRUEBA servidor"]

    with pytest.raises(RentasInvalida, match="--fecha"):
        correr(None, aplicar=True)
    texto = correr(date(2026, 10, 2), aplicar=False)
    assert "no se guardó nada" in texto and "VECINO" not in texto and "9900" not in texto
    assert subidos() == []
    assert "SUBIDO" in correr(date(2026, 10, 2), aplicar=True)
    (x,) = subidos()
    assert (x["tipo"], x["fecha"], x["cantidad"]) == ("cuenta", "2026-10-02", 2)
    assert c.delete(f"{API}/informes/{x['id']}", headers=_admin()).status_code == 204
