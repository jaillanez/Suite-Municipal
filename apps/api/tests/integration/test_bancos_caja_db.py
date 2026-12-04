"""Libro banco, caja y conciliación bancaria contra PostgreSQL real.

Datos de prueba identificables: cuentas «PRUEBA-…», cajas y conceptos «PRUEBA-…», integrantes
`@prueba.test` (Tesorería y Contaduría). Los importes son ficticios. Todo se borra al terminar
(la limpieza es la de `test_gasto_db`).
"""

from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import (
    HOY,
    _admin,
    _de,
    _sql,
    cliente,  # noqa: F401 (fixture)
)
from tests.unit.test_bancos_caja_reglas import _xlsx

TES = "/api/v1/tesoreria"
BAN = "/api/v1/bancos"
CAJA = "/api/v1/caja"
INICIO = HOY - timedelta(days=20)


def _dia(dias_antes: int) -> str:
    return (HOY - timedelta(days=dias_antes)).isoformat()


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
            for of, email in (("TES", "tesoreria@prueba.test"), ("CONT", "conta@prueba.test"))
        ]
    )


def _cuenta(c: TestClient, banco: str, numero: str) -> str:
    r = c.post(
        f"{TES}/cuentas",
        json={"banco": banco, "numero": numero, "denominacion": "PRUEBA"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_libro_caja_y_conciliacion(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    a = _cuenta(c, "PRUEBA-Banco San Juan", "999-1")
    b = _cuenta(c, "PRUEBA-BBVA", "999-2")

    # Quién ve y quién opera.
    acceso = c.get(f"{BAN}/acceso", headers=_de("tesoreria")).json()
    assert acceso["opera"] and acceso["administra"]
    acceso = c.get(f"{BAN}/acceso", headers=_de("conta")).json()
    assert acceso["ve"] and not acceso["opera"]
    assert c.get(f"{BAN}/cuentas", headers=_de("pide")).status_code == 403

    # Sin libro abierto no se cargan movimientos.
    mov = {
        "tipo": "transferencia_recibida",
        "fecha": _dia(15),
        "importe": "20.000",
        "concepto": "PRUEBA-Tasa de comercio por transferencia",
        "comprobante": "TR-55",
    }
    r = c.post(f"{BAN}/cuentas/{a}/movimientos", json=mov, headers=_de("tesoreria"))
    assert r.status_code == 422 and "saldo inicial" in r.json()["mensaje"]

    # Apertura del libro: saldo según el banco.
    libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "100.000,00"}
    assert c.put(f"{BAN}/cuentas/{a}/libro", json=libro, headers=_de("conta")).status_code == 403
    futuro = {**libro, "fecha_inicio": (HOY + timedelta(days=1)).isoformat()}
    assert (
        c.put(f"{BAN}/cuentas/{a}/libro", json=futuro, headers=_de("tesoreria")).status_code == 422
    )
    assert (
        c.put(f"{BAN}/cuentas/{a}/libro", json=libro, headers=_de("tesoreria")).status_code == 204
    )
    libro_b = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{b}/libro", json=libro_b, headers=_admin()).status_code == 204

    # Movimientos a mano: solo Tesorería, fechas dentro del libro, importes válidos.
    assert (
        c.post(f"{BAN}/cuentas/{a}/movimientos", json=mov, headers=_de("conta")).status_code == 403
    )
    antes = {**mov, "fecha": (INICIO - timedelta(days=1)).isoformat()}
    r = c.post(f"{BAN}/cuentas/{a}/movimientos", json=antes, headers=_de("tesoreria"))
    assert r.status_code == 422
    r = c.post(
        f"{BAN}/cuentas/{a}/movimientos", json={**mov, "tipo": "pago"}, headers=_de("tesoreria")
    )
    assert r.status_code == 422
    r = c.post(
        f"{BAN}/cuentas/{a}/movimientos", json={**mov, "importe": "0"}, headers=_de("tesoreria")
    )
    assert r.status_code == 422
    r = c.post(f"{BAN}/cuentas/{a}/movimientos", json=mov, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    for extra in (
        {
            "tipo": "debito_bancario",
            "fecha": _dia(5),
            "importe": "1500",
            "concepto": "PRUEBA-Comisión mantenimiento",
        },
        {
            "tipo": "cheque_anterior",
            "fecha": INICIO.isoformat(),
            "importe": "30000",
            "concepto": "PRUEBA-Cheque a proveedor emitido antes del sistema",
            "comprobante": "Cheque 777",
        },
        {
            "tipo": "credito_bancario",
            "fecha": _dia(4),
            "importe": "99",
            "concepto": "PRUEBA-Cargado por error",
        },
    ):
        r = c.post(f"{BAN}/cuentas/{a}/movimientos", json=extra, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
    error = r.json()["id"]
    r = c.post(
        f"{BAN}/movimientos/{error}/anular", json={"motivo": "corto"}, headers=_de("tesoreria")
    )
    assert r.status_code == 422
    r = c.post(
        f"{BAN}/movimientos/{error}/anular",
        json={"motivo": "PRUEBA-Se cargó dos veces"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200 and r.json()["anulado"] is True

    # Transferencia entre cuentas: los dos movimientos juntos.
    trf = {"origen": a, "destino": a, "fecha": _dia(3), "importe": "10000"}
    assert c.post(f"{BAN}/transferencias", json=trf, headers=_de("tesoreria")).status_code == 422
    r = c.post(f"{BAN}/transferencias", json={**trf, "destino": b}, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    assert [m["sentido"] for m in r.json()] == ["egreso", "ingreso"]

    lib = c.get(
        f"{BAN}/cuentas/{a}/libro?desde={INICIO.isoformat()}&hasta={HOY.isoformat()}",
        headers=_de("conta"),
    ).json()
    assert lib["saldo_anterior"] == "100000.00"
    assert lib["saldo_final"] == "78500.00"  # 100.000 + 20.000 − 1.500 − 30.000 − 10.000
    assert (lib["ingresos"], lib["egresos"]) == ("20000.00", "41500.00")
    assert len(lib["movimientos"]) == 5 and lib["movimientos"][-1]["saldo"] == "78500.00"
    filas = {x["numero"]: x for x in c.get(f"{BAN}/cuentas", headers=_de("conta")).json()}
    assert filas["999-2"]["saldo"] == "10000.00"
    assert filas["999-1"]["cheques_sin_debitar"] == 1
    assert filas["999-1"]["importe_cheques_sin_debitar"] == "30000.00"

    # --- Caja ----------------------------------------------------------------------------------
    caja_in = {"nombre": "PRUEBA-Caja 1"}
    assert (
        c.post(f"{CAJA}/configuracion/cajas", json=caja_in, headers=_de("conta")).status_code == 403
    )
    r = c.post(f"{CAJA}/configuracion/cajas", json=caja_in, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    id_caja = r.json()["id"]
    assert (
        c.post(f"{CAJA}/configuracion/cajas", json=caja_in, headers=_de("tesoreria")).status_code
        == 409
    )
    conceptos = []
    for nombre in ("PRUEBA-Tasa de comercio", "PRUEBA-Multa de tránsito"):
        r = c.post(f"{CAJA}/configuracion/conceptos", json={"nombre": nombre}, headers=_admin())
        assert r.status_code == 201, r.text
        conceptos.append(r.json()["id"])

    assert (
        c.post(
            f"{CAJA}/cajas/{id_caja}/abrir", json={"fondo_inicial": "5000"}, headers=_de("conta")
        ).status_code
        == 403
    )
    r = c.post(
        f"{CAJA}/cajas/{id_caja}/abrir", json={"fondo_inicial": "5.000"}, headers=_de("tesoreria")
    )
    assert r.status_code == 201, r.text
    dia = r.json()["id"]
    r = c.post(
        f"{CAJA}/cajas/{id_caja}/abrir", json={"fondo_inicial": "5000"}, headers=_de("tesoreria")
    )
    assert r.status_code == 422  # ya está abierta

    cobro = {
        "contribuyente": "PRUEBA-Comercio Ficticio SRL",
        "documento": "30-99999999-7",
        "medio": "efectivo",
        "lineas": [
            {"concepto_id": conceptos[0], "detalle": "Período 11/2026", "importe": "1000"},
            {"concepto_id": conceptos[1], "detalle": "", "importe": "500,00"},
        ],
    }
    url_dia = f"{CAJA}/dias/{dia}"
    assert (
        c.post(
            f"{url_dia}/cobros", json={**cobro, "lineas": []}, headers=_de("tesoreria")
        ).status_code
        == 422
    )
    sin_cheque = {**cobro, "medio": "cheque"}
    assert c.post(f"{url_dia}/cobros", json=sin_cheque, headers=_de("tesoreria")).status_code == 422
    r = c.post(f"{url_dia}/cobros", json=cobro, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    primero = r.json()
    r = c.post(
        f"{url_dia}/cobros",
        json={
            **cobro,
            "medio": "cheque",
            "cheque_banco": "PRUEBA-Banco Nación",
            "cheque_numero": "00012345",
            "lineas": [{"concepto_id": conceptos[0], "importe": "8000"}],
        },
        headers=_de("tesoreria"),
    )
    assert r.status_code == 201, r.text
    numero = int(primero["recibo"].split("/")[0])
    assert r.json()["recibo"] == f"{numero + 1:06d}/{HOY.year}"
    r = c.post(
        f"{url_dia}/cobros",
        json={**cobro, "lineas": [{"concepto_id": conceptos[1], "importe": "200"}]},
        headers=_de("tesoreria"),
    )
    anulado = r.json()["id"]
    r = c.post(
        f"{url_dia}/cobros/{anulado}/anular",
        json={"motivo": "PRUEBA-Se cobró al contribuyente equivocado"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["arqueo"]["cobrado_efectivo"] == "1500.00" and j["cobrado_cheques"] == "8000.00"
    assert [x["concepto"] for x in j["por_concepto"]] == [
        "PRUEBA-Multa de tránsito",
        "PRUEBA-Tasa de comercio",
    ]
    assert len(j["cartera"]) == 1
    cheque = j["cartera"][0]["cobro_id"]

    # Recibo para imprimir (el documento se muestra con formato de CUIT).
    rec = c.get(f"{CAJA}/recibos/{primero['id']}", headers=_de("conta")).json()
    assert rec["documento"] == "30-99999999-7" and rec["importe"] == "1500.00"
    assert c.get(f"{CAJA}/recibos/{primero['id']}", headers=_de("pide")).status_code == 403

    # Depósito en el banco: efectivo y el cheque. Entra solo al libro banco.
    dep = {"cuenta_id": a, "comprobante": "BOL-1", "efectivo": "7000", "cheques": [cheque]}
    r = c.post(f"{url_dia}/depositos", json=dep, headers=_de("tesoreria"))
    assert r.status_code == 422  # hay $ 6.500 en efectivo
    r = c.post(f"{url_dia}/depositos", json={**dep, "efectivo": "1500"}, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["depositos"][0]["importe"] == "9500.00" and j["cartera"] == []
    assert j["arqueo"]["esperado"] == "5000.00"
    lib = c.get(f"{BAN}/cuentas/{a}/libro?desde={INICIO.isoformat()}", headers=_de("conta")).json()
    deposito = lib["movimientos"][-1]
    assert (deposito["tipo"], deposito["importe"], deposito["origen"]) == (
        "deposito",
        "9500.00",
        "caja",
    )
    assert lib["saldo_final"] == "88000.00"

    # Cierre con arqueo: una diferencia exige motivo.
    r = c.post(f"{url_dia}/cerrar", json={"efectivo_contado": "4900"}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "faltan $ 100,00" in r.json()["mensaje"], r.text
    r = c.post(
        f"{url_dia}/cerrar",
        json={"efectivo_contado": "4900", "motivo": "PRUEBA-Faltante de cambio a revisar"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["cerrada"] and j["arqueo"]["diferencia"] == "-100.00" and not j["puede_operar"]
    assert c.post(f"{url_dia}/cobros", json=cobro, headers=_de("tesoreria")).status_code == 422
    r = c.post(
        f"{CAJA}/cajas/{id_caja}/abrir", json={"fondo_inicial": "4900"}, headers=_de("tesoreria")
    )
    assert r.status_code == 409  # una vez por día
    estado = {x["nombre"]: x for x in c.get(f"{CAJA}/cajas", headers=_de("conta")).json()}
    assert estado["PRUEBA-Caja 1"]["ultima_cerrada"]["efectivo_contado"] == "4900.00"
    hist = c.get(f"{CAJA}/dias?caja={id_caja}", headers=_de("conta")).json()
    assert hist[0]["cobrado"] == "9500.00" and hist[0]["cobros"] == 2

    # --- Conciliación --------------------------------------------------------------------------
    ext = {
        "cuenta_id": a,
        "desde": INICIO.isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "100000",
        "saldo_final": "117650",
    }
    assert c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("conta")).status_code == 403
    antes_libro = {**ext, "desde": (INICIO - timedelta(days=1)).isoformat()}
    assert (
        c.post(f"{BAN}/conciliaciones", json=antes_libro, headers=_de("tesoreria")).status_code
        == 422
    )
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    id_ext = r.json()["id"]
    assert c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria")).status_code == 422

    def f(dias: int) -> str:
        return (HOY - timedelta(days=dias)).strftime("%d/%m/%Y")

    extracto = "\n".join(
        [
            "Fecha;Concepto;Comprobante;Débito;Crédito",
            f"{f(14)};TRANSF RECIBIDA;55;;20.000,00",
            f"{f(5)};COMISION MANT CTA;;1.500,00;",
            f"{f(3)};TRANSF A CTA PROPIA;;10.000,00;",
            f"{f(2)};IMP LEY 25413;;350,00;",
            f"{f(0)};DEPOSITO EFECTIVO;BOL-1;;9.500,00",
        ]
    )
    url_ext = f"{BAN}/conciliaciones/{id_ext}"
    malo = extracto.replace(f(2), "31/02/2026")
    r = c.post(f"{url_ext}/importar", json={"texto": malo}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "Fila 5" in r.json()["mensaje"], r.text
    r = c.post(f"{url_ext}/importar", json={"texto": extracto}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cantidad"] == 5, r.text
    r = c.post(f"{url_ext}/automatico", headers=_de("tesoreria"))
    assert r.json()["pares"] == 4, r.text
    assert c.post(f"{url_ext}/cerrar", headers=_de("tesoreria")).status_code == 422

    d = c.get(url_ext, headers=_de("conta")).json()
    assert d["puede_operar"] is False  # Contaduría consulta
    suelto = next(x for x in d["renglones"] if x["grupo_id"] is None)
    assert suelto["importe"] == "-350.00" and suelto["candidatos"] == []
    url_r = f"{url_ext}/renglones/{suelto['id']}"
    r = c.post(
        f"{url_r}/registrar",
        json={"tipo": "credito_bancario", "concepto": ""},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422  # un débito no se registra como crédito
    r = c.post(
        f"{url_r}/registrar",
        json={"tipo": "debito_bancario", "concepto": "PRUEBA-Impuesto a los débitos"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    d = r.json()
    res = d["resumen"]
    assert res["saldo_libro"] == "87650.00"  # 88.000 − 350
    assert res["egresos_pendientes"] == "30000.00"  # el cheque anterior sin debitar
    assert res["saldo_ajustado"] == "117650.00" and res["diferencia"] == "0.00"
    assert res["concilia"] is True
    assert [p["tipo"] for p in d["pendientes"]] == ["cheque_anterior"]

    # Un movimiento conciliado no se anula.
    imp = next(x for x in d["renglones"] if x["importe"] == "-350.00")["movimientos"][0]
    r = c.post(
        f"{BAN}/movimientos/{imp['id']}/anular",
        json={"motivo": "PRUEBA-No se puede anular"},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422 and "conciliado" in r.json()["mensaje"]

    r = c.post(f"{url_ext}/cerrar", headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cerrado"] is True, r.text
    assert c.post(f"{url_ext}/automatico", headers=_de("tesoreria")).status_code == 422

    # Período cerrado: no se cargan movimientos con esa fecha, el saldo inicial queda fijo y el
    # extracto siguiente arranca con el saldo final de este.
    r = c.post(
        f"{BAN}/cuentas/{a}/movimientos", json={**mov, "fecha": _dia(1)}, headers=_de("tesoreria")
    )
    assert r.status_code == 422
    assert (
        c.put(f"{BAN}/cuentas/{a}/libro", json=libro, headers=_de("tesoreria")).status_code == 422
    )
    filas = {x["numero"]: x for x in c.get(f"{BAN}/cuentas", headers=_de("conta")).json()}
    assert filas["999-1"]["conciliada_hasta"] == HOY.isoformat()
    lista = c.get(f"{BAN}/conciliaciones?cuenta={a}", headers=_de("conta")).json()
    assert len(lista) == 1 and lista[0]["cerrado"] and lista[0]["sueltos"] == 0


def test_conciliacion_en_grupos(cliente: TestClient) -> None:  # noqa: F811
    """Un renglón con varios movimientos (dos cobros acreditados juntos) y varios renglones con un
    movimiento (un débito que el banco hizo en dos partes): automático y a mano."""
    c = cliente
    _integrantes()
    cta = _cuenta(c, "PRUEBA-Banco Grupos", "999-3")
    libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "0"}
    assert (
        c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria")).status_code == 204
    )
    for tipo, dias, monto in (
        ("transferencia_recibida", 10, "1.000"),
        ("transferencia_recibida", 10, "500"),
        ("debito_bancario", 5, "300"),
    ):
        r = c.post(
            f"{BAN}/cuentas/{cta}/movimientos",
            json={"tipo": tipo, "fecha": _dia(dias), "importe": monto, "concepto": "PRUEBA-G"},
            headers=_de("tesoreria"),
        )
        assert r.status_code == 201, r.text
    ext = {
        "cuenta_id": cta,
        "desde": INICIO.isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "1.200",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"

    def f(dias: int) -> str:
        return (HOY - timedelta(days=dias)).strftime("%d/%m/%Y")

    texto = "\n".join(
        [
            "BANCO DE PRUEBA - EXTRACTO",
            "",
            "Fecha;Concepto;Importe;Saldo",
            f"{f(9)};CREDITOS VARIOS;1500,00;1500,00",
            f"{f(5)};DEBITO PARTE 1;-100,00;1400,00",
            f"{f(5)};DEBITO PARTE 2;-200,00;1200,00",
        ]
    )
    # Excel: la planilla se lee igual; una fecha fuera del período se informa con su fila.
    planilla = _xlsx(
        [
            ["BANCO DE PRUEBA"],
            ["Fecha", "Descripción", "Débito", "Crédito"],
            [f(1), "OK", None, 10],
            ["01/01/2020", "FUERA", None, 10],
        ]
    )
    r = c.post(
        f"{url}/importar",
        json={"xlsx": base64.b64encode(planilla).decode()},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422 and r.json()["mensaje"].startswith("Fila 4:"), r.text
    r = c.post(f"{url}/importar", json={"xlsx": "no es base64!"}, headers=_de("tesoreria"))
    assert r.status_code == 422
    r = c.post(f"{url}/importar", json={"texto": texto}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cantidad"] == 3, r.text
    r = c.post(f"{url}/automatico", headers=_de("tesoreria"))
    assert r.json()["pares"] == 3, r.text
    d = c.get(url, headers=_de("tesoreria")).json()
    assert d["resumen"]["concilia"] is True
    por_concepto = {x["concepto"]: x for x in d["renglones"]}
    credito = por_concepto["CREDITOS VARIOS"]
    assert sorted(m["importe_con_signo"] for m in credito["movimientos"]) == ["1000.00", "500.00"]
    parte = por_concepto["DEBITO PARTE 1"]
    assert parte["renglones_del_grupo"] == 2 and parte["automatico"] is True
    assert parte["grupo_id"] == por_concepto["DEBITO PARTE 2"]["grupo_id"]

    # Desconciliar deshace todo el grupo; a mano se vuelve a armar, y tiene que sumar lo mismo.
    r = c.post(f"{url}/renglones/{credito['id']}/desvincular", headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    libres = {m["importe_con_signo"]: m["id"] for m in r.json()["pendientes"]}
    assert set(libres) == {"1000.00", "500.00"}
    r = c.post(
        f"{url}/renglones/{credito['id']}/vincular",
        json={"movimientos": [libres["1000.00"]]},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 422 and "No suman lo mismo" in r.json()["mensaje"]
    r = c.post(
        f"{url}/grupos",
        json={"renglones": [credito["id"]], "movimientos": list(libres.values())},
        headers=_de("conta"),
    )
    assert r.status_code == 403
    r = c.post(
        f"{url}/grupos",
        json={"renglones": [credito["id"]], "movimientos": list(libres.values())},
        headers=_de("tesoreria"),
    )
    assert r.status_code == 200, r.text
    r = c.post(f"{url}/renglones/{parte['id']}/desvincular", headers=_de("tesoreria"))
    d = r.json()
    assert [x["grupo_id"] for x in d["renglones"] if x["concepto"].startswith("DEBITO")] == [
        None,
        None,
    ]
    debito = d["pendientes"][0]["id"]
    ids = [x["id"] for x in d["renglones"] if x["concepto"].startswith("DEBITO")]
    r = c.post(
        f"{url}/grupos", json={"renglones": ids, "movimientos": [debito]}, headers=_de("tesoreria")
    )
    assert r.status_code == 200 and r.json()["resumen"]["concilia"] is True, r.text
    r = c.post(f"{url}/cerrar", headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
