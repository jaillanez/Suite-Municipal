"""Parte de Tesorería contra PostgreSQL real: transferencias y QR del día por ramo, confirmación
de los créditos del libro banco (también de otro día), asiento por el bruto y pase al diario.

Datos de prueba identificables: cuentas «PRUEBA-…», canal «PRUEBA-…», cuentas patrimoniales
«PRUEBA-…», integrantes `@prueba.test`. Importes ficticios. Todo se borra al terminar (la
limpieza es la de `test_gasto_db`).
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
ANTES = HOY - timedelta(days=3)


def _patrimoniales() -> dict[str, str]:
    ahora = datetime.now(UTC)
    ids = {k: str(uuid.uuid4()) for k in ("banco", "santander", "comision", "recurso")}
    _sql(
        [
            (
                "INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, "
                "actualizado_en, actualizado_por) VALUES (:id, :cod, :n, NULL, true, true, :t, "
                "'PRUEBA')",
                {"id": ids[k], "cod": f"PRUEBA-P{i}", "n": f"PRUEBA {k}", "t": ahora},
            )
            for i, k in enumerate(ids)
        ]
    )
    return {k: f"cuenta:{v}" for k, v in ids.items()}


def _credito(c: TestClient, cta: str, fecha: object, importe: str, concepto: str) -> str:
    mov = {
        "tipo": "transferencia_recibida",
        "fecha": str(fecha),
        "importe": importe,
        "concepto": concepto,
        "comprobante": "",
    }
    r = c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_parte_de_transferencias_y_qr(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    cuentas = _patrimoniales()
    bsj = _cuenta(c, "PRUEBA-Banco San Juan Parte", "999-640")
    stdr = _cuenta(c, "PRUEBA-Santander Parte", "999-235")
    for cta in (bsj, stdr):
        libro = {"fecha_inicio": (HOY - timedelta(days=10)).isoformat(), "saldo_inicial": "0"}
        r = c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria"))
        assert r.status_code == 204, r.text

    # Créditos del libro banco: dos transferencias del día y una que llegó después.
    t1 = _credito(c, bsj, AYER, "600", "CR TRANS INM HOME BANKING")
    t2 = _credito(c, bsj, AYER, "300", "CR TRANS INM HOME BANKING")
    tarde = _credito(c, bsj, HOY, "250", "CR POR DEBIN")
    otra = _credito(c, stdr, AYER, "50", "PRUEBA otra cuenta")

    # Parte del día: solo Tesorería; al menos un ramo; uno por día, cuenta y medio.
    url = f"{BAN}/partes"
    parte = {
        "fecha": AYER.isoformat(),
        "cuenta_id": bsj,
        "medio": "transferencia",
        "inmuebles": "800",
        "comercio": "",
        "varios": "350",
    }
    assert c.post(url, json=parte, headers=_de("conta")).status_code == 403
    vacio = {**parte, "inmuebles": "", "varios": "0"}
    r = c.post(url, json=vacio, headers=_de("tesoreria"))
    assert r.status_code == 422 and "al menos un ramo" in r.json()["mensaje"]
    r = c.post(url, json=parte, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    p_tr = r.json()["id"]
    r = c.post(url, json=parte, headers=_de("tesoreria"))
    assert r.status_code == 422 and "corregilo" in r.json()["mensaje"]

    # Confirmar: no se aceptan créditos de otra cuenta.
    conf = f"{url}/{p_tr}/confirmados"
    r = c.put(conf, json={"movimientos": [otra]}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "otra cuenta" in r.json()["mensaje"]
    assert c.put(conf, json={"movimientos": [t1]}, headers=_de("conta")).status_code == 403
    r = c.put(conf, json={"movimientos": [t1, t2]}, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    q = {"desde": AYER.isoformat(), "hasta": HOY.isoformat()}
    v = c.get(url, params=q, headers=_de("conta")).json()
    assert not v["puede_operar"]
    x = next(p for p in v["partes"] if p["id"] == p_tr)
    assert (x["total"], x["confirmado"], x["diferencia"]) == ("1150.00", "900.00", "250.00")
    assert "Falta confirmar $ 250,00" in x["aviso"]
    candidatos = {m["id"] for m in v["candidatos"]}
    assert tarde in candidatos and t1 not in candidatos
    assert c.get(url, params=q, headers=_de("pide")).status_code == 403

    # La boleta que llegó al día siguiente se confirma en el parte al que pertenece.
    r = c.put(conf, json={"movimientos": [t1, t2, tarde]}, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    # Mañana, el parte de ayer ya no aparece como pendiente (cierra).
    q2 = {"desde": HOY.isoformat(), "hasta": HOY.isoformat()}
    assert p_tr not in {
        p["id"] for p in c.get(url, params=q2, headers=_de("conta")).json()["pendientes"]
    }

    # Un crédito confirmado no lleva asiento propio ni se anula desde Bancos.
    r = c.post(
        f"{BAN}/movimientos/{t1}/anular", json={"motivo": "PRUEBA error"}, headers=_de("tesoreria")
    )
    assert r.status_code == 422 and "parte de Tesorería" in r.json()["mensaje"]
    p_banco = c.get(
        f"{CON}/tesoreria/pendientes", params={"cuenta_id": bsj, **q}, headers=_de("conta")
    ).json()
    assert p_banco["propuestos"] == [] and len(p_banco["sin_asiento"]) == 3

    # QR por Santander: el banco acredita el neto (canal), el parte dice el bruto.
    r = c.post(
        f"{BAN}/canales",
        json={
            "nombre": "PRUEBA-QR Santander",
            "frases_credito": "PRUEBA QR",
            "frases_comision": "",
            "acredita": "neto",
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text
    canal = r.json()["id"]
    qr_mov = str(uuid.uuid4())
    _sql(
        [
            (
                "INSERT INTO bancos.movimiento (id, cuenta_id, fecha, tipo, sentido, importe, "
                "concepto, comprobante, origen, canal_id, bruto, anulado, motivo_anulacion, "
                "creado_por, creado_en) VALUES (:id, :cta, :f, 'recaudacion', 'ingreso', 1478.40, "
                "'PRUEBA QR', '', 'manual', :canal, 1500, false, '', 'PRUEBA', now())",
                {"id": qr_mov, "cta": stdr, "f": AYER, "canal": canal},
            )
        ]
    )
    qr = {
        **parte,
        "cuenta_id": stdr,
        "medio": "qr",
        "inmuebles": "1.000",
        "varios": "",
        "comercio": "500",
    }
    r = c.post(url, json=qr, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    p_qr = r.json()["id"]
    r = c.put(f"{url}/{p_qr}/confirmados", json={"movimientos": [qr_mov]}, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text

    # Corregir el parte (cambia un ramo) antes de pasarlo al diario.
    r = c.put(f"{url}/{p_tr}", json={"inmuebles": "900", "varios": "250"}, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text

    # Asientos: Debe banco (lo que entró) + comisión del canal; Haber cada ramo por el bruto.
    vinculos = {
        "vinculos": [
            {"clave": f"banco:{bsj}", "cuenta_id": cuentas["banco"]},
            {"clave": f"banco:{stdr}", "cuenta_id": cuentas["santander"]},
            {"clave": f"comision:{canal}", "cuenta_id": cuentas["comision"]},
            {"clave": "ramo:inmuebles", "cuenta_id": cuentas["recurso"]},
            {"clave": "ramo:comercio", "cuenta_id": cuentas["recurso"]},
            {"clave": "ramo:varios", "cuenta_id": cuentas["recurso"]},
        ]
    }
    r = c.put(f"{BAN}/vinculos-contables", json=vinculos, headers=_de("conta"))
    assert r.is_success, r.text
    pend_url = f"{CON}/tesoreria/partes"
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    mios = {x["parte_id"]: x for x in p["propuestos"] if x["parte_id"] in (p_tr, p_qr)}
    assert all(x["completo"] for x in mios.values()), mios
    assert [(x["que"], x["debe"], x["haber"]) for x in mios[p_qr]["lineas"]] == [
        ("PRUEBA-Santander Parte n.º 999-235", "1478.40", "0.00"),
        ("Comisión PRUEBA-QR Santander", "21.60", "0.00"),
        ("Recaudación de Inmuebles (recurso)", "0.00", "1000.00"),
        ("Recaudación de Comercio (recurso)", "0.00", "500.00"),
    ]
    assert mios[p_tr]["lineas"][0]["debe"] == "1150.00"
    pasar = {**q, "partes": [p_tr, p_qr]}
    assert c.post(f"{pend_url}/pasar", json=pasar, headers=_de("auditor")).status_code == 403
    r = c.post(f"{pend_url}/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["pasados"] == 2, r.text

    # En el diario: ya no se corrige, confirma ni anula desde Tesorería.
    r = c.put(f"{url}/{p_tr}", json={"inmuebles": "1"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "libro diario" in r.json()["mensaje"]
    r = c.put(conf, json={"movimientos": [t1]}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "libro diario" in r.json()["mensaje"]
    v = c.get(url, params=q, headers=_de("tesoreria")).json()
    assert next(p for p in v["partes"] if p["id"] == p_tr)["en_diario"]

    # Un parte sin pasar se anula y libera sus créditos.
    otro = {**parte, "fecha": ANTES.isoformat(), "inmuebles": "50", "varios": ""}
    r = c.post(url, json=otro, headers=_de("tesoreria"))
    p_otro = r.json()["id"]
    libre = _credito(c, bsj, ANTES, "50", "CR TRANS INM HOME BANKING")
    assert c.put(
        f"{url}/{p_otro}/confirmados", json={"movimientos": [libre]}, headers=_de("tesoreria")
    ).is_success
    r = c.post(
        f"{url}/{p_otro}/anular",
        json={"motivo": "PRUEBA cargado dos veces"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    v = c.get(
        url, params={"desde": ANTES.isoformat(), "hasta": HOY.isoformat()}, headers=_de("tesoreria")
    ).json()
    assert libre in {m["id"] for m in v["candidatos"]}
