"""Recaudación por canal contra PostgreSQL real: canales configurables, registrar del extracto
la recaudación y sus comisiones, bruto de la liquidación, asientos por el bruto y listado mensual
de comisiones.

Datos de prueba identificables: cuenta «PRUEBA-…», canal «PRUEBA-…», integrantes `@prueba.test`.
Los conceptos imitan al Banco San Juan; los importes son ficticios. Todo se borra al terminar
(la limpieza es la de `test_gasto_db`).
"""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import BAN, _cuenta, _integrantes
from tests.integration.test_gasto_db import (
    HOY,
    _de,
    cliente,  # noqa: F401 (fixture)
)

AYER = HOY - timedelta(days=1)


def test_recaudacion_por_canal(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()

    # Los canales de fábrica se ven; los configura Tesorería (no Contaduría).
    r = c.get(f"{BAN}/canales", headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    nombres = [x["nombre"] for x in r.json()["canales"]]
    assert "Plus Pago (botón de pago)" in nombres and "Red Link" in nombres
    assert r.json()["puede_editar"]
    assert not c.get(f"{BAN}/canales", headers=_de("conta")).json()["puede_editar"]
    assert c.get(f"{BAN}/canales", headers=_de("pide")).status_code == 403
    nuevo = {
        "nombre": "PRUEBA-Canal neto",
        "frases_credito": "PRUEBA LIQ NETO",
        "frases_comision": "",
        "acredita": "neto",
    }
    assert c.post(f"{BAN}/canales", json=nuevo, headers=_de("conta")).status_code == 403
    r = c.post(f"{BAN}/canales", json=nuevo, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    canal_neto = r.json()["id"]
    assert c.post(f"{BAN}/canales", json=nuevo, headers=_de("tesoreria")).status_code == 422
    sin_frase = {**nuevo, "nombre": "PRUEBA-Otro", "frases_credito": " "}
    r = c.post(f"{BAN}/canales", json=sin_frase, headers=_de("tesoreria"))
    assert r.status_code == 422 and "al menos una frase" in r.json()["mensaje"]
    baja = {**nuevo, "nombre": "PRUEBA-Dado de baja", "frases_credito": "PRUEBA BAJA"}
    r = c.post(f"{BAN}/canales", json={**baja, "activo": False}, headers=_de("tesoreria"))
    assert r.status_code == 201
    canal_baja = r.json()["id"]

    # Cuenta, libro y extracto con renglones como los escribe el banco.
    cta = _cuenta(c, "PRUEBA-Banco Recaudacion", "999-9")
    libro = {"fecha_inicio": (HOY - timedelta(days=10)).isoformat(), "saldo_inicial": "0"}
    assert (
        c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria")).status_code == 204
    )
    ext = {
        "cuenta_id": cta,
        "desde": (HOY - timedelta(days=10)).isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "1.587,90",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    f = AYER.strftime("%d/%m/%Y")
    texto = "\n".join(
        [
            "Fecha;Concepto;Importe;Saldo",
            f"{f};CR BOTON PAGO DE ASJ A EN;1000,00;1000,00",
            f"{f};DB COMICION BOTON DE PAGO;-10,00;990,00",
            f"{f};I.V.A.;-2,10;987,90",
            f"{f};CR PRUEBA LIQ NETO;500,00;1487,90",
            f"{f};CR PRUEBA BAJA;50,00;1537,90",
            f"{f};DEPOSITO PRUEBA SIN CANAL;50,00;1587,90",
        ]
    )
    r = c.post(f"{url}/importar", json={"texto": texto}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cantidad"] == 6, r.text
    d = c.get(url, headers=_de("tesoreria")).json()
    por = {x["concepto"]: x for x in d["renglones"]}
    assert por["CR BOTON PAGO DE ASJ A EN"]["canal"] == "Plus Pago (botón de pago)"
    assert por["CR BOTON PAGO DE ASJ A EN"]["tipo_sugerido"] == "recaudacion"
    assert por["I.V.A."]["canal"] == "Plus Pago (botón de pago)"
    assert por["I.V.A."]["tipo_sugerido"] == "comision_recaudacion"
    assert por["CR PRUEBA LIQ NETO"]["canal_id"] == canal_neto
    assert por["CR PRUEBA BAJA"]["canal"] is None  # dado de baja: no se reconoce
    assert por["DEPOSITO PRUEBA SIN CANAL"]["canal"] is None

    # Registrar la recaudación del extracto: solo Tesorería; una vez.
    assert c.post(f"{url}/recaudacion", headers=_de("conta")).status_code == 403
    r = c.post(f"{url}/recaudacion", headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json() == {"recaudaciones": 2, "comisiones": 2}, r.text
    assert c.post(f"{url}/recaudacion", headers=_de("tesoreria")).status_code == 422
    d = c.get(url, headers=_de("tesoreria")).json()
    por = {x["concepto"]: x for x in d["renglones"]}
    neto = por["CR PRUEBA LIQ NETO"]["movimientos"][0]
    assert (
        neto["tipo"] == "recaudacion" and neto["canal_id"] == canal_neto and neto["bruto"] is None
    )

    # Lo que no tiene canal se registra a mano; la recaudación exige canal activo.
    sin = por["DEPOSITO PRUEBA SIN CANAL"]["id"]
    reg = f"{url}/renglones/{sin}/registrar"
    r = c.post(reg, json={"tipo": "recaudacion"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "canal" in r.json()["mensaje"]
    r = c.post(reg, json={"tipo": "recaudacion", "canal": canal_baja}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "dado de baja" in r.json()["mensaje"]
    r = c.post(
        reg,
        json={"tipo": "transferencia_recibida", "canal": canal_neto},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422
    r = c.post(
        reg,
        json={"tipo": "recaudacion", "canal": canal_neto, "bruto": "40"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422 and "no puede ser menor" in r.json()["mensaje"]
    r = c.post(
        reg,
        json={"tipo": "recaudacion", "canal": canal_neto, "bruto": "52,50"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text

    # Asiento por el bruto: sin bruto queda incompleto; con el bruto, la comisión al Debe.
    asientos = c.get(f"{url}/asientos", headers=_de("conta")).json()["asientos"]
    del_neto = next(a for a in asientos if a["movimiento_id"] == neto["id"])
    assert not del_neto["completo"] and "Falta el bruto" in del_neto["aviso"]
    bruto = f"{BAN}/movimientos/{neto['id']}/bruto"
    assert c.put(bruto, json={"bruto": "520"}, headers=_de("conta")).status_code == 403
    assert c.put(bruto, json={"bruto": "499,99"}, headers=_de("tesoreria")).status_code == 422
    r = c.put(bruto, json={"bruto": "520"}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["bruto"] == "520.00", r.text
    asientos = c.get(f"{url}/asientos", headers=_de("conta")).json()["asientos"]
    del_neto = next(a for a in asientos if a["movimiento_id"] == neto["id"])
    assert del_neto["aviso"] == ""
    assert [(x["que"], x["debe"], x["haber"]) for x in del_neto["lineas"]] == [
        (
            "PRUEBA-Banco Recaudacion n.º 999-9",
            "500.00",
            "0.00",
        ),
        ("Comisión PRUEBA-Canal neto", "20.00", "0.00"),
        ("Recaudación PRUEBA-Canal neto", "0.00", "520.00"),
    ]
    # Falta vincular las cuentas del canal nuevo (no se inventan).
    assert (
        "Recaudación PRUEBA-Canal neto"
        in c.get(f"{url}/asientos", headers=_de("conta")).json()["faltan"]
    )
    vinc = c.get(f"{BAN}/vinculos-contables", headers=_de("conta")).json()
    assert any(x["nombre"] == "Comisión PRUEBA-Canal neto" for x in vinc["filas"])

    # Listado de comisiones del mes: debitadas (10 + 2,10) y descontadas (20 y 0 del otro).
    q = {"anio": AYER.year, "mes": AYER.month}
    r = c.get(f"{BAN}/comisiones", params=q, headers=_de("conta"))
    assert r.status_code == 200, r.text
    por_canal = {x["canal"]: x for x in r.json()["canales"]}
    assert por_canal["Plus Pago (botón de pago)"]["total"] == "12.10"
    assert por_canal["PRUEBA-Canal neto"]["total"] == "22.50"
    assert {x["como"] for x in por_canal["PRUEBA-Canal neto"]["filas"]} == {
        "Descontada de lo acreditado"
    }
    r = c.get(f"{BAN}/comisiones.csv", params=q, headers=_de("conta"))
    assert r.status_code == 200 and "Total del mes" in r.text
    assert "PRUEBA-Canal neto" in r.text and "22,50" in r.text
    assert c.get(f"{BAN}/comisiones", params=q, headers=_de("pide")).status_code == 403


def test_registrar_solo_comisiones(cliente: TestClient) -> None:  # noqa: F811
    """Cuando el libro ya trae la recaudación (libro del sistema anterior) pero no las comisiones,
    se registran solo los débitos de comisión e IVA; los créditos se cruzan con el libro."""
    c = cliente
    _integrantes()
    cta = _cuenta(c, "PRUEBA-Banco Solo Comisiones", "999-8")
    libro = {"fecha_inicio": (HOY - timedelta(days=10)).isoformat(), "saldo_inicial": "0"}
    assert (
        c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria")).status_code == 204
    )
    ext = {
        "cuenta_id": cta,
        "desde": (HOY - timedelta(days=10)).isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "-15,10",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    f = AYER.strftime("%d/%m/%Y")
    # Entre la comisión y su IVA hay otro débito: el IVA se reconoce por el comprobante.
    texto = "\n".join(
        [
            "Fecha;Concepto;Comprobante;Importe;Saldo",
            f"{f};CR BOTON PAGO DE ASJ A EN;1;1000,00;1000,00",
            f"{f};DB COMICION BOTON DE PAGO;77;-10,00;990,00",
            f"{f};DB PRUEBA OTRO DEBITO;88;-1000,00;-10,00",
            f"{f};I.V.A.;77;-2,10;-12,10",
            f"{f};I.V.A.;99;-3,00;-15,10",
        ]
    )
    r = c.post(f"{url}/importar", json={"texto": texto}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cantidad"] == 5, r.text
    d = c.get(url, headers=_de("tesoreria")).json()
    ivas = {x["comprobante"]: x for x in d["renglones"] if x["concepto"] == "I.V.A."}
    assert ivas["77"]["canal"] == "Plus Pago (botón de pago)"
    assert ivas["99"]["canal"] is None

    assert c.post(f"{url}/comisiones", headers=_de("conta")).status_code == 403
    r = c.post(f"{url}/comisiones", headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json() == {"recaudaciones": 0, "comisiones": 2}, r.text
    r = c.post(f"{url}/comisiones", headers=_de("tesoreria"))
    assert r.status_code == 422 and "comisiones" in r.json()["mensaje"]
    d = c.get(url, headers=_de("tesoreria")).json()
    por = {(x["concepto"], x["comprobante"]): x for x in d["renglones"]}
    assert por[("CR BOTON PAGO DE ASJ A EN", "1")]["grupo_id"] is None  # el crédito no se toca
    comision = por[("DB COMICION BOTON DE PAGO", "77")]["movimientos"][0]
    assert comision["tipo"] == "comision_recaudacion" and comision["importe"] == "10.00"
    assert por[("I.V.A.", "77")]["grupo_id"] is not None
    assert por[("I.V.A.", "99")]["grupo_id"] is None
