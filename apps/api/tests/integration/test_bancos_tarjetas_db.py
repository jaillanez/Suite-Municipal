"""Tarjetas con cuenta puente contra PostgreSQL real: cobros del día, liquidaciones de la
procesadora, vínculo con la acreditación del extracto, asiento por el bruto contra la cuenta
puente, saldo del puente y pase de los cobros al libro diario.

Datos de prueba identificables: cuenta «PRUEBA-…», cuentas patrimoniales «PRUEBA-…»,
integrantes `@prueba.test`. Los conceptos imitan al Banco San Juan; los importes son ficticios.
Todo se borra al terminar (la limpieza es la de `test_gasto_db`).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import BAN, _cuenta
from tests.integration.test_diario_db import CON, _integrantes
from tests.integration.test_gasto_db import (
    HOY,
    _de,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

AYER = HOY - timedelta(days=1)
OPERACION = HOY - timedelta(days=3)


def _patrimoniales() -> dict[str, str]:
    ahora = datetime.now(UTC)
    ids = {k: str(uuid.uuid4()) for k in ("banco", "credito", "debito", "comision", "recurso")}
    _sql(
        [
            (
                "INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, "
                "actualizado_en, actualizado_por) VALUES (:id, :cod, :n, NULL, true, true, :t, "
                "'PRUEBA')",
                {"id": ids[k], "cod": f"PRUEBA-T{i}", "n": f"PRUEBA {k}", "t": ahora},
            )
            for i, k in enumerate(ids)
        ]
    )
    return {k: f"cuenta:{v}" for k, v in ids.items()}


def test_tarjetas_con_cuenta_puente(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    cuentas = _patrimoniales()
    cta = _cuenta(c, "PRUEBA-Banco Tarjetas", "999-7")
    libro = {"fecha_inicio": (HOY - timedelta(days=10)).isoformat(), "saldo_inicial": "0"}
    r = c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria"))
    assert r.status_code == 204, r.text

    # Cobros del día (del parte): solo Tesorería; clase y ramo obligatorios.
    url = f"{BAN}/tarjetas"
    cobro = {
        "fecha": OPERACION.isoformat(),
        "clase": "credito",
        "ramo": "inmuebles",
        "tarjeta": "Visa",
        "importe": "600",
    }
    assert c.post(f"{url}/cobros", json=cobro, headers=_de("conta")).status_code == 403
    r = c.post(f"{url}/cobros", json={**cobro, "ramo": "otro"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "ramo" in r.json()["mensaje"]
    futuro = {**cobro, "fecha": (HOY + timedelta(days=1)).isoformat()}
    assert c.post(f"{url}/cobros", json=futuro, headers=_de("tesoreria")).status_code == 422
    ids_cobro = []
    for extra in (
        {},
        {"ramo": "comercio", "importe": "400"},
        {"clase": "debito", "ramo": "varios", "importe": "250", "tarjeta": "Mastercard"},
    ):
        r = c.post(f"{url}/cobros", json={**cobro, **extra}, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
        ids_cobro.append(r.json()["id"])

    # Liquidaciones: bruto − descuentos tiene que dar el neto; no se repiten.
    liq = {
        "numero": "PRUEBA-8755",
        "tarjeta": "Visa",
        "clase": "credito",
        "fecha_operacion": OPERACION.isoformat(),
        "fecha_pago": AYER.isoformat(),
        "cuenta_id": cta,
        "bruto": "1.000,00",
        "arancel": "40",
        "iva": "8,40",
        "otros": "",
        "neto": "951,60",
    }
    assert c.post(f"{url}/liquidaciones", json=liq, headers=_de("conta")).status_code == 403
    r = c.post(f"{url}/liquidaciones", json={**liq, "neto": "950"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "No cierra" in r.json()["mensaje"]
    malas = {**liq, "fecha_operacion": HOY.isoformat()}
    r = c.post(f"{url}/liquidaciones", json=malas, headers=_de("tesoreria"))
    assert r.status_code == 422 and "posterior a la de pago" in r.json()["mensaje"]
    r = c.post(f"{url}/liquidaciones", json=liq, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    liq_credito = r.json()["id"]
    r = c.post(f"{url}/liquidaciones", json=liq, headers=_de("tesoreria"))
    assert r.status_code == 422 and "Ya está cargada" in r.json()["mensaje"]
    debito = {
        **liq,
        "numero": "PRUEBA-144711",
        "tarjeta": "Mastercard",
        "clase": "debito",
        "bruto": "200",
        "arancel": "2",
        "iva": "0,42",
        "neto": "197,58",
    }
    r = c.post(f"{url}/liquidaciones", json=debito, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    liq_debito = r.json()["id"]

    # Saldo de la cuenta puente por fecha de operación: débito tiene 50 sin liquidar.
    q = {"desde": (HOY - timedelta(days=5)).isoformat(), "hasta": HOY.isoformat()}
    t = c.get(url, params=q, headers=_de("conta")).json()
    assert not t["puede_operar"]
    assert [(x["clase"], x["cobrado"], x["liquidado"], x["diferencia"]) for x in t["puente"]] == [
        ("credito", "1000.00", "1000.00", "0.00"),
        ("debito", "250.00", "200.00", "50.00"),
    ]
    pend = {x["clase"]: x["al_cierre"] for x in t["pendiente"]}
    assert pend == {"credito": "0.00", "debito": "50.00"}
    assert {x["id"] for x in t["sin_acreditar"]} >= {liq_credito, liq_debito}
    assert "Tarjetas de crédito a cobrar (cuenta puente)" in t["faltan"]
    assert c.get(url, params=q, headers=_de("pide")).status_code == 403

    # La procesadora acredita el neto de las dos liquidaciones juntas.
    ext = {
        "cuenta_id": cta,
        "desde": (HOY - timedelta(days=10)).isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "1.149,18",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    conc = f"{BAN}/conciliaciones/{r.json()['id']}"
    texto = f"Fecha;Concepto;Importe;Saldo\n{AYER:%d/%m/%Y};CR TC MASTER-ARGENCARD;1149,18;1149,18"
    r = c.post(f"{conc}/importar", json={"texto": texto}, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    r = c.post(f"{conc}/recaudacion", headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["recaudaciones"] == 1, r.text
    t = c.get(url, params=q, headers=_de("tesoreria")).json()
    acred = next(x for x in t["acreditables"] if x["cuenta_id"] == cta)
    assert acred["importe"] == "1149.18" and acred["vinculado"] == "0.00"

    # Vincular: con una sola liquidación el neto no cierra y el asiento lo avisa.
    vinc = f"{url}/liquidaciones/{liq_credito}/acreditacion"
    body = {"movimiento_id": acred["id"]}
    assert c.put(vinc, json=body, headers=_de("conta")).status_code == 403
    assert c.put(vinc, json=body, headers=_de("tesoreria")).status_code == 200
    asientos = c.get(f"{conc}/asientos", headers=_de("conta")).json()["asientos"]
    a = next(x for x in asientos if x["movimiento_id"] == acred["id"])
    assert not a["completo"] and "falta vincular alguna" in a["aviso"]

    # Con las dos: Debe banco (neto) y comisión; Haber cada cuenta puente por su bruto.
    vinc2 = f"{url}/liquidaciones/{liq_debito}/acreditacion"
    assert c.put(vinc2, json=body, headers=_de("tesoreria")).status_code == 200
    asientos = c.get(f"{conc}/asientos", headers=_de("conta")).json()["asientos"]
    a = next(x for x in asientos if x["movimiento_id"] == acred["id"])
    assert a["aviso"] == ""
    assert [(x["que"], x["debe"], x["haber"]) for x in a["lineas"]] == [
        ("PRUEBA-Banco Tarjetas n.º 999-7", "1149.18", "0.00"),
        ("Comisión Tarjeta Mastercard", "50.82", "0.00"),
        ("Tarjetas de crédito a cobrar (cuenta puente)", "0.00", "1000.00"),
        ("Tarjetas de débito a cobrar (cuenta puente)", "0.00", "200.00"),
    ]
    # El bruto lo dan las liquidaciones: no se carga a mano.
    r = c.put(
        f"{BAN}/movimientos/{acred['id']}/bruto", json={"bruto": "1300"}, headers=_de("tesoreria")
    )
    assert r.status_code == 422 and "liquidaciones" in r.json()["mensaje"]
    # Y entra en el listado de comisiones del mes.
    com = c.get(
        f"{BAN}/comisiones", params={"anio": AYER.year, "mes": AYER.month}, headers=_de("conta")
    ).json()
    filas = [f for x in com["canales"] for f in x["filas"] if f["movimiento_id"] == acred["id"]]
    assert [f["importe"] for f in filas] == ["50.82"]
    t = c.get(url, params=q, headers=_de("tesoreria")).json()
    por_id = {x["id"]: x for x in t["liquidaciones"]}
    assert por_id[liq_credito]["acreditacion_id"] == acred["id"]
    assert por_id[liq_credito]["aviso"] == ""
    assert liq_credito not in {x["id"] for x in t["sin_acreditar"]}

    # Una liquidación vinculada no se anula; se desvincula primero.
    anular = f"{url}/liquidaciones/{liq_debito}/anular"
    r = c.post(anular, json={"motivo": "PRUEBA cargada dos veces"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "desvinculá" in r.json()["mensaje"]
    assert c.put(vinc2, json={"movimiento_id": None}, headers=_de("tesoreria")).status_code == 200
    asientos = c.get(f"{conc}/asientos", headers=_de("conta")).json()["asientos"]
    a = next(x for x in asientos if x["movimiento_id"] == acred["id"])
    assert "falta vincular alguna" in a["aviso"]
    assert c.put(vinc2, json=body, headers=_de("tesoreria")).status_code == 200

    # Asiento del cobro: Debe la cuenta puente de la clase, Haber el recurso del ramo.
    vinculos = {
        "vinculos": [
            {"clave": f"banco:{cta}", "cuenta_id": cuentas["banco"]},
            {"clave": "puente:credito", "cuenta_id": cuentas["credito"]},
            {"clave": "puente:debito", "cuenta_id": cuentas["debito"]},
            {"clave": "ramo:inmuebles", "cuenta_id": cuentas["recurso"]},
            {"clave": "ramo:comercio", "cuenta_id": cuentas["recurso"]},
            {"clave": "ramo:varios", "cuenta_id": cuentas["recurso"]},
        ]
    }
    r = c.put(f"{BAN}/vinculos-contables", json=vinculos, headers=_de("conta"))
    assert r.is_success, r.text
    pend_url = f"{CON}/tesoreria/tarjetas"
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    mios = [x for x in p["propuestos"] if x["cobro_id"] in ids_cobro]
    assert len(mios) == 3 and all(x["completo"] for x in mios), p
    primero = next(x for x in mios if x["cobro_id"] == ids_cobro[0])
    assert [(x["que"], x["debe"], x["haber"]) for x in primero["lineas"]] == [
        ("Tarjetas de crédito a cobrar (cuenta puente)", "600.00", "0.00"),
        ("Recaudación de Inmuebles (recurso)", "0.00", "600.00"),
    ]
    pasar = {**q, "cobros": ids_cobro}
    assert c.post(f"{pend_url}/pasar", json=pasar, headers=_de("auditor")).status_code == 403
    r = c.post(f"{pend_url}/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["pasados"] == 3, r.text
    r = c.post(f"{pend_url}/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 422 and "ya está en el diario" in r.json()["mensaje"]
    t = c.get(url, params=q, headers=_de("tesoreria")).json()
    assert all(x["en_diario"] for x in t["cobros"] if x["id"] in ids_cobro)

    # Un cobro que ya está en el diario no se anula desde Tesorería.
    r = c.post(
        f"{url}/cobros/{ids_cobro[0]}/anular",
        json={"motivo": "PRUEBA error de carga"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422 and "libro diario" in r.json()["mensaje"]
