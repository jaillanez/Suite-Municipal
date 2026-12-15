"""Carga de necesidades desde planilla contra PostgreSQL real.

Datos de prueba identificables: sector "PRN" y ejercicio 2097. Se borran al terminar con el rol
dueño del esquema. Los eventos de auditoría no se borran nunca.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from municipal.config import get_settings
from municipal.pase import necesidades as carga
from municipal.shared.infrastructure.database import cerrar_engine, get_sessionmaker

pytestmark = pytest.mark.integration
CFG = get_settings()
ANIO = 2097
SECTOR = "PRN"
PLANILLA = Path(carga.__file__).parent / "datos" / "necesidades_servicios.csv"


def _sql(sentencia: str) -> list[tuple[object, ...]]:
    engine = create_engine(str(CFG.database_migrator_url))
    with engine.begin() as c:
        r = c.execute(text(sentencia))
        filas = list(r.fetchall()) if r.returns_rows else []
    engine.dispose()
    return filas


def _limpiar() -> None:
    _sql(f"DELETE FROM presupuesto.necesidad WHERE anio = {ANIO}")
    _sql(f"DELETE FROM presupuesto.ejercicio WHERE anio = {ANIO}")
    _sql(f"DELETE FROM contabilidad.sector WHERE codigo = '{SECTOR}'")


@pytest.fixture
def base() -> Iterator[None]:
    _limpiar()
    _sql(f"INSERT INTO contabilidad.sector VALUES ('{SECTOR}', 'PRUEBA-Carga', true, now(), 'p')")
    _sql(f"INSERT INTO presupuesto.ejercicio VALUES ({ANIO}, 'preparacion', 0, 1, now(), 'p')")
    yield
    _limpiar()


def _correr(renglones: list[carga.Renglon], aplicar: bool) -> dict[str, list[str]]:
    async def _uno() -> dict[str, list[str]]:
        async with get_sessionmaker()() as s:
            r = await carga.cargar(s, ANIO, SECTOR, renglones, "prueba", aplicar)
        await cerrar_engine()
        return r

    return asyncio.run(_uno())


def test_planilla_de_servicios_se_lee_completa() -> None:
    renglones = carga.leer_csv(PLANILLA)
    assert len(renglones) == 18
    assert sum(r.importe for r in renglones) == Decimal("1039271809.99")


def test_ensayo_no_guarda_y_carga_real_no_duplica(base: None) -> None:
    renglones = carga.leer_csv(PLANILLA)

    ensayo = _correr(renglones, aplicar=False)
    assert len(ensayo["cargadas"]) == 18 and not ensayo["errores"]
    assert _sql(f"SELECT count(*) FROM presupuesto.necesidad WHERE anio = {ANIO}")[0][0] == 0

    real = _correr(renglones, aplicar=True)
    assert len(real["cargadas"]) == 18
    filas = _sql(
        "SELECT count(*), sum(costo_total), min(estado), max(estado) "
        f"FROM presupuesto.necesidad WHERE anio = {ANIO} AND sector_codigo = '{SECTOR}'"
    )
    assert filas[0] == (18, Decimal("1039271809.99"), "borrador", "borrador")
    eventos = _sql(
        "SELECT count(*) FROM auditoria.evento WHERE accion = 'crear_necesidad' "
        f"AND datos->>'anio' = '{ANIO}'"
    )
    assert eventos[0][0] >= 18

    otra_vez = _correr(renglones, aplicar=True)
    assert len(otra_vez["salteadas"]) == 18 and not otra_vez["cargadas"]


def test_rubro_que_no_corresponde_al_tipo_da_error(base: None) -> None:
    malo = carga.Renglon(2, "", "Algo", "Servicio", "Mobiliario", "Lote", Decimal(10))
    r = _correr([malo], aplicar=True)
    assert len(r["errores"]) == 1 and "rubro" in r["errores"][0]
    assert _sql(f"SELECT count(*) FROM presupuesto.necesidad WHERE anio = {ANIO}")[0][0] == 0
