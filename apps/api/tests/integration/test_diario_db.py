"""Libro diario, mayor y balance de sumas y saldos contra PostgreSQL real.

Datos de prueba identificables: cuentas bancarias «PRUEBA-…», cuentas patrimoniales
«PRUEBA-…», integrantes `@prueba.test` (Tesorería, Contaduría y Auditoría). Importes ficticios.
Los asientos los registran usuarios «PRUEBA …» y se borran al terminar (limpieza de
`test_gasto_db`); los números del ejercicio vuelven al último usado.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from municipal.modules.bancos.domain.planilla import leer_xlsx
from tests.integration.test_bancos_caja_db import BAN, INICIO, _cuenta, _dia
from tests.integration.test_gasto_db import (
    CFG,
    HOY,
    _admin,
    _de,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

CON = "/api/v1/contabilidad"


def _integrantes() -> None:
    ahora = datetime.now(UTC)
    _sql(
        [
            (
                "INSERT INTO expedientes.integrante (id, oficina_codigo, email, nombre, activo, "
                "actualizado_en, actualizado_por) "
                "VALUES (:id, :of, :email, :n, true, :t, 'PRUEBA')",
                {
                    "id": str(uuid.uuid4()),
                    "of": of,
                    "email": email,
                    "n": f"PRUEBA {of}",
                    "t": ahora,
                },
            )
            for of, email in (
                ("TES", "tesoreria@prueba.test"),
                ("CONT", "conta@prueba.test"),
                ("AUD", "auditor@prueba.test"),
            )
        ]
    )


def _cuentas_patrimoniales() -> dict[str, str]:
    ahora = datetime.now(UTC)
    uuids = {k: str(uuid.uuid4()) for k in ("ba", "bb", "deb", "caja", "baja")}
    _sql(
        [
            (
                "INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, "
                "actualizado_en, actualizado_por) VALUES (:id, :cod, :n, NULL, true, :act, :t, "
                "'PRUEBA')",
                {"id": uuids[k], "cod": cod, "n": n, "act": act, "t": ahora},
            )
            for k, cod, n, act in (
                ("ba", "PRUEBA-1.1.1.02", "Banco A", True),
                ("bb", "PRUEBA-1.1.1.03", "Banco B", True),
                ("deb", "PRUEBA-5.1.1", "Gastos bancarios", True),
                ("caja", "PRUEBA-1.1.1.01", "Caja", True),
                ("baja", "PRUEBA-9.9.9", "Dada de baja", False),
            )
        ]
    )
    return {k: f"cuenta:{v}" for k, v in uuids.items()}


def _app_sql(sentencia: str) -> None:
    """Ejecuta con el rol de la aplicación (sin permisos de dueño)."""
    engine = create_engine(str(CFG.database_url))
    with engine.begin() as c:
        c.execute(text(sentencia))


def _movs(c: TestClient, a: str, b: str) -> None:
    for cta in (a, b):
        libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "1.000"}
        r = c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria"))
        assert r.status_code == 204, r.text
    for tipo, monto in (("transferencia_recibida", "200"), ("debito_bancario", "15,50")):
        r = c.post(
            f"{BAN}/cuentas/{a}/movimientos",
            json={"tipo": tipo, "fecha": _dia(5), "importe": monto, "concepto": "PRUEBA-A"},
            headers=_de("tesoreria"),
        )
        assert r.status_code == 201, r.text
    r = c.post(
        f"{BAN}/transferencias",
        json={
            "origen": a,
            "destino": b,
            "fecha": _dia(4),
            "importe": "100",
            "concepto": "PRUEBA-Entre cuentas",
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text


def test_libro_diario_mayor_y_balance(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    ids = _cuentas_patrimoniales()
    a = _cuenta(c, "PRUEBA-Banco Diario", "999-7")
    b = _cuenta(c, "PRUEBA-Banco Diario Destino", "999-8")
    _movs(c, a, b)
    desde, hasta = INICIO.isoformat(), HOY.isoformat()
    periodo = {"desde": desde, "hasta": hasta}

    # Descarga del libro banco en Excel y PDF, con el período y los filtros de la pantalla.
    url_desc = f"{BAN}/cuentas/{a}/libro/descargar"
    r = c.get(
        url_desc, params={"formato": "xlsx", **periodo, "texto": "prueba-a"}, headers=_de("conta")
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in r.headers["content-disposition"]
    filas = leer_xlsx(r.content)
    datos = [f for f in filas if f and f[0][:2].isdigit() and len(f) > 6]
    assert len(datos) == 2 and all(f[1] == "PRUEBA-A" for f in datos), filas
    assert any(f and f[0].startswith("Filtro:") for f in filas)
    r = c.get(url_desc, params={"formato": "pdf", **periodo}, headers=_de("auditor"))
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert (
        c.get(url_desc, params={"formato": "pdf", **periodo}, headers=_de("pide")).status_code
        == 403
    )
    assert (
        c.get(url_desc, params={"formato": "doc", **periodo}, headers=_de("conta")).status_code
        == 422
    )

    # Quién ve y quién registra.
    ac = c.get(f"{CON}/diario/acceso", headers=_de("conta")).json()
    assert (ac["ve"], ac["registra"], ac["hoy"]) == (True, True, HOY.isoformat())
    ac = c.get(f"{CON}/diario/acceso", headers=_de("auditor")).json()
    assert (ac["ve"], ac["registra"]) == (True, False)
    assert c.get(f"{CON}/diario/acceso", headers=_admin()).json()["registra"] is False
    assert c.get(f"{CON}/asientos", params=periodo, headers=_de("pide")).status_code == 403
    assert c.get(f"{CON}/asientos", params=periodo, headers=_de("tesoreria")).status_code == 403

    # Cuentas para elegir: patrimoniales imputables y activas, y partidas.
    opciones = {x["codigo"]: x for x in c.get(f"{CON}/diario/cuentas", headers=_de("conta")).json()}
    assert "PRUEBA-1.1.1.01" in opciones and "PRUEBA-9.9.9" not in opciones
    assert opciones["10101010101"]["id"] == "partida:10101010101"

    # Asiento a mano: validaciones de partida doble y permisos.
    nuevo: dict[str, Any] = {
        "fecha": _dia(6),
        "concepto": "PRUEBA-Apertura de caja",
        "lineas": [
            {"cuenta_id": ids["caja"], "debe": "500"},
            {"cuenta_id": "partida:10101010101", "haber": "500", "detalle": "PRUEBA-Tasas"},
        ],
    }
    assert c.post(f"{CON}/asientos", json=nuevo, headers=_de("auditor")).status_code == 403
    assert c.post(f"{CON}/asientos", json=nuevo, headers=_admin()).status_code == 403
    malos: list[tuple[dict[str, Any], str]] = [
        ({**nuevo, "lineas": nuevo["lineas"][:1]}, "al menos dos"),
        (
            {
                **nuevo,
                "lineas": [
                    {"cuenta_id": ids["caja"], "debe": "500"},
                    {"cuenta_id": ids["ba"], "haber": "499.99"},
                ],
            },
            "no balancea",
        ),
        (
            {
                **nuevo,
                "lineas": [
                    {"cuenta_id": ids["caja"], "debe": "500", "haber": "500"},
                    {"cuenta_id": ids["ba"], "haber": "500"},
                ],
            },
            "uno solo",
        ),
        ({**nuevo, "fecha": (HOY + timedelta(days=1)).isoformat()}, "posterior a hoy"),
        ({**nuevo, "concepto": "x"}, "concepto"),
        (
            {
                **nuevo,
                "lineas": [
                    {"cuenta_id": ids["baja"], "debe": "500"},
                    {"cuenta_id": ids["ba"], "haber": "500"},
                ],
            },
            "imputable y activa",
        ),
    ]
    for cuerpo, texto in malos:
        r = c.post(f"{CON}/asientos", json=cuerpo, headers=_de("conta"))
        assert r.status_code == 422 and texto in r.json()["mensaje"], (texto, r.text)
    otra = {**nuevo, "lineas": [{"cuenta_id": f"cuenta:{uuid.uuid4()}", "debe": "1"}] * 2}
    assert c.post(f"{CON}/asientos", json=otra, headers=_de("conta")).status_code == 422

    r = c.post(f"{CON}/asientos", json=nuevo, headers=_de("conta"))
    assert r.status_code == 201, r.text
    manual = r.json()
    assert manual["ejercicio"] == int(_dia(6)[:4])

    # Asientos propuestos de Tesorería: sin vínculos no pasan.
    pend_url = f"{CON}/tesoreria/pendientes"
    q = {"cuenta_id": a, **periodo}
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    assert len(p["propuestos"]) == 3 and not any(x["completo"] for x in p["propuestos"])
    pasar = {"cuenta_id": a, **periodo, "movimientos": [p["propuestos"][0]["movimiento_id"]]}
    r = c.post(f"{CON}/tesoreria/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 422 and "falta vincular" in r.json()["mensaje"], r.text

    # Asiento de un movimiento, visto desde el libro banco: propuesto e incompleto.
    def asiento_mov(id_mov: str, quien: str = "conta") -> Any:
        return c.get(f"{CON}/tesoreria/movimientos/{id_mov}/asiento", headers=_de(quien))

    deb_mov = next(x for x in p["propuestos"] if x["tipo"] == "Débito del banco")
    v = asiento_mov(deb_mov["movimiento_id"], "auditor").json()
    assert (v["estado"], v["completo"], v["diario"]) == ("propuesto", False, None), v
    assert v["faltan"] and len(v["propuesto"]) == 2
    assert asiento_mov(deb_mov["movimiento_id"], "pide").status_code == 403
    assert asiento_mov(str(uuid.uuid4())).status_code == 404
    # La transferencia que entra en la cuenta B no lleva asiento propio.
    libro_b = c.get(f"{BAN}/cuentas/{b}/libro", params=periodo, headers=_de("conta")).json()
    entrada = next(x for x in libro_b["movimientos"] if x["tipo"] == "transferencia_entrada")
    v = asiento_mov(entrada["id"]).json()
    assert v["estado"] == "sin_asiento" and "cuenta que la envió" in v["motivo"], v

    # Contaduría vincula y pasa todo; Auditoría no puede pasar.
    todo = {
        "vinculos": [
            {"clave": f"banco:{a}", "cuenta_id": ids["ba"]},
            {"clave": f"banco:{b}", "cuenta_id": ids["bb"]},
            {"clave": "tipo:debito_bancario", "cuenta_id": ids["deb"]},
            {"clave": "tipo:transferencia_recibida", "cuenta_id": "partida:10101010101"},
        ]
    }
    assert c.put(f"{BAN}/vinculos-contables", json=todo, headers=_de("conta")).is_success
    p = c.get(pend_url, params=q, headers=_de("auditor")).json()
    assert all(x["completo"] and x["en_diario"] is None for x in p["propuestos"]), p
    todos = [x["movimiento_id"] for x in p["propuestos"]]
    pasar = {"cuenta_id": a, **periodo, "movimientos": todos}
    assert c.post(f"{CON}/tesoreria/pasar", json=pasar, headers=_de("auditor")).status_code == 403
    r = c.post(f"{CON}/tesoreria/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["pasados"] == 3, r.text
    # No se pasa dos veces.
    r = c.post(f"{CON}/tesoreria/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 422 and "ya está en el diario" in r.json()["mensaje"]
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    assert all(x["en_diario"] for x in p["propuestos"])
    v = asiento_mov(deb_mov["movimiento_id"]).json()
    numero_deb = next(x for x in p["propuestos"] if x["tipo"] == "Débito del banco")["en_diario"]
    assert v["estado"] == "diario" and v["completo"] and v["propuesto"] is None, v
    assert f"{v['diario']['numero']}/{v['diario']['ejercicio']}" == numero_deb["numero"]
    assert [(li["debe"], li["haber"]) for li in v["diario"]["lineas"]] == [
        ("15.50", "0.00"),
        ("0.00", "15.50"),
    ]
    # La conciliación muestra el número del diario.
    ext = {
        "cuenta_id": a,
        "desde": desde,
        "hasta": hasta,
        "saldo_inicial": "1.000",
        "saldo_final": "1.084,50",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    d = c.get(f"{BAN}/conciliaciones/{r.json()['id']}/asientos", headers=_de("conta")).json()
    assert all(x["en_diario"] for x in d["asientos"])

    # Libro diario: numeración correlativa, Debe = Haber.
    dia = c.get(f"{CON}/asientos", params=periodo, headers=_de("auditor")).json()
    nuestros = [x for x in dia["asientos"] if x["creado_por"].startswith("PRUEBA")]
    assert len(nuestros) == 4
    numeros = sorted(x["numero"] for x in nuestros)
    assert numeros == list(range(numeros[0], numeros[0] + 4))
    assert Decimal(dia["debe"]) == Decimal(dia["haber"])
    deb = next(x for x in nuestros if "Débito del banco" in x["concepto"])
    assert deb["origen"] == "banco"
    assert [(li["cuenta"], li["debe"], li["haber"]) for li in deb["lineas"]] == [
        ("PRUEBA-5.1.1 Gastos bancarios", "15.50", "0.00"),
        ("PRUEBA-1.1.1.02 Banco A", "0.00", "15.50"),
    ]

    # Mayor del Banco A: saldo acumulado.
    m = c.get(f"{CON}/mayor", params={"cuenta": ids["ba"], **periodo}, headers=_de("conta")).json()
    assert m["saldo_anterior"] == "0.00"
    assert [r["saldo"] for r in m["renglones"]] == ["200.00", "184.50", "84.50"]
    assert m["saldo_final"] == "84.50"

    # Anular el débito: contraasiento con las líneas invertidas; el movimiento vuelve a pendiente.
    url = f"{CON}/asientos/{deb['id']}/anular"
    assert c.post(url, json={"motivo": "PRUEBA-Error"}, headers=_de("auditor")).status_code == 403
    assert c.post(url, json={"motivo": "x"}, headers=_de("conta")).status_code == 422
    r = c.post(url, json={"motivo": "PRUEBA-Era otra cuenta"}, headers=_de("conta"))
    assert r.status_code == 200, r.text
    contra = r.json()
    r = c.post(url, json={"motivo": "PRUEBA-Otra vez"}, headers=_de("conta"))
    assert r.status_code == 422 and "ya está anulado" in r.json()["mensaje"]
    r = c.post(
        f"{CON}/asientos/{contra['id']}/anular",
        json={"motivo": "PRUEBA-Anular el contraasiento"},
        headers=_de("conta"),
    )
    assert r.status_code == 422 and "contraasiento no se anula" in r.json()["mensaje"]
    v = c.get(f"{CON}/asientos/{deb['id']}", headers=_de("conta")).json()
    assert v["anulado"] and v["anulado_por_numero"] == f"{contra['numero']}/{contra['ejercicio']}"
    vc = c.get(f"{CON}/asientos/{contra['id']}", headers=_de("conta")).json()
    assert vc["origen"] == "contraasiento"
    assert [(li["debe"], li["haber"]) for li in vc["lineas"]] == [
        ("0.00", "15.50"),
        ("15.50", "0.00"),
    ]
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    assert sum(1 for x in p["propuestos"] if x["en_diario"] is None) == 1
    # Con el asiento anulado, el movimiento vuelve a mostrar el propuesto.
    v = asiento_mov(deb_mov["movimiento_id"]).json()
    assert (v["estado"], v["completo"]) == ("propuesto", True), v
    m = c.get(f"{CON}/mayor", params={"cuenta": ids["ba"], **periodo}, headers=_de("conta")).json()
    assert m["saldo_final"] == "100.00"

    # Balance de sumas y saldos: cuadra.
    bal = c.get(f"{CON}/balance", params=periodo, headers=_de("auditor")).json()
    assert bal["debe"] == bal["haber"] and bal["saldo_deudor"] == bal["saldo_acreedor"]
    assert bal["cuadra"]
    fila = {x["codigo"]: x for x in bal["renglones"]}
    assert fila["PRUEBA-5.1.1"]["saldo_deudor"] == "0.00"
    assert fila["PRUEBA-1.1.1.01"]["saldo_deudor"] == "500.00"
    al_reves = {"desde": hasta, "hasta": desde}
    assert c.get(f"{CON}/balance", params=al_reves, headers=_de("conta")).status_code == 422

    # Movimiento anulado en Tesorería después de pasar: se avisa para anular el asiento.
    rec = next(x for x in p["propuestos"] if x["tipo"] == "Transferencia recibida")
    r = c.post(
        f"{BAN}/movimientos/{rec['movimiento_id']}/anular",
        json={"motivo": "PRUEBA-Cargado dos veces"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    assert [x["numero"] for x in p["movimiento_anulado"]] == [rec["en_diario"]["numero"]]
    v = asiento_mov(rec["movimiento_id"]).json()
    assert v["estado"] == "diario" and "anulado" in v["motivo"], v

    # Eventos de auditoría.
    eventos = _sql(
        [
            (
                "SELECT accion, count(*) FROM auditoria.evento WHERE entidad = 'asiento' "
                "AND entidad_id IN (SELECT id::text FROM contabilidad.asiento "
                "WHERE creado_por LIKE 'PRUEBA%') GROUP BY accion",
                {},
            )
        ]
    )
    por_accion = dict(eventos[0])
    assert por_accion["contabilidad.asiento_registrado"] == 5
    assert por_accion["contabilidad.asiento_anulado"] == 1

    # La base no deja a la aplicación modificar ni borrar lo registrado.
    for sentencia in (
        f"UPDATE contabilidad.asiento_linea SET debe = 1 WHERE asiento_id = '{deb['id']}'",
        f"UPDATE contabilidad.asiento SET concepto = 'x' WHERE id = '{deb['id']}'",
        f"DELETE FROM contabilidad.asiento_linea WHERE asiento_id = '{deb['id']}'",
    ):
        with pytest.raises(ProgrammingError):
            _app_sql(sentencia)
