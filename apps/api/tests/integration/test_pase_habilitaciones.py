"""Pase de Habilitaciones desde suite-tarjeta, contra PostgreSQL real.

La «copia de suite-tarjeta» se arma en un esquema aparte (``pase_prueba_origen``) con las tablas
tal cual las tiene suite-tarjeta (tests/pase/tarjeta_minima.sql) y datos FICTICIOS
(tests/pase/copia_ficticia.py). Se prueba: ensayo sin guardar, pase guardado, que no se copie dos
veces, códigos SOL y HAB, archivos byte a byte, estados vencidos, inspecciones, configuración,
que el origen no se pueda escribir y que «deshacer» deje todo como estaba.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

from municipal.config import get_settings
from municipal.pase import comun
from municipal.pase.__main__ import main
from tests.pase import copia_ficticia

pytestmark = pytest.mark.integration
ESQUEMA = "pase_prueba_origen"
DDL = Path(__file__).parent.parent / "pase" / "tarjeta_minima.sql"
H = "habilitaciones"


def _url() -> str:
    return comun.dsn_psycopg(str(get_settings().database_migrator_url))


def _origen_url() -> str:
    separador = "&" if "?" in _url() else "?"
    return f"{_url()}{separador}options=-csearch_path%3D{ESQUEMA}"


def _uno(sql: str, *valores: object) -> object:
    with psycopg.connect(_url()) as con:
        fila = con.execute(sql, valores).fetchone()
        return fila[0] if fila else None


def _conteos() -> dict[str, int]:
    tablas = ("solicitud", "solicitud_archivo", "habilitacion", "inspeccion", "calle", "rubro")
    return {t: int(_uno(f"SELECT count(*) FROM {H}.{t}")) for t in tablas}  # type: ignore[arg-type]


@pytest.fixture
def origen(tmp_path: Path) -> Iterator[Path]:
    with psycopg.connect(_url(), autocommit=True) as con:
        con.execute(f"DROP SCHEMA IF EXISTS {ESQUEMA} CASCADE")
        con.execute(f"CREATE SCHEMA {ESQUEMA}")
        con.execute(DDL.read_text().replace("public.", f"{ESQUEMA}."))
    copia_ficticia.cargar(_origen_url(), tmp_path)
    try:
        yield tmp_path
    finally:
        with psycopg.connect(_url(), autocommit=True) as con:
            for (lote,) in con.execute(
                "SELECT id FROM pase.lote WHERE estado = 'COPIADO' AND origen = 'suite-tarjeta' "
                "AND resumen->'origen'->>'solicitud' = '7'"
            ).fetchall():
                main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"])
            con.execute(f"DROP SCHEMA IF EXISTS {ESQUEMA} CASCADE")


def _pase(archivos: Path, *extra: str) -> int:
    return main(
        [
            "habilitaciones",
            "--origen",
            _origen_url(),
            "--archivos",
            str(archivos),
            "--destino",
            _url(),
            *extra,
        ]
    )


def test_el_origen_no_se_puede_escribir(origen: Path) -> None:
    con = comun.abrir_origen(_origen_url())
    try:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            con.execute("DELETE FROM solicitud")
    finally:
        con.close()


def test_pase_completo_y_deshacer(origen: Path) -> None:
    antes = _conteos()
    config_antes = _uno(f"SELECT provisoria_dias FROM {H}.configuracion WHERE id = 1")

    # Ensayo: no guarda nada.
    assert _pase(origen) == 0
    assert _conteos() == antes

    # Pase guardado.
    assert _pase(origen, "--aplicar") == 0
    despues = _conteos()
    assert despues["solicitud"] == antes["solicitud"] + 8  # 7 + 1 de reemplazo
    assert despues["habilitacion"] == antes["habilitacion"] + 5
    assert despues["solicitud_archivo"] == antes["solicitud_archivo"] + 4  # uno no tenía archivo
    assert despues["inspeccion"] == antes["inspeccion"] + 3
    assert _uno(f"SELECT provisoria_dias FROM {H}.configuracion WHERE id = 1") == 20
    assert _uno(f"SELECT dias_subsanar FROM {H}.configuracion WHERE id = 1") == 45

    # El código SOL de suite-tarjeta abre el seguimiento; la calle conserva el cardinal.
    huella = hashlib.sha256(b"SOL-AAAA-2222").hexdigest()
    sol = _uno(f"SELECT id FROM {H}.solicitud WHERE enlace_hash = %s", huella)
    assert sol is not None
    assert _uno(f"SELECT calle FROM {H}.solicitud WHERE id = %s", sol) == "Calle Prueba Uno (Oeste)"
    assert _uno(f"SELECT estado FROM {H}.solicitud WHERE id = %s", sol) == "RECIBIDA"
    # De los dos DNI, solo el último queda vigente; los bytes son los mismos.
    assert _uno(f"SELECT count(*) FROM {H}.solicitud_archivo WHERE solicitud_id = %s", sol) == 3
    assert (
        _uno(
            f"SELECT nombre_archivo FROM {H}.solicitud_archivo WHERE solicitud_id = %s "
            "AND vigente AND nombre_documento = 'Fotocopia de DNI del titular'",
            sol,
        )
        == "dni.pdf"
    )
    assert (
        _uno(
            f"SELECT encode(sha256(contenido), 'hex') FROM {H}.solicitud_archivo "
            "WHERE nombre_archivo = 'dni.pdf' AND solicitud_id = %s",
            sol,
        )
        == hashlib.sha256(copia_ficticia.PDF + b"v2").hexdigest()
    )

    # Los códigos HAB se conservan; la vencida queda como provisoria con su fecha.
    assert _uno(f"SELECT estado FROM {H}.habilitacion WHERE codigo = 'HAB-KKKK-4444'") == (
        "PROVISORIA"
    )
    assert str(_uno(f"SELECT vence_el FROM {H}.habilitacion WHERE codigo = 'HAB-KKKK-4444'")) == (
        "2026-11-20"
    )
    assert (
        _uno(
            f"SELECT i.inspector FROM {H}.inspeccion i JOIN {H}.habilitacion h "
            "ON h.id = i.habilitacion_id WHERE h.codigo = 'HAB-JJJJ-3333'"
        )
        == "Inés Inspectora PRUEBA"
    )
    assert (
        _uno(
            f"SELECT s.motivo FROM {H}.habilitacion h JOIN {H}.solicitud s "
            "ON s.id = h.solicitud_id WHERE h.codigo = 'HAB-LLLL-5555'"
        )
        == "Habilitación cargada en suite-tarjeta sin solicitud web."
    )

    # Correr otra vez no duplica.
    assert _pase(origen, "--aplicar") == 0
    assert _conteos() == despues

    # Deshacer deja todo como estaba (también la configuración).
    lote = _uno(
        "SELECT id FROM pase.lote WHERE estado = 'COPIADO' AND (resumen->'copiado'->>'solicitud')"
        "::int = 7 ORDER BY iniciado_en DESC LIMIT 1"
    )
    assert main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"]) == 0
    assert _conteos() == antes
    assert _uno(f"SELECT provisoria_dias FROM {H}.configuracion WHERE id = 1") == config_antes
    assert _uno("SELECT estado FROM pase.lote WHERE id = %s", lote) == "DESHECHO"
