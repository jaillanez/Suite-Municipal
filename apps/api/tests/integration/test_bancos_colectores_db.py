"""Colectores contra PostgreSQL real: alta de colectores, rendiciones en efectivo, depositadas
o con tarjeta, asiento por lo cobrado, comisión del período y pase al libro diario.

Datos de prueba identificables: colectores «PRUEBA-…», cuenta «PRUEBA-…», cuentas
patrimoniales «PRUEBA-…», integrantes `@prueba.test`. Importes ficticios.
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


def _patrimoniales() -> dict[str, str]:
    ahora = datetime.now(UTC)
    ids = {k: str(uuid.uuid4()) for k in ("banco", "efectivo", "credito", "recurso")}
    _sql(
        [
            (
                "INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, "
                "actualizado_en, actualizado_por) VALUES (:id, :cod, :n, NULL, true, true, :t, "
                "'PRUEBA')",
                {"id": ids[k], "cod": f"PRUEBA-C{i}", "n": f"PRUEBA {k}", "t": ahora},
            )
            for i, k in enumerate(ids)
        ]
    )
    return {k: f"cuenta:{v}" for k, v in ids.items()}


def test_colectores(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    cuentas = _patrimoniales()
    cta = _cuenta(c, "PRUEBA-Banco Colectores", "999-8")
    libro = {"fecha_inicio": (HOY - timedelta(days=10)).isoformat(), "saldo_inicial": "0"}
    r = c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria"))
    assert r.status_code == 204, r.text
    url = f"{BAN}/colectores"
    numero = 90000 + uuid.uuid4().int % 9999

    # Alta: solo Tesorería o admin; número único; porcentaje de 0 a 100.
    alta = {"numero": numero, "nombre": "PRUEBA-Colector Uno", "porcentaje": "10"}
    assert c.post(url, json=alta, headers=_de("conta")).status_code == 403
    r = c.post(url, json={**alta, "porcentaje": "120"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "de 0 a 100" in r.json()["mensaje"]
    r = c.post(url, json=alta, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    uno = r.json()["id"]
    r = c.post(url, json={**alta, "nombre": "PRUEBA-Otro"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and str(numero) in r.json()["mensaje"]
    dos_alta = {"numero": numero + 1, "nombre": "PRUEBA-Colector Dos", "porcentaje": "7,5"}
    r = c.post(url, json=dos_alta, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    dos = r.json()["id"]

    # Rendiciones: solo Tesorería opera; el depósito exige cuenta.
    rend = f"{url}/rendiciones"
    base = {"colector_id": uno, "fecha": AYER.isoformat(), "ramo": "inmuebles", "importe": "1000"}
    efectivo = {**base, "destino": "efectivo"}
    assert c.post(rend, json=efectivo, headers=_de("conta")).status_code == 403
    r = c.post(rend, json={**base, "destino": "banco"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "cuenta" in r.json()["mensaje"]
    futuro = {**efectivo, "fecha": (HOY + timedelta(days=1)).isoformat()}
    assert c.post(rend, json=futuro, headers=_de("tesoreria")).status_code == 422
    ids = {}
    for clave, cuerpo in (
        ("efectivo", efectivo),
        ("banco", {**base, "destino": "banco", "cuenta_id": cta, "importe": "500,50"}),
        ("tarjeta", {**base, "destino": "tarjeta_credito", "ramo": "comercio", "importe": "200"}),
        ("dos", {**efectivo, "colector_id": dos, "ramo": "varios", "importe": "300"}),
    ):
        r = c.post(rend, json=cuerpo, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
        ids[clave] = r.json()["id"]

    # Período: comisión por colector sobre lo cobrado (para el expediente de pago).
    q = {"desde": (HOY - timedelta(days=5)).isoformat(), "hasta": HOY.isoformat()}
    v = c.get(url, params=q, headers=_de("conta")).json()
    assert not v["puede_operar"] and not v["puede_editar"]
    com = {x["numero"]: (x["recaudado"], x["comision"], x["rendiciones"]) for x in v["comisiones"]}
    assert com[numero] == ("1700.50", "170.05", 3)
    assert com[numero + 1] == ("300.00", "22.50", 1)
    por_id = {x["id"]: x for x in v["rendiciones"]}
    assert por_id[ids["banco"]]["banco"].startswith("PRUEBA-Banco Colectores")
    assert "Efectivo recaudado por colectores" in v["faltan"]
    assert c.get(url, params=q, headers=_de("pide")).status_code == 403

    # La depositada crea el movimiento en el libro banco: su asiento sale con el libro.
    lib_url = f"{BAN}/cuentas/{cta}/libro"
    lq = {"desde": (HOY - timedelta(days=5)).isoformat()}
    lista = c.get(lib_url, params=lq, headers=_de("tesoreria")).json()["movimientos"]
    mov = next(m for m in lista if m["tipo"] == "colector")
    assert mov["importe"] == "500.50" and "PRUEBA-Colector Uno" in mov["concepto"]
    assert not mov["anulable"]  # se anula desde Colectores
    r = c.post(
        f"{BAN}/movimientos/{mov['id']}/anular",
        json={"motivo": "PRUEBA"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422 and "Colectores" in r.json()["mensaje"]

    # La de tarjeta suma a lo cobrado en la cuenta puente de crédito.
    t = c.get(f"{BAN}/tarjetas", params=q, headers=_de("tesoreria")).json()
    credito = next(x for x in t["puente"] if x["clase"] == "credito")
    assert credito["cobrado"] == "200.00"

    # Asientos al diario: Debe efectivo (o puente), Haber el recurso del ramo.
    vinculos = {
        "vinculos": [
            {"clave": f"banco:{cta}", "cuenta_id": cuentas["banco"]},
            {"clave": "colector:efectivo", "cuenta_id": cuentas["efectivo"]},
            {"clave": "puente:credito", "cuenta_id": cuentas["credito"]},
            {"clave": "ramo:inmuebles", "cuenta_id": cuentas["recurso"]},
            {"clave": "ramo:comercio", "cuenta_id": cuentas["recurso"]},
            {"clave": "ramo:varios", "cuenta_id": cuentas["recurso"]},
        ]
    }
    r = c.put(f"{BAN}/vinculos-contables", json=vinculos, headers=_de("conta"))
    assert r.is_success, r.text
    pend_url = f"{CON}/tesoreria/colectores"
    p = c.get(pend_url, params=q, headers=_de("conta")).json()
    mios = {x["rendicion_id"]: x for x in p["propuestos"] if x["rendicion_id"] in ids.values()}
    assert set(mios) == {ids["efectivo"], ids["tarjeta"], ids["dos"]}  # la depositada no
    assert [(x["que"], x["debe"], x["haber"]) for x in mios[ids["efectivo"]]["lineas"]] == [
        ("Efectivo recaudado por colectores", "1000.00", "0.00"),
        ("Recaudación de Inmuebles (recurso)", "0.00", "1000.00"),
    ]
    assert mios[ids["tarjeta"]]["lineas"][0]["que"] == (
        "Tarjetas de crédito a cobrar (cuenta puente)"
    )
    pasar = {**q, "rendiciones": [ids["efectivo"], ids["tarjeta"]]}
    assert c.post(f"{pend_url}/pasar", json=pasar, headers=_de("auditor")).status_code == 403
    r = c.post(f"{pend_url}/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["pasados"] == 2, r.text
    r = c.post(f"{pend_url}/pasar", json=pasar, headers=_de("conta"))
    assert r.status_code == 422 and "ya está en el diario" in r.json()["mensaje"]
    v = c.get(url, params=q, headers=_de("tesoreria")).json()
    por_id = {x["id"]: x for x in v["rendiciones"]}
    assert por_id[ids["efectivo"]]["en_diario"] and not por_id[ids["dos"]]["en_diario"]
    assert por_id[ids["banco"]]["lineas"][0]["que"].startswith("PRUEBA-Banco Colectores")

    # Anular: la que está en el diario no; la otra sí, y deja de sumar comisión.
    motivo = {"motivo": "PRUEBA error de carga"}
    r = c.post(f"{rend}/{ids['efectivo']}/anular", json=motivo, headers=_de("tesoreria"))
    assert r.status_code == 422 and "libro diario" in r.json()["mensaje"]
    assert (
        c.post(f"{rend}/{ids['dos']}/anular", json=motivo, headers=_de("conta")).status_code == 403
    )
    r = c.post(f"{rend}/{ids['banco']}/anular", json=motivo, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    v = c.get(url, params=q, headers=_de("tesoreria")).json()
    com = {x["numero"]: (x["recaudado"], x["comision"]) for x in v["comisiones"]}
    assert com[numero] == ("1200.00", "120.00")
    lista = c.get(lib_url, params=lq, headers=_de("tesoreria")).json()["movimientos"]
    assert next(m for m in lista if m["id"] == mov["id"])["anulado"]

    # Baja del colector: ya no rinde; el porcentaje nuevo no cambia lo cargado.
    cambio = {**alta, "porcentaje": "12", "activo": False}
    r = c.put(f"{url}/{uno}", json=cambio, headers=_de("tesoreria"))
    assert r.status_code == 200 and not r.json()["activo"], r.text
    r = c.post(rend, json=efectivo, headers=_de("tesoreria"))
    assert r.status_code == 422 and "dado de baja" in r.json()["mensaje"]
    v = c.get(url, params=q, headers=_de("tesoreria")).json()
    assert {x["numero"]: x["comision"] for x in v["comisiones"]}[numero] == "120.00"
