"""Autorización del gasto contra PostgreSQL real: preventiva con saldo, factibilidad, intervención
de Auditoría, dictamen de Asesoría Letrada y decreto; después, remito, factura y compromiso.

Datos de prueba identificables y separados de los reales: oficina «PRBA» (pide), integrantes
`@prueba.test` en las oficinas del circuito, expedientes con letra «ZZZ», proveedor
«PRUEBA-Gasto …» y la partida ficticia 29999999901 con crédito vigente de prueba. Se borran al
terminar con el rol dueño del esquema; los números del año vuelven al último usado. Los eventos
de auditoría no se borran nunca.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from municipal.shared.domain.tiempo import hoy_local
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
EXP = "/api/v1/expedientes"
CONFIG = "/api/v1/expedientes-config"
COMPRAS = "/api/v1/compras"
API = "/api/v1/gasto"
HOY = hoy_local(CFG.municipio_timezone)
ANIO = HOY.year
PARTIDA = "29999999901"
PARTIDA_SIN_CREDITO = "29999999902"

OFICINAS = {
    "pide": "PRBA",
    "compras": "COMP",
    "conta": "CONT",
    "hacienda": "SHAC",
    "auditor": "AUD",
    "legal": "LEG",
    "intendencia": "INT",
    "suministro": "SUM",
    "tesoreria": "TES",
}


def _token(roles: list[str], sub: str, email: str) -> dict[str, str]:
    t = emitir(CFG, roles, sub=sub, email=email, email_verified=True, name=f"PRUEBA {sub}")
    return {"Authorization": f"Bearer {t}"}


def _de(quien: str) -> dict[str, str]:
    return _token(["usuario"], f"{quien}-prueba", f"{quien}@prueba.test")


def _mesa() -> dict[str, str]:
    return _token(["expedientes"], "mesa-prueba", "mesa@prueba.test")


def _admin() -> dict[str, str]:
    return _token(["administrador"], "admin-prueba", "admin@prueba.test")


def _sql(sentencias: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    engine = create_engine(str(CFG.database_migrator_url))
    salida: list[Any] = []
    with engine.begin() as c:
        for s, p in sentencias:
            r = c.execute(text(s), p)
            salida.append(r.fetchall() if r.returns_rows else None)
    engine.dispose()
    return salida


def _limpiar() -> None:
    exp = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'"
    ped = f"SELECT id FROM compras.pedido WHERE expediente_id IN ({exp})"
    prev = f"SELECT id FROM gasto.preventiva WHERE pedido_id IN ({ped})"
    oc = f"SELECT id FROM gasto.orden_compra WHERE preventiva_id IN ({prev})"
    lineas_oc = f"SELECT id FROM gasto.orden_compra_linea WHERE orden_id IN ({oc})"
    pres = f"SELECT id FROM compras.presupuesto WHERE pedido_id IN ({ped})"
    partidas = {"a": PARTIDA, "b": PARTIDA_SIN_CREDITO}
    ordenes = f"SELECT id FROM tesoreria.orden_pago WHERE preventiva_id IN ({prev})"
    pagos = f"SELECT id FROM tesoreria.pago WHERE orden_pago_id IN ({ordenes})"
    cuentas = "SELECT id FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-%'"
    extractos = f"SELECT id FROM bancos.extracto WHERE cuenta_id IN ({cuentas})"
    cajas = "SELECT id FROM caja.caja WHERE nombre LIKE 'PRUEBA-%'"
    dias = f"SELECT id FROM caja.sesion WHERE caja_id IN ({cajas})"
    cobros = f"SELECT id FROM caja.cobro WHERE sesion_id IN ({dias})"
    asientos = "SELECT id FROM contabilidad.asiento WHERE creado_por LIKE 'PRUEBA%'"
    _sql(
        [
            (f"DELETE FROM compras.contratacion WHERE pedido_id IN ({ped})", {}),
            # Libro diario: los asientos los registran usuarios de prueba («PRUEBA …»).
            (f"DELETE FROM contabilidad.asiento_linea WHERE asiento_id IN ({asientos})", {}),
            (
                "DELETE FROM contabilidad.asiento WHERE creado_por LIKE 'PRUEBA%' "
                "AND anula_id IS NOT NULL",
                {},
            ),
            ("DELETE FROM contabilidad.asiento WHERE creado_por LIKE 'PRUEBA%'", {}),
            (
                "UPDATE contabilidad.numerador_asiento n SET ultimo = COALESCE("
                "(SELECT max(numero) FROM contabilidad.asiento a "
                "WHERE a.ejercicio = n.ejercicio), 0)",
                {},
            ),
            # Bancos y caja (etapas 12 a 14): todo cuelga de cuentas y cajas «PRUEBA-…».
            (
                "DELETE FROM bancos.vinculo_contable WHERE actualizado_por LIKE 'PRUEBA%' "
                "OR cuenta_contable_id IN "
                "(SELECT id FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-%')",
                {},
            ),
            ("DELETE FROM contabilidad.cuenta WHERE codigo LIKE 'PRUEBA-%'", {}),
            (f"DELETE FROM bancos.extracto_pendiente WHERE extracto_id IN ({extractos})", {}),
            (f"DELETE FROM bancos.renglon WHERE extracto_id IN ({extractos})", {}),
            (
                "UPDATE bancos.movimiento SET grupo_id = NULL WHERE grupo_id IN "
                f"(SELECT id FROM bancos.grupo WHERE extracto_id IN ({extractos}))",
                {},
            ),
            (f"DELETE FROM bancos.deposito_anterior WHERE cuenta_id IN ({cuentas})", {}),
            (f"DELETE FROM bancos.grupo WHERE extracto_id IN ({extractos})", {}),
            (f"DELETE FROM bancos.extracto WHERE cuenta_id IN ({cuentas})", {}),
            (f"DELETE FROM bancos.liquidacion_tarjeta WHERE cuenta_id IN ({cuentas})", {}),
            ("DELETE FROM bancos.cobro_tarjeta WHERE creado_por LIKE 'PRUEBA%'", {}),
            (
                "DELETE FROM bancos.rendicion_colector WHERE creado_por LIKE 'PRUEBA%' "
                f"OR cuenta_id IN ({cuentas}) OR colector_id IN "
                "(SELECT id FROM bancos.colector WHERE nombre LIKE 'PRUEBA%')",
                {},
            ),
            ("DELETE FROM bancos.colector WHERE nombre LIKE 'PRUEBA%'", {}),
            (
                "DELETE FROM bancos.parte_movimiento WHERE parte_id IN "
                f"(SELECT id FROM bancos.parte WHERE cuenta_id IN ({cuentas}))",
                {},
            ),
            (
                "DELETE FROM bancos.parte_ramo WHERE parte_id IN "
                f"(SELECT id FROM bancos.parte WHERE cuenta_id IN ({cuentas}))",
                {},
            ),
            (f"DELETE FROM bancos.parte WHERE cuenta_id IN ({cuentas})", {}),
            (
                f"DELETE FROM bancos.movimiento WHERE cuenta_id IN ({cuentas}) "
                f"OR pago_id IN ({pagos})",
                {},
            ),
            (f"DELETE FROM bancos.libro WHERE cuenta_id IN ({cuentas})", {}),
            ("DELETE FROM bancos.canal WHERE nombre LIKE 'PRUEBA-%'", {}),
            ("DELETE FROM bancos.correo_mensaje WHERE remitente LIKE '%prueba.test%'", {}),
            (f"DELETE FROM caja.cobro_linea WHERE cobro_id IN ({cobros})", {}),
            (f"DELETE FROM caja.boleta_cobrada WHERE cobro_id IN ({cobros})", {}),
            (f"DELETE FROM caja.liquidacion_cobrada WHERE cobro_id IN ({cobros})", {}),
            (f"DELETE FROM caja.cobro WHERE sesion_id IN ({dias})", {}),
            (f"DELETE FROM caja.deposito WHERE sesion_id IN ({dias})", {}),
            (f"DELETE FROM caja.sesion WHERE caja_id IN ({cajas})", {}),
            ("DELETE FROM caja.caja WHERE nombre LIKE 'PRUEBA-%'", {}),
            (
                "DELETE FROM caja.concepto_rubro WHERE concepto_id IN "
                "(SELECT id FROM caja.concepto WHERE nombre LIKE 'PRUEBA-%')",
                {},
            ),
            ("DELETE FROM caja.concepto WHERE nombre LIKE 'PRUEBA-%'", {}),
            ("DELETE FROM caja.posnet WHERE nombre LIKE 'PRUEBA-%'", {}),
            (
                "UPDATE caja.numerador n SET ultimo = COALESCE("
                "(SELECT max(numero) FROM caja.cobro c WHERE c.anio = n.anio), 0)",
                {},
            ),
            (f"DELETE FROM tesoreria.retencion WHERE pago_id IN ({pagos})", {}),
            (f"DELETE FROM tesoreria.pago WHERE orden_pago_id IN ({ordenes})", {}),
            (f"DELETE FROM gasto.intervencion WHERE orden_pago_id IN ({ordenes})", {}),
            (f"DELETE FROM tesoreria.orden_pago_linea WHERE orden_pago_id IN ({ordenes})", {}),
            (f"DELETE FROM tesoreria.orden_pago WHERE preventiva_id IN ({prev})", {}),
            (
                "DELETE FROM tesoreria.retencion_regla WHERE version_id IN (SELECT id FROM "
                "tesoreria.retencion_version WHERE tipo_id IN (SELECT id FROM "
                "tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%'))",
                {},
            ),
            (
                "DELETE FROM tesoreria.proveedor_retencion WHERE tipo_id IN (SELECT id FROM "
                "tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%')",
                {},
            ),
            (
                "DELETE FROM tesoreria.retencion_exclusion WHERE tipo_id IN (SELECT id FROM "
                "tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%')",
                {},
            ),
            (
                "DELETE FROM tesoreria.retencion_version WHERE tipo_id IN (SELECT id FROM "
                "tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%')",
                {},
            ),
            (
                "DELETE FROM tesoreria.retencion_concepto WHERE tipo_id IN (SELECT id FROM "
                "tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%')",
                {},
            ),
            (
                "DELETE FROM tesoreria.retencion_condicion WHERE tipo_id IN (SELECT id FROM "
                "tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%')",
                {},
            ),
            ("DELETE FROM tesoreria.tipo_retencion WHERE nombre LIKE 'PRUEBA-%'", {}),
            ("DELETE FROM tesoreria.cuenta WHERE banco LIKE 'PRUEBA-%'", {}),
            (
                "UPDATE tesoreria.numerador n SET ultimo = COALESCE(CASE n.tipo "
                "WHEN 'orden_pago' THEN (SELECT max(numero) FROM tesoreria.orden_pago o "
                "WHERE o.anio = n.anio) "
                "ELSE (SELECT max(certificado) FROM tesoreria.retencion r "
                "WHERE r.anio = n.anio) END, 0)",
                {},
            ),
            (
                "UPDATE tesoreria.configuracion SET oficina_tesoreria = 'TES'",
                {},
            ),
            (
                "DELETE FROM gasto.compromiso_linea WHERE compromiso_id IN (SELECT id FROM "
                f"gasto.compromiso WHERE preventiva_id IN ({prev}))",
                {},
            ),
            (f"DELETE FROM gasto.compromiso WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.remito_linea WHERE linea_id IN ({lineas_oc})", {}),
            (f"DELETE FROM gasto.factura_linea WHERE linea_id IN ({lineas_oc})", {}),
            (f"DELETE FROM gasto.remito WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.factura WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.orden_compra_vencimiento WHERE orden_id IN ({oc})", {}),
            (f"DELETE FROM gasto.orden_compra_linea WHERE orden_id IN ({oc})", {}),
            (f"DELETE FROM gasto.orden_compra WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.decreto WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.dictamen WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.intervencion WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.preventiva_linea WHERE preventiva_id IN ({prev})", {}),
            (f"DELETE FROM gasto.preventiva WHERE pedido_id IN ({ped})", {}),
            (
                "UPDATE gasto.numerador n SET ultimo = COALESCE(CASE n.tipo "
                "WHEN 'preventiva' THEN (SELECT max(numero) FROM gasto.preventiva p "
                "WHERE p.anio = n.anio) "
                "WHEN 'compromiso' THEN (SELECT max(numero) FROM gasto.compromiso c "
                "WHERE c.anio = n.anio) "
                "WHEN 'orden_compra' THEN (SELECT max(numero) FROM gasto.orden_compra o "
                "WHERE o.anio = n.anio) "
                "ELSE (SELECT max(numero) FROM gasto.intervencion i WHERE i.anio = n.anio) END, 0)",
                {},
            ),
            ("DELETE FROM gasto.afectado_previo WHERE partida_codigo IN (:a, :b)", partidas),
            (
                "UPDATE gasto.configuracion SET oficina_contaduria = 'CONT', "
                "oficina_hacienda = 'SHAC', oficina_auditoria = 'AUD', oficina_legal = 'LEG', "
                "oficina_intendencia = 'INT', oficina_suministro = 'SUM'",
                {},
            ),
            ("DELETE FROM gasto.forma_contratacion WHERE nombre LIKE 'PRUEBA-%'", {}),
            (f"DELETE FROM compras.precio WHERE presupuesto_id IN ({pres})", {}),
            (
                f"UPDATE compras.pedido_item SET presupuesto_adjudicado_id = NULL "
                f"WHERE pedido_id IN ({ped})",
                {},
            ),
            (f"DELETE FROM compras.presupuesto WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.pedido_item WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.pedido WHERE expediente_id IN ({exp})", {}),
            (
                "UPDATE compras.numerador n SET ultimo = COALESCE("
                "(SELECT max(numero) FROM compras.pedido p WHERE p.anio = n.anio), 0)",
                {},
            ),
            ("DELETE FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-Gasto%'", {}),
            (
                "DELETE FROM presupuesto.ejecucion_historica WHERE partida_codigo IN (:a, :b)",
                partidas,
            ),
            ("DELETE FROM contabilidad.partida WHERE codigo IN (:a, :b)", partidas),
            (f"DELETE FROM asistente.sugerencia WHERE expediente_id IN ({exp})", {}),
            (f"DELETE FROM expedientes.pase WHERE expediente_id IN ({exp})", {}),
            (f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({exp})", {}),
            (f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({exp})", {}),
            ("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'", {}),
            ("DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRB%'", {}),
        ]
    )


def _datos_base() -> str:
    """Partidas ficticias (una con crédito vigente de $ 100.000) y un proveedor inscripto."""
    ahora = datetime.now(UTC)
    pid = str(uuid.uuid4())
    sentencias: list[tuple[str, dict[str, Any]]] = [
        (
            "INSERT INTO contabilidad.partida (codigo, descripcion, tipo, activo, origen, "
            "actualizado_en, actualizado_por) "
            "VALUES (:c, :d, 'gasto', true, 'PRUEBA', :t, 'PRUEBA')",
            {"c": codigo, "d": f"PRUEBA-Gasto partida {codigo[-1]}", "t": ahora},
        )
        for codigo in (PARTIDA, PARTIDA_SIN_CREDITO)
    ]
    sentencias += [
        (
            "INSERT INTO presupuesto.ejecucion_historica (partida_codigo, anio, credito_inicial, "
            "credito_vigente, devengado, pagado, origen) VALUES (:c, :a, 100000, 100000, 0, 0, "
            "'PRUEBA')",
            {"c": PARTIDA, "a": ANIO},
        ),
        (
            "INSERT INTO proveedores.proveedor (id, cuit, razon_social, nombre_fantasia, "
            "domicilio_fiscal, localidad, provincia, codigo_postal, telefono, email, "
            "condicion_iva, ingresos_brutos, estado, motivo_estado, presentada_en, "
            "actualizado_en, enlace_hash, enlace_vence_en) VALUES (:id, '30999999991', "
            "'PRUEBA-Gasto Proveedor', '', 'Calle Ficticia 1', 'Rivadavia', 'San Juan', '5400', "
            "'000', 'gasto@prueba.test', 'responsable_inscripto', '000', 'inscripto', '', :t, :t, "
            ":hash, :vence)",
            {
                "id": pid,
                "t": ahora,
                "hash": uuid.uuid4().hex + uuid.uuid4().hex,
                "vence": ahora + timedelta(days=1),
            },
        ),
    ]
    _sql(sentencias)
    return pid


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c
    _limpiar()


def _pase(c: TestClient, exp_id: str, desde: str, hacia: str) -> None:
    r = c.post(
        f"{EXP}/{exp_id}/pases",
        json={"hacia_oficina": OFICINAS[hacia], "texto": "PRUEBA-Pasen a sus efectos.", "fojas": 1},
        headers=_de(desde),
    )
    assert r.status_code == 201, r.text
    pase = r.json()["pase_pendiente"]["id"]
    r = c.post(f"{EXP}/{exp_id}/pases/{pase}/recibir", headers=_de(hacia))
    assert r.status_code == 200, r.text


def _pedido_adjudicado(c: TestClient, numero: int) -> tuple[str, str]:
    """Expediente ZZZ con un pedido de 50 × $ 1.000 adjudicado y el expediente en Contaduría."""
    proveedor = _datos_base() if numero == 99971 else None
    if proveedor is None:
        proveedor = _sql([("SELECT id FROM proveedores.proveedor WHERE cuit = '30999999991'", {})])[
            0
        ][0][0]
    if numero == 99971:
        r = c.post(
            f"{CONFIG}/oficinas", json={"codigo": "PRBA", "nombre": "PRUEBA-Pide"}, headers=_mesa()
        )
        assert r.status_code == 201, r.text
        for quien, oficina in OFICINAS.items():
            r = c.post(
                f"{CONFIG}/integrantes",
                json={
                    "oficina_codigo": oficina,
                    "email": f"{quien}@prueba.test",
                    "nombre": f"PRUEBA {quien}",
                },
                headers=_mesa(),
            )
            assert r.status_code == 201, r.text
    r = c.post(
        EXP,
        json={
            "numero": numero,
            "letra": "ZZZ",
            "anio": ANIO,
            "asunto": "PRUEBA-Compra de insumos ficticios",
            "fecha_caratula": f"{ANIO}-01-02",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    exp_id = r.json()["id"]
    r = c.post(
        f"{COMPRAS}/pedidos",
        json={
            "expediente_id": exp_id,
            "oficina_destino": "PRBA",
            "justificacion": "PRUEBA-Insumos ficticios",
        },
        headers=_de("pide"),
    )
    assert r.status_code == 201, r.text
    url = f"{COMPRAS}/pedidos/{r.json()['id']}"
    r = c.post(
        f"{url}/items",
        json={"descripcion": "Azúcar", "cantidad": "50", "unidad": "Kilogramo"},
        headers=_de("pide"),
    )
    item = r.json()["items"][0]["id"]
    assert c.post(f"{url}/confirmar", json={"fojas": 1}, headers=_de("pide")).status_code == 200
    _pase(c, exp_id, "pide", "compras")
    r = c.post(
        f"{url}/presupuestos",
        json={"proveedor_id": str(proveedor), "fecha": f"{ANIO}-01-03", "precios": {item: "1000"}},
        headers=_de("compras"),
    )
    assert r.status_code == 201, r.text
    r = c.post(f"{url}/adjudicar", json={"elecciones": {}, "fojas": 1}, headers=_de("compras"))
    assert r.status_code == 200 and r.json()["total_adjudicado"] == "50000.00", r.text
    _pase(c, exp_id, "compras", "conta")
    return exp_id, url.rsplit("/", 1)[1]


def _seguimiento(c: TestClient, exp_id: str, pedido: str) -> dict[str, Any]:
    """Seguimiento de la compra; de paso controla que diga lo mismo que el expediente."""
    r = c.get(f"{COMPRAS}/pedidos/{pedido}/seguimiento", headers=_admin())
    assert r.status_code == 200, r.text
    s: dict[str, Any] = r.json()
    circuito = c.get(f"/api/v1/asistente/expedientes/{exp_id}/circuito", headers=_admin()).json()
    assert s["etapas"] == circuito["etapas"]
    return s


def _forma(c: TestClient) -> str:
    formas = c.get(f"{API}/formas?activas=true", headers=_de("conta")).json()
    return next(f["id"] for f in formas if f["nombre"] == "Compra Directa General")


def _autorizado(c: TestClient) -> tuple[str, str, dict[str, Any]]:
    """Pedido de 50 × $ 1.000 con decreto; el expediente en Compras para hacer la orden."""
    exp_id, pedido = _pedido_adjudicado(c, 99971)
    url = f"{API}/pedidos/{pedido}"
    pasos: list[tuple[str, str, str, dict[str, Any]]] = [
        (
            "conta",
            "hacienda",
            "preventiva",
            {
                "forma_id": _forma(c),
                "lineas": [{"partida": PARTIDA, "importe": "50000"}],
                "fojas": 1,
            },
        ),
        ("hacienda", "auditor", "factibilidad", {"fojas": 0}),
        (
            "auditor",
            "legal",
            "intervencion",
            {"resultado": "favorable", "observaciones": "", "fojas": 1},
        ),
        (
            "legal",
            "intendencia",
            "dictamen",
            {"conforme": True, "texto": "PRUEBA-Conforme la normativa.", "fojas": 1},
        ),
        (
            "intendencia",
            "compras",
            "decreto",
            {"numero": 999462, "fecha": HOY.isoformat(), "fojas": 1},
        ),
    ]
    for quien, sigue, paso, cuerpo in pasos:
        r = c.post(f"{url}/{paso}", json=cuerpo, headers=_de(quien))
        assert r.status_code == 200, r.text
        _pase(c, exp_id, quien, sigue)
    return exp_id, pedido, r.json()


def _ordenar(c: TestClient, url: str, proveedor: str, **extra: Any) -> dict[str, Any]:
    """Compras hace la orden de compra; devuelve la orden."""
    r = c.post(
        f"{url}/ordenes-compra",
        json={"proveedor_id": proveedor, "fojas": 1, **extra},
        headers=_de("compras"),
    )
    assert r.status_code == 200, r.text
    orden: dict[str, Any] = r.json()["ejecucion"]["proveedores"][0]["orden"]
    return orden


def _remito(orden: dict[str, Any], numero: str, cantidad: str, **linea: str) -> dict[str, Any]:
    return {
        "orden_id": orden["id"],
        "numero": numero,
        "fecha": HOY.isoformat(),
        "lineas": [{"linea_id": orden["renglones"][0]["id"], "cantidad": cantidad, **linea}],
        "fojas": 1,
    }


def _factura(
    orden: dict[str, Any], numero: int, cantidad: str, importe: str, precio: str = "1000"
) -> dict[str, Any]:
    """Factura B por todas las entregas sin facturar de la orden."""
    return {
        "orden_id": orden["id"],
        "remitos": [e["id"] for e in orden["entregas"] if e["factura_id"] is None],
        "lineas": [
            {"linea_id": orden["renglones"][0]["id"], "cantidad": cantidad, "precio": precio}
        ],
        "tipo": "B",
        "punto_venta": 3,
        "numero": numero,
        "fecha": HOY.isoformat(),
        "importe": importe,
        "fojas": 1,
    }


def test_circuito_preventiva_a_decreto(cliente: TestClient) -> None:
    exp_id, pedido = _pedido_adjudicado(cliente, 99971)
    url = f"{API}/pedidos/{pedido}"
    forma = _forma(cliente)
    linea = [{"partida": PARTIDA, "importe": "50.000,00"}]

    e = cliente.get(url, headers=_de("conta")).json()
    assert e["paso"] == "preventiva" and e["acciones"]["preventiva"] is True
    assert e["total_adjudicado"] == "50000.00"
    assert e["proveedores"] == [{"nombre": "PRUEBA-Gasto Proveedor", "total": "50000.00"}]
    # Otra oficina no hace la preventiva; Hacienda tampoco la factibilidad antes de tiempo.
    cuerpo = {"forma_id": forma, "lineas": linea, "fojas": 1}
    assert cliente.post(f"{url}/preventiva", json=cuerpo, headers=_de("auditor")).status_code == 403
    assert cliente.post(f"{url}/factibilidad", json={}, headers=_de("hacienda")).status_code == 403

    # Saldo = crédito vigente − lo afectado antes − preventivas. Lo afectado lo carga Contaduría.
    afectado = f"{API}/saldos/{PARTIDA}/afectado"
    assert (
        cliente.put(afectado, json={"anio": ANIO, "importe": "1"}, headers=_de("pide")).status_code
        == 403
    )
    r = cliente.put(afectado, json={"anio": ANIO, "importe": "60.000"}, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["saldo"] == "40000.00", r.text
    r = cliente.post(f"{url}/preventiva", json=cuerpo, headers=_de("conta"))
    assert r.status_code == 422 and "saldo suficiente" in r.json()["mensaje"]
    r = cliente.put(afectado, json={"anio": ANIO, "importe": "30.000,00"}, headers=_de("conta"))
    assert r.json()["saldo"] == "70000.00"

    # Los importes tienen que sumar lo adjudicado y la partida tener crédito cargado.
    mal = {**cuerpo, "lineas": [{"partida": PARTIDA, "importe": "49.999,99"}]}
    r = cliente.post(f"{url}/preventiva", json=mal, headers=_de("conta"))
    assert r.status_code == 422 and "tienen que coincidir" in r.json()["mensaje"]
    sin_credito = {**cuerpo, "lineas": [{"partida": PARTIDA_SIN_CREDITO, "importe": "50000"}]}
    r = cliente.post(f"{url}/preventiva", json=sin_credito, headers=_de("conta"))
    assert r.status_code == 422 and "crédito vigente" in r.json()["mensaje"]

    # Contaduría sigue la numeración que trae (por ejemplo, desde la 3007).
    previo = cliente.get(f"{API}/numeracion?anio={ANIO}", headers=_de("conta")).json()
    proximo = max(previo["preventiva"], 3007)
    r = cliente.put(
        f"{API}/numeracion",
        json={"tipo": "preventiva", "anio": ANIO, "proximo": proximo},
        headers=_de("conta"),
    )
    assert r.status_code == 200 and r.json()["preventiva"] == proximo, r.text
    r = cliente.put(
        f"{API}/numeracion",
        json={"tipo": "intervencion", "anio": ANIO, "proximo": 7301},
        headers=_de("conta"),
    )
    assert r.status_code == 403  # la de intervenciones la fija Auditoría

    assert (
        cliente.post(
            f"{url}/preventiva", json={**cuerpo, "fojas": 0}, headers=_de("conta")
        ).status_code
        == 422
    )
    r = cliente.post(f"{url}/preventiva", json=cuerpo, headers=_de("conta"))
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["preventiva"]["numero"] == proximo and e["paso"] == "factibilidad"
    assert e["preventiva"]["lineas"][0]["saldo_previo"] == "70000.00"
    saldo = next(
        s
        for s in cliente.get(f"{API}/saldos", headers=_de("conta")).json()
        if s["partida"] == PARTIDA
    )
    assert (saldo["preventivas"], saldo["saldo"]) == ("50000.00", "20000.00")
    act = cliente.get(f"{EXP}/{exp_id}", headers=_de("conta")).json()["actuaciones"][-1]
    assert f"imputación preventiva n.º {proximo}/{ANIO}" in act["texto"]
    assert "Compra Directa General" in act["texto"] and "$ 50.000,00" in act["texto"]
    assert cliente.post(f"{url}/preventiva", json=cuerpo, headers=_de("conta")).status_code == 422

    # Hacienda: factibilidad financiera (sobre la misma hoja: 0 fojas).
    _pase(cliente, exp_id, "conta", "hacienda")
    r = cliente.post(f"{url}/factibilidad", json={"fojas": 0}, headers=_de("hacienda"))
    assert r.status_code == 200 and r.json()["paso"] == "intervencion", r.text

    # Auditoría: una intervención observada vuelve a pedir intervención.
    _pase(cliente, exp_id, "hacienda", "auditor")
    base = {"resultado": "observada", "observaciones": "", "fojas": 1}
    r = cliente.post(f"{url}/intervencion", json=base, headers=_de("auditor"))
    assert r.status_code == 422  # sin observaciones
    base["observaciones"] = "PRUEBA-Falta la constancia de ARCA del proveedor."
    r = cliente.post(f"{url}/intervencion", json=base, headers=_de("auditor"))
    assert r.status_code == 200 and r.json()["paso"] == "intervencion", r.text
    primera = r.json()["intervenciones"][0]["numero"]
    base = {
        "resultado": "favorable_salvedades",
        "observaciones": "PRUEBA-Hacienda debe emitir la factibilidad conforme a la ley.",
        "fojas": 1,
    }
    r = cliente.post(f"{url}/intervencion", json=base, headers=_de("auditor"))
    assert r.status_code == 200 and r.json()["paso"] == "dictamen", r.text
    assert r.json()["intervenciones"][1]["numero"] == primera + 1
    assert r.json()["intervenciones"][1]["resultado_etiqueta"] == "Favorable, con salvedades"

    # Asesoría Letrada: dictamen conforme.
    _pase(cliente, exp_id, "auditor", "legal")
    dic = {"conforme": True, "texto": "PRUEBA-Conforme la normativa de compra directa.", "fojas": 1}
    assert cliente.post(f"{url}/dictamen", json=dic, headers=_de("conta")).status_code == 403
    r = cliente.post(f"{url}/dictamen", json=dic, headers=_de("legal"))
    assert r.status_code == 200 and r.json()["paso"] == "decreto", r.text

    # Intendencia registra el decreto con el número que le dio el registro de decretos.
    _pase(cliente, exp_id, "legal", "intendencia")
    futuro = (HOY + timedelta(days=1)).isoformat()
    r = cliente.post(
        f"{url}/decreto",
        json={"numero": 3462, "fecha": futuro, "fojas": 1},
        headers=_de("intendencia"),
    )
    assert r.status_code == 422
    r = cliente.post(
        f"{url}/decreto",
        json={"numero": 999462, "fecha": HOY.isoformat(), "fojas": 1},
        headers=_de("intendencia"),
    )
    assert r.status_code == 200, r.text
    fin = r.json()
    assert fin["paso"] == "autorizado" and fin["decreto"]["numero"] == 999462
    assert "a favor de PRUEBA-Gasto Proveedor por $ 50.000,00" in fin["decreto"]["texto"]
    d = cliente.get(f"{EXP}/{exp_id}", headers=_de("intendencia")).json()
    assert d["expediente"]["ultimo_folio"] == 13
    # Fojas: pedido 1, pase 1, cuadro 1, pase 1, preventiva 1, pase 1, (factibilidad 0), pase 1,
    # intervención 1 + 1, pase 1, dictamen 1, pase 1, decreto 1 = 13.

    # Con el decreto, la preventiva ya no se anula.
    _pase(cliente, exp_id, "intendencia", "conta")
    r = cliente.post(
        f"{url}/anular", json={"motivo": "PRUEBA-Ya no se compra."}, headers=_de("conta")
    )
    assert r.status_code == 422

    # --- Orden de compra, remito conformado, factura y compromiso ------------------------------
    assert fin["ejecucion"]["etapa"] == "orden_compra"
    prov = fin["ejecucion"]["proveedores"][0]["proveedor_id"]
    # Contaduría no hace la orden; el compromiso todavía no corresponde.
    r = cliente.post(
        f"{url}/ordenes-compra", json={"proveedor_id": prov, "fojas": 1}, headers=_de("conta")
    )
    assert r.status_code == 403
    r = cliente.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 422 and "falta la orden de compra" in r.json()["mensaje"], r.text

    _pase(cliente, exp_id, "conta", "compras")
    assert _seguimiento(cliente, exp_id, pedido)["fila"]["grupo"] == "orden_compra"
    r = cliente.post(
        f"{url}/ordenes-compra",
        json={"proveedor_id": str(uuid.uuid4()), "fojas": 1},
        headers=_de("compras"),
    )
    assert r.status_code == 422 and "decreto" in r.json()["mensaje"]
    equivocada = _ordenar(cliente, url, prov, plazo_entrega="1 día")
    r = cliente.post(
        f"{url}/ordenes-compra", json={"proveedor_id": prov, "fojas": 1}, headers=_de("compras")
    )
    assert r.status_code == 422 and "ya tiene la orden de compra" in r.json()["mensaje"]
    r = cliente.post(
        f"{url}/ordenes-compra/{equivocada['id']}/anular",
        json={"motivo": "PRUEBA-Plazo equivocado"},
        headers=_de("compras"),
    )
    assert r.status_code == 200 and r.json()["ejecucion"]["etapa"] == "orden_compra", r.text
    assert len(r.json()["ejecucion"]["ordenes_anuladas"]) == 1
    # Compras sigue su numeración de órdenes.
    r = cliente.put(
        f"{API}/numeracion",
        json={"tipo": "orden_compra", "anio": ANIO, "proximo": equivocada["numero"] + 5},
        headers=_de("conta"),
    )
    assert r.status_code == 403
    r = cliente.put(
        f"{API}/numeracion",
        json={"tipo": "orden_compra", "anio": ANIO, "proximo": equivocada["numero"] + 5},
        headers=_de("compras"),
    )
    assert r.status_code == 200, r.text
    orden = _ordenar(cliente, url, prov, plazo_entrega="10 días", lugar_entrega="PRUEBA-Depósito")
    assert orden["numero"] == equivocada["numero"] + 5 and orden["importe"] == "50000.00"
    assert orden["estado"] == "pendiente" and orden["renglones"][0]["pendiente"] == "50.000"
    act = cliente.get(f"{EXP}/{exp_id}", headers=_de("compras")).json()["actuaciones"][-1]
    assert f"Orden de compra n.º {orden['numero']}/{ANIO}" in act["texto"]
    assert "50 Kilogramo de Azúcar: $ 50.000,00" in act["texto"]
    r = cliente.get(f"{url}/ordenes-compra/{orden['id']}/pdf", headers=_de("compras"))
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = cliente.get(f"{url}/ordenes-compra/{uuid.uuid4()}/pdf", headers=_de("compras"))
    assert r.status_code == 404

    _pase(cliente, exp_id, "compras", "suministro")
    e = cliente.get(url, headers=_de("suministro")).json()
    assert e["ejecucion"]["acciones"]["remito"] is True
    remito = _remito(orden, "0001-00010287", "50")
    r = cliente.post(f"{url}/remitos", json={**remito, "numero": "R#1"}, headers=_de("suministro"))
    assert r.status_code == 422
    r = cliente.post(
        f"{url}/remitos",
        json={**remito, "orden_id": str(uuid.uuid4())},
        headers=_de("suministro"),
    )
    assert r.status_code == 404
    r = cliente.post(f"{url}/remitos", json=remito, headers=_de("suministro"))
    assert r.status_code == 200, r.text
    x = r.json()["ejecucion"]
    entrega = x["proveedores"][0]["orden"]["entregas"][0]
    assert x["etapa"] == "facturas" and entrega["numero"] == "0001-00010287"
    assert cliente.post(f"{url}/remitos", json=remito, headers=_de("suministro")).status_code == 422
    # Un remito equivocado se anula con motivo (constancia sin fojas) y se carga de nuevo.
    r = cliente.post(
        f"{url}/remitos/{entrega['id']}/anular",
        json={"motivo": "PRUEBA-Número de remito equivocado"},
        headers=_de("suministro"),
    )
    assert r.status_code == 200 and r.json()["ejecucion"]["etapa"] == "recepcion", r.text
    assert len(r.json()["ejecucion"]["remitos_anulados"]) == 1
    r = cliente.post(f"{url}/remitos", json=remito, headers=_de("suministro"))
    assert r.status_code == 200, r.text
    orden = r.json()["ejecucion"]["proveedores"][0]["orden"]

    # Compras agrega la factura: coincide con la orden y con lo recibido.
    _pase(cliente, exp_id, "suministro", "compras")
    factura = {**_factura(orden, 99901509, "50", "49.999,99"), "cae": "86485234153348"}
    r = cliente.post(f"{url}/facturas", json=factura, headers=_de("compras"))
    assert r.status_code == 422 and "tienen que coincidir" in r.json()["mensaje"], r.text
    r = cliente.post(
        f"{url}/facturas",
        json={**factura, "importe": "50.000", "cae": "123"},
        headers=_de("compras"),
    )
    assert r.status_code == 422 and "CAE" in r.json()["mensaje"]
    r = cliente.post(
        f"{url}/facturas", json={**factura, "importe": "50.000,00"}, headers=_de("compras")
    )
    assert r.status_code == 200, r.text
    x = r.json()["ejecucion"]
    assert x["etapa"] == "compromiso" and x["a_comprometer"] == "50000.00"
    comprobante = x["proveedores"][0]["orden"]["facturas"][0]["comprobante"]
    assert comprobante == "Factura B 00003-99901509"
    act = cliente.get(f"{EXP}/{exp_id}", headers=_de("compras")).json()["actuaciones"][-1]
    assert "Factura B 00003-99901509 de PRUEBA-Gasto Proveedor" in act["texto"]

    # Contaduría emite el compromiso de gastos con su numeración (por ejemplo, desde la 3300).
    _pase(cliente, exp_id, "compras", "conta")
    previo = cliente.get(f"{API}/numeracion?anio={ANIO}", headers=_de("conta")).json()
    proximo_c = max(previo["compromiso"], 3300)
    r = cliente.put(
        f"{API}/numeracion",
        json={"tipo": "compromiso", "anio": ANIO, "proximo": proximo_c},
        headers=_de("conta"),
    )
    assert r.status_code == 200 and r.json()["compromiso"] == proximo_c, r.text
    r = cliente.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta"))
    assert r.status_code == 200, r.text
    x = r.json()["ejecucion"]
    assert x["etapa"] == "comprometido" and x["compromisos"][0]["numero"] == proximo_c
    assert x["compromisos"][0]["importe"] == "50000.00"
    assert not any(x["acciones"].values())
    act = cliente.get(f"{EXP}/{exp_id}", headers=_de("conta")).json()["actuaciones"][-1]
    assert f"compromiso de gastos n.º {proximo_c}/{ANIO}" in act["texto"]
    assert "decreto n.º 999462" in act["texto"] and "imputan definitivamente" in act["texto"]
    assert "Quedan sin comprometer" not in act["texto"]
    assert (
        cliente.post(f"{url}/compromiso", json={"fojas": 1}, headers=_de("conta")).status_code
        == 422
    )
    filas = cliente.get(f"{API}/preventivas", headers=_de("conta")).json()
    fila = next(f for f in filas if f["pedido_id"] == pedido)
    assert fila["etapa"] == "comprometido"
    d = cliente.get(f"{EXP}/{exp_id}", headers=_de("conta")).json()
    assert d["expediente"]["ultimo_folio"] == 24, d["expediente"]["ultimo_folio"]
    # 13 + pase a Contaduría 1 + pase a Compras 1 + orden 1 (+ anulación 0) + orden 1 + pase a
    # Suministro 1 + remito 1 (+ anulación 0) + remito 1 + pase a Compras 1 + factura 1
    # + pase a Contaduría 1 + compromiso 1 = 24.


def test_anular_libera_saldo_y_visibilidad(cliente: TestClient) -> None:
    _, pedido = _pedido_adjudicado(cliente, 99971)
    url = f"{API}/pedidos/{pedido}"
    cuerpo = {
        "forma_id": _forma(cliente),
        "lineas": [{"partida": PARTIDA, "importe": "50000"}],
        "fojas": 1,
    }
    assert cliente.post(f"{url}/preventiva", json=cuerpo, headers=_de("conta")).status_code == 200

    # Un segundo pedido no tiene saldo: quedan $ 50.000 y pide otros $ 50.000... sí alcanza;
    # con lo afectado antes en $ 10.000 ya no.
    r = cliente.put(
        f"{API}/saldos/{PARTIDA}/afectado",
        json={"anio": ANIO, "importe": "10000"},
        headers=_de("conta"),
    )
    assert r.json()["saldo"] == "40000.00"
    otro_exp, otro = _pedido_adjudicado(cliente, 99972)
    r = cliente.post(f"{API}/pedidos/{otro}/preventiva", json=cuerpo, headers=_de("conta"))
    assert r.status_code == 422 and "saldo suficiente" in r.json()["mensaje"]

    # Anular (con motivo) libera el saldo y deja constancia; el pedido puede tener otra.
    r = cliente.post(f"{url}/anular", json={"motivo": "corto"}, headers=_de("conta"))
    assert r.status_code == 422
    r = cliente.post(
        f"{url}/anular", json={"motivo": "PRUEBA-Se cambia la partida."}, headers=_de("conta")
    )
    assert r.status_code == 200 and r.json()["paso"] == "preventiva", r.text
    assert len(r.json()["anuladas"]) == 1
    r = cliente.post(f"{API}/pedidos/{otro}/preventiva", json=cuerpo, headers=_de("conta"))
    assert r.status_code == 200, r.text

    # Con la preventiva vigente, Compras no puede reabrir el cuadro.
    _pase(cliente, otro_exp, "conta", "compras")
    r = cliente.post(
        f"{COMPRAS}/pedidos/{otro}/reabrir",
        json={"motivo": "PRUEBA-Corregir un precio"},
        headers=_de("compras"),
    )
    assert r.status_code == 422 and "anularla primero" in r.json()["mensaje"]

    # Quien no integra oficinas no ve nada; una oficina por la que no pasó, tampoco.
    nadie = _token(["usuario"], "nadie-prueba", "nadie@prueba.test")
    assert cliente.get(url, headers=nadie).status_code == 403
    assert cliente.get(url, headers=_de("legal")).status_code == 404
    assert cliente.get(url, headers=_admin()).status_code == 200
    filas = cliente.get(f"{API}/preventivas", headers=_de("conta")).json()
    assert {f["paso_etiqueta"] for f in filas} >= {"Anulada"}

    # La configuración la cambia solo un administrador.
    conf = {
        "oficina_contaduria": "CONT",
        "oficina_hacienda": "SHAC",
        "oficina_auditoria": "AUD",
        "oficina_legal": "LEG",
        "oficina_intendencia": "INT",
        "oficina_suministro": "SUM",
    }
    assert cliente.put(f"{API}/configuracion", json=conf, headers=_de("conta")).status_code == 403
    r = cliente.put(
        f"{API}/configuracion", json={**conf, "oficina_legal": "NOEXISTE"}, headers=_admin()
    )
    assert r.status_code == 422
    assert cliente.put(f"{API}/configuracion", json=conf, headers=_admin()).status_code == 200
    r = cliente.post(f"{API}/formas", json={"nombre": "PRUEBA-Licitación"}, headers=_de("conta"))
    assert r.status_code == 403
    r = cliente.post(f"{API}/formas", json={"nombre": "PRUEBA-Licitación"}, headers=_admin())
    assert r.status_code == 201
    assert (
        cliente.post(
            f"{API}/formas", json={"nombre": "PRUEBA-Licitación"}, headers=_admin()
        ).status_code
        == 409
    )
