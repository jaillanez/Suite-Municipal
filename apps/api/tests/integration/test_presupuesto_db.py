"""Preparación del presupuesto contra PostgreSQL real: circuito completo, permisos y auditoría.

Datos de prueba identificables y separados de los reales: sector "PRB", partidas 2-99-99-…,
ejecución histórica del año 2098 y ejercicio 2099, responsables "@prueba.test". Se borran al
terminar con el rol dueño del esquema (la API no puede borrar). Los eventos de auditoría no se
borran nunca.
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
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
API = "/api/v1/presupuesto"
ANIO = 2099
DIRECTA = "29999010101"
COMPARTIDA = "29999010102"
OTRA_DIRECTA = "29999010103"  # de otro sector: el sector de prueba no la ve
SECTOR_EMAIL = "responsable@prueba.test"


def _hacienda() -> dict[str, str]:
    token = emitir(CFG, ["presupuesto"], sub="hacienda-prueba", email="hacienda@prueba.test")
    return {"Authorization": f"Bearer {token}"}


def _sector() -> dict[str, str]:
    token = emitir(
        CFG, ["usuario"], sub="sector-prueba", email=SECTOR_EMAIL.upper(), email_verified=True
    )
    return {"Authorization": f"Bearer {token}"}


def _ajeno() -> dict[str, str]:
    token = emitir(CFG, ["usuario"], sub="ajeno-prueba", email="ajeno@prueba.test")
    return {"Authorization": f"Bearer {token}"}


def _sql(sentencias: list[tuple[str, dict[str, Any]]]) -> None:
    engine = create_engine(str(CFG.database_migrator_url))
    with engine.begin() as c:
        for s, p in sentencias:
            c.execute(text(s), p)
    engine.dispose()


def _limpiar() -> None:
    _sql(
        [
            ("DELETE FROM presupuesto.cierre WHERE anio = :a", {"a": ANIO}),
            ("DELETE FROM presupuesto.proyeccion_linea WHERE anio = :a", {"a": ANIO}),
            ("DELETE FROM presupuesto.proyeccion_sector WHERE anio = :a", {"a": ANIO}),
            ("DELETE FROM presupuesto.necesidad WHERE anio = :a", {"a": ANIO}),
            ("DELETE FROM presupuesto.ejercicio WHERE anio = :a", {"a": ANIO}),
            ("DELETE FROM presupuesto.responsable WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM presupuesto.catalogo WHERE valor LIKE 'PRUEBA-%'", {}),
            ("DELETE FROM presupuesto.ejecucion_historica WHERE partida_codigo LIKE '29999%'", {}),
            ("DELETE FROM presupuesto.partida_sector WHERE partida_codigo LIKE '29999%'", {}),
            ("DELETE FROM contabilidad.partida WHERE codigo LIKE '29999%'", {}),
            ("DELETE FROM contabilidad.objeto_gasto WHERE prefijo = '29999'", {}),
            ("DELETE FROM contabilidad.sector WHERE codigo IN ('PRB', 'PRB2')", {}),
        ]
    )


def _preparar() -> None:
    ts = "now()"
    p = "'prueba', now(), 'p'"
    _sql(
        [
            (
                "INSERT INTO contabilidad.sector VALUES "
                f"('PRB', 'PRUEBA-Sector', true, {ts}, 'prueba'),"
                f"('PRB2', 'PRUEBA-Otro sector', true, {ts}, 'prueba')",
                {},
            ),
            (
                "INSERT INTO contabilidad.objeto_gasto "
                f"VALUES ('29999', 'PRUEBA-Objeto', true, {ts}, 'prueba')",
                {},
            ),
            (
                "INSERT INTO contabilidad.partida (codigo, descripcion, tipo, objeto_prefijo, "
                "asignacion, sector_codigo, activo, origen, actualizado_en, actualizado_por) "
                "VALUES "
                f"(:d, 'PRUEBA-Directa', 'gasto', '29999', 'directa', 'PRB', true, {p}),"
                f"(:c, 'PRUEBA-Compartida', 'gasto', '29999', 'compartida', NULL, true, {p}),"
                f"(:o, 'PRUEBA-Otra', 'gasto', '29999', 'directa', 'PRB2', true, {p})",
                {"d": DIRECTA, "c": COMPARTIDA, "o": OTRA_DIRECTA},
            ),
            (
                "INSERT INTO presupuesto.partida_sector VALUES (:c, 'PRB'), (:c, 'PRB2')",
                {"c": COMPARTIDA},
            ),
            (
                "INSERT INTO presupuesto.ejecucion_historica VALUES "
                "(:d, 2098, 900000, 1000000, 950000, 900000, 'prueba'),"
                "(:c, 2098, 400000, 500000, 450000, 400000, 'prueba'),"
                "(:o, 2098, 100000, 200000, 150000, 100000, 'prueba'),"
                "(:d, 2097, 700000, 800000, 750000, 700000, 'prueba')",
                {"d": DIRECTA, "c": COMPARTIDA, "o": OTRA_DIRECTA},
            ),
        ]
    )


def _eventos(accion: str) -> int:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        n = c.execute(
            text("SELECT count(*) FROM auditoria.evento WHERE accion = :a"), {"a": accion}
        ).scalar_one()
    engine.dispose()
    return int(n)


def _ejercicio_abierto_real() -> int | None:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        anio = c.execute(
            text(
                "SELECT anio FROM presupuesto.ejercicio WHERE estado = 'preparacion' AND anio <> :a"
            ),
            {"a": ANIO},
        ).scalar_one_or_none()
    engine.dispose()
    return anio


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    abierto = _ejercicio_abierto_real()
    if abierto is not None:
        pytest.skip(f"La base tiene el ejercicio {abierto} en preparación; esta prueba abre otro.")
    _limpiar()
    _preparar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c
    _limpiar()


def _necesidad(**cambios: Any) -> dict[str, Any]:
    datos: dict[str, Any] = {
        "sector_codigo": "PRB",
        "dependencia": "PRUEBA-Dirección",
        "programa": "",
        "tipo": "Bien de consumo",
        "rubro": "Combustibles",
        "descripcion": "PRUEBA-Gasoil para camiones",
        "fundamentacion": "Recolección de residuos",
        "unidad": "Litro",
        "cantidad": "200",
        "frecuencia": "Mensual",
        "prioridad": "alta",
        "costo_unitario": "1500",
    }
    datos.update(cambios)
    return datos


def test_correo_sin_verificar_no_da_acceso(cliente: TestClient) -> None:
    h = _hacienda()
    cliente.post(
        f"{API}/responsables",
        json={"email": SECTOR_EMAIL, "nombre": "PRUEBA Responsable", "sector_codigo": "PRB"},
        headers=h,
    )
    token = emitir(CFG, ["usuario"], sub="otra-persona", email=SECTOR_EMAIL, email_verified=False)
    r = cliente.get(f"{API}/acceso", headers={"Authorization": f"Bearer {token}"})
    assert r.json()["sectores"] == []


def test_quien_no_participa_no_entra(cliente: TestClient) -> None:
    r = cliente.get(f"{API}/acceso", headers=_ajeno())
    assert r.status_code == 200
    assert r.json() == {"hacienda": False, "sectores": [], "ejercicios": []}
    r = cliente.get(f"{API}/catalogos", headers=_ajeno())
    assert r.status_code == 403
    assert "Hacienda" in r.json()["mensaje"]


def test_datos_reales_de_suite_tarjeta(cliente: TestClient) -> None:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        total = c.execute(
            text(
                "SELECT sum(credito_vigente) FROM presupuesto.ejecucion_historica "
                "WHERE anio = 2026 AND origen LIKE '%suite-tarjeta%'"
            )
        ).scalar_one()
        compartidas = c.execute(
            text(
                "SELECT count(DISTINCT partida_codigo) FROM presupuesto.partida_sector "
                "WHERE partida_codigo NOT LIKE '29999%'"
            )
        ).scalar_one()
    engine.dispose()
    assert total == Decimal("36475747610.00")
    assert compartidas == 70
    items = cliente.get(f"{API}/catalogos", headers=_hacienda()).json()["items"]
    mensual = next(i for i in items if i["categoria"] == "frecuencia" and i["valor"] == "Mensual")
    assert Decimal(mensual["multiplicador"]) == 12


def test_circuito_completo(cliente: TestClient) -> None:
    h, s = _hacienda(), _sector()

    # Solo Hacienda abre el ejercicio.
    assert (
        cliente.post(
            f"{API}/ejercicios", json={"anio": ANIO, "pauta_porcentaje": "20"}, headers=s
        ).status_code
        == 403
    )
    r = cliente.post(f"{API}/ejercicios", json={"anio": ANIO, "pauta_porcentaje": "20"}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["estado"] == "preparacion"
    assert (
        cliente.post(
            f"{API}/ejercicios", json={"anio": ANIO, "pauta_porcentaje": "20"}, headers=h
        ).status_code
        == 409
    )

    # Hacienda habilita al responsable del sector por su correo (sin distinguir mayúsculas).
    r = cliente.post(
        f"{API}/responsables",
        json={"email": SECTOR_EMAIL, "nombre": "PRUEBA Responsable", "sector_codigo": "PRB"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    acceso = cliente.get(f"{API}/acceso", headers=s).json()
    assert acceso["hacienda"] is False
    assert [x["codigo"] for x in acceso["sectores"]] == ["PRB"]
    assert cliente.get(f"{API}/responsables", headers=s).status_code == 403

    # El sector solo ve sus partidas: la directa propia y la compartida habilitada.
    r = cliente.get(f"{API}/ejercicios/{ANIO}/proyeccion/PRB", headers=s)
    assert r.status_code == 200
    vista = r.json()
    lineas = {x["partida_codigo"]: x for x in vista["lineas"]}
    assert set(lineas) == {DIRECTA, COMPARTIDA}
    assert vista["estado"] == "sin_carga"
    # Directa: 1.000.000 del año anterior + 20 % de pauta. Compartida: sin base por sector.
    assert Decimal(lineas[DIRECTA]["sugerido"]) == Decimal("1200000.00")
    assert Decimal(lineas[DIRECTA]["base_previa"]) == Decimal("800000.00")
    assert Decimal(lineas[COMPARTIDA]["sugerido"]) == 0
    assert cliente.get(f"{API}/ejercicios/{ANIO}/proyeccion/PRB2", headers=s).status_code == 403

    # Necesidad: borrador → enviada → devuelta → corregida → enviada → aprobada.
    r = cliente.post(f"{API}/ejercicios/{ANIO}/necesidades", json=_necesidad(), headers=s)
    assert r.status_code == 201, r.text
    nec = r.json()
    assert Decimal(nec["costo_total"]) == Decimal("3600000.00")
    assert nec["estado"] == "borrador" and nec["editable"] is True
    # Rubro que no corresponde al tipo.
    malo = cliente.post(
        f"{API}/ejercicios/{ANIO}/necesidades", json=_necesidad(rubro="Alquileres"), headers=s
    )
    assert malo.status_code == 422
    assert "rubro" in malo.json()["mensaje"]
    # Otro sector, no.
    assert (
        cliente.post(
            f"{API}/ejercicios/{ANIO}/necesidades",
            json=_necesidad(sector_codigo="PRB2"),
            headers=s,
        ).status_code
        == 403
    )
    nid = nec["id"]
    # El sector no aprueba.
    assert (
        cliente.post(
            f"{API}/necesidades/{nid}/aprobar", json={"partida_codigo": DIRECTA}, headers=s
        ).status_code
        == 403
    )
    assert cliente.post(f"{API}/necesidades/{nid}/enviar", headers=s).json()["estado"] == "enviada"
    # Enviada: el sector ya no la modifica.
    assert (
        cliente.put(
            f"{API}/necesidades/{nid}", json=_necesidad(cantidad="1"), headers=s
        ).status_code
        == 422
    )
    sin_motivo = cliente.post(f"{API}/necesidades/{nid}/devolver", json={}, headers=h)
    assert sin_motivo.status_code == 422
    r = cliente.post(
        f"{API}/necesidades/{nid}/devolver",
        json={"observacion": "Falta la cotización"},
        headers=h,
    )
    assert r.json()["estado"] == "devuelta"
    r = cliente.put(
        f"{API}/necesidades/{nid}",
        json=_necesidad(cantidad="100", fuente_costo="Cotización YPF"),
        headers=s,
    )
    assert Decimal(r.json()["costo_total"]) == Decimal("1800000.00")
    cliente.post(f"{API}/necesidades/{nid}/enviar", headers=s)
    # Partida de otro sector: rechazada.
    r = cliente.post(
        f"{API}/necesidades/{nid}/aprobar", json={"partida_codigo": OTRA_DIRECTA}, headers=h
    )
    assert r.status_code == 422
    r = cliente.post(
        f"{API}/necesidades/{nid}/aprobar",
        json={"partida_codigo": "2-99-99-01-01-01"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "aprobada" and r.json()["partida_codigo"] == DIRECTA

    # La necesidad aprobada se suma a la línea.
    vista = cliente.get(f"{API}/ejercicios/{ANIO}/proyeccion/PRB", headers=s).json()
    linea = next(x for x in vista["lineas"] if x["partida_codigo"] == DIRECTA)
    assert Decimal(linea["necesidades"]) == Decimal("1800000.00")
    assert Decimal(linea["total"]) == Decimal("3000000.00")

    # Monto propio en la compartida: exige justificación.
    url_comp = f"{API}/ejercicios/{ANIO}/proyeccion/PRB/{COMPARTIDA}"
    assert (
        cliente.put(
            url_comp, json={"metodo": "propio", "monto_base": "250000"}, headers=s
        ).status_code
        == 422
    )
    r = cliente.put(
        url_comp,
        json={"metodo": "propio", "monto_base": "250000", "justificacion": "Mitad del Ejecutivo"},
        headers=s,
    )
    assert r.status_code == 200, r.text
    assert Decimal(r.json()["total"]) == Decimal("3250000.00")
    assert r.json()["estado"] == "borrador"

    # Mientras está en preparación la base histórica sigue a la pauta.
    cliente.put(f"{API}/ejercicios/{ANIO}", json={"pauta_porcentaje": "10"}, headers=h)
    vista = cliente.get(f"{API}/ejercicios/{ANIO}/proyeccion/PRB", headers=s).json()
    assert Decimal(vista["total"]) == Decimal("3150000.00")  # 1.100.000 + 1.800.000 + 250.000

    # Envío: la base queda fija aunque después cambie la pauta.
    r = cliente.post(f"{API}/ejercicios/{ANIO}/proyeccion/PRB/enviar", headers=s)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "enviada" and r.json()["editable"] is False
    cliente.put(f"{API}/ejercicios/{ANIO}", json={"pauta_porcentaje": "50"}, headers=h)
    vista = cliente.get(f"{API}/ejercicios/{ANIO}/proyeccion/PRB", headers=s).json()
    assert Decimal(vista["total"]) == Decimal("3150000.00")
    assert (
        cliente.put(
            url_comp,
            json={"metodo": "propio", "monto_base": "1", "justificacion": "otra"},
            headers=s,
        ).status_code
        == 422
    )

    # No se cierra con proyecciones sin revisar.
    r = cliente.post(f"{API}/ejercicios/{ANIO}/cerrar", headers=h)
    assert r.status_code == 422
    assert "PRUEBA-Sector" in r.json()["mensaje"]

    # Hacienda devuelve con motivo; el sector corrige y reenvía; Hacienda aprueba.
    r = cliente.post(
        f"{API}/ejercicios/{ANIO}/proyeccion/PRB/devolver",
        json={"observacion": "Revisar la compartida"},
        headers=h,
    )
    assert r.json()["estado"] == "devuelta"
    assert r.json()["observacion_hacienda"] == "Revisar la compartida"
    cliente.put(
        url_comp,
        json={"metodo": "propio", "monto_base": "200000", "justificacion": "Corregido"},
        headers=s,
    )
    cliente.post(f"{API}/ejercicios/{ANIO}/proyeccion/PRB/enviar", headers=s)
    assert (
        cliente.post(
            f"{API}/ejercicios/{ANIO}/proyeccion/PRB/aprobar", json={}, headers=s
        ).status_code
        == 403
    )
    r = cliente.post(f"{API}/ejercicios/{ANIO}/proyeccion/PRB/aprobar", json={}, headers=h)
    assert r.json()["estado"] == "aprobada"
    # Con la pauta en 50 %, la base directa (sin guardar como propia) se recalculó al devolverse:
    # 1.500.000 + 1.800.000 + 200.000.
    assert Decimal(r.json()["total"]) == Decimal("3500000.00")

    # Consolidado: solo Hacienda.
    assert cliente.get(f"{API}/ejercicios/{ANIO}/consolidado", headers=s).status_code == 403
    cons = cliente.get(f"{API}/ejercicios/{ANIO}/consolidado", headers=h).json()
    partidas = {p["codigo"]: p for p in cons["partidas"]}
    assert Decimal(partidas[DIRECTA]["proyectado"]) == Decimal("3300000.00")
    assert Decimal(partidas[DIRECTA]["base_anterior"]) == Decimal("1000000.00")
    assert Decimal(partidas[COMPARTIDA]["proyectado"]) == Decimal("200000.00")
    # PRB2 no cargó nada: su directa toma la base con pauta (200.000 × 1,5).
    assert Decimal(partidas[OTRA_DIRECTA]["proyectado"]) == Decimal("300000.00")
    prb = next(x for x in cons["sectores"] if x["codigo"] == "PRB")
    assert prb["estado"] == "aprobada"
    assert Decimal(prb["proyectado"]) == Decimal("3500000.00")
    objeto = next(o for o in cons["objetos"] if o["prefijo"] == "29999")
    assert Decimal(objeto["proyectado"]) == Decimal("3800000.00")

    # Cierre versionado: bloquea cambios; reabrir exige motivo y queda en el historial.
    antes = _eventos("cerrar_anteproyecto")
    r = cliente.post(f"{API}/ejercicios/{ANIO}/cerrar", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "cerrado" and r.json()["version"] == 1
    assert _eventos("cerrar_anteproyecto") == antes + 1
    assert (
        cliente.post(
            f"{API}/ejercicios/{ANIO}/necesidades", json=_necesidad(), headers=s
        ).status_code
        == 422
    )
    version = cliente.get(f"{API}/ejercicios/{ANIO}/versiones/1", headers=h).json()
    assert version["estado"] == "cerrado" and version["version"] == 1
    assert Decimal(version["total_proyectado"]) == Decimal(cons["total_proyectado"])
    assert cliente.post(f"{API}/ejercicios/{ANIO}/reabrir", json={}, headers=h).status_code == 422
    r = cliente.post(
        f"{API}/ejercicios/{ANIO}/reabrir", json={"motivo": "Ajuste del Concejo"}, headers=h
    )
    assert r.json()["estado"] == "preparacion"
    historial = cliente.get(f"{API}/ejercicios/{ANIO}/historial", headers=h).json()
    assert [x["accion"] for x in historial] == ["reabrir", "cerrar"]
    assert historial[0]["motivo"] == "Ajuste del Concejo"


def test_anular_necesidad_es_baja_controlada(cliente: TestClient) -> None:
    h, s = _hacienda(), _sector()
    cliente.post(f"{API}/ejercicios", json={"anio": ANIO, "pauta_porcentaje": "0"}, headers=h)
    cliente.post(
        f"{API}/responsables",
        json={"email": SECTOR_EMAIL, "nombre": "PRUEBA Responsable", "sector_codigo": "PRB"},
        headers=h,
    )
    nid = cliente.post(f"{API}/ejercicios/{ANIO}/necesidades", json=_necesidad(), headers=s).json()[
        "id"
    ]
    assert cliente.post(f"{API}/necesidades/{nid}/anular", headers=s).json()["estado"] == "anulada"
    visibles = cliente.get(f"{API}/ejercicios/{ANIO}/necesidades", headers=s).json()
    assert visibles == []
    anuladas = cliente.get(
        f"{API}/ejercicios/{ANIO}/necesidades", params={"estado": "anulada"}, headers=s
    ).json()
    assert [x["id"] for x in anuladas] == [nid]


def test_catalogos_y_compartidas_solo_hacienda(cliente: TestClient) -> None:
    h, s = _hacienda(), _sector()
    cliente.post(
        f"{API}/responsables",
        json={"email": SECTOR_EMAIL, "nombre": "PRUEBA Responsable", "sector_codigo": "PRB"},
        headers=h,
    )
    nuevo = {"categoria": "frecuencia", "valor": "PRUEBA-Quincenal", "multiplicador": "24"}
    assert cliente.post(f"{API}/catalogos", json=nuevo, headers=s).status_code == 403
    r = cliente.post(f"{API}/catalogos", json=nuevo, headers=h)
    assert r.status_code == 201, r.text
    assert cliente.post(f"{API}/catalogos", json=nuevo, headers=h).status_code == 409
    sin_mult = cliente.post(
        f"{API}/catalogos", json={"categoria": "frecuencia", "valor": "PRUEBA-X"}, headers=h
    )
    assert sin_mult.status_code == 422
    # Dar de baja un valor lo oculta al sector.
    item = r.json()
    cliente.put(
        f"{API}/catalogos/{item['id']}",
        json={"valor": item["valor"], "multiplicador": "24", "activo": False},
        headers=h,
    )
    valores = {i["valor"] for i in cliente.get(f"{API}/catalogos", headers=s).json()["items"]}
    assert "PRUEBA-Quincenal" not in valores

    # Sacar el sector de prueba de la compartida la quita de su proyección.
    url = f"{API}/compartidas/{COMPARTIDA}"
    assert cliente.put(url, json={"sectores": ["PRB2"]}, headers=s).status_code == 403
    assert cliente.put(url, json={"sectores": ["PRB2"]}, headers=h).json() == ["PRB2"]
    partidas = cliente.get(f"{API}/partidas-habilitadas", params={"sector": "PRB"}, headers=s)
    assert [p["codigo"] for p in partidas.json()] == [DIRECTA]
    assert cliente.put(url, json={"sectores": ["NOEXISTE"]}, headers=h).status_code == 422
