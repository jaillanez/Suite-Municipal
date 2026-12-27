"""Libro banco, caja y conciliación bancaria contra PostgreSQL real.

Datos de prueba identificables: cuentas «PRUEBA-…», cajas y conceptos «PRUEBA-…», integrantes
`@prueba.test` (Tesorería y Contaduría). Los importes son ficticios. Todo se borra al terminar
(la limpieza es la de `test_gasto_db`).
"""

from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import (
    HOY,
    _admin,
    _de,
    _sql,
    cliente,  # noqa: F401 (fixture)
)
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_bancos_formatos_bancos import (
    NACION_PDF,
    NACION_ULTIMOS,
    NACION_XLS,
    SANTANDER,
    SANTANDER_PDF,
    UNA,
    _bbva,
)
from tests.unit.test_bancos_resumen_pdf import LIBRO, PRIMERA, SEGUNDA, _pdf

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


def test_varios_periodos_abiertos(cliente: TestClient) -> None:  # noqa: F811
    """Dos períodos en curso de la misma cuenta: saldos encadenados, cierre en orden y un cheque del
    primero que el banco debita en el segundo."""
    c = cliente
    _integrantes()
    cta = _cuenta(c, "PRUEBA-Banco Períodos", "999-8")
    h = _de("tesoreria")
    libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "1.000"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=h).status_code == 204

    def mov(tipo: str, dias: int, importe: str, concepto: str) -> None:
        r = c.post(
            f"{BAN}/cuentas/{cta}/movimientos",
            json={"tipo": tipo, "fecha": _dia(dias), "importe": importe, "concepto": concepto},
            headers=h,
        )
        assert r.status_code == 201, r.text

    def crear(desde: int, hasta: int, inicial: str, final: str) -> Any:
        return c.post(
            f"{BAN}/conciliaciones",
            json={
                "cuenta_id": cta,
                "desde": _dia(desde),
                "hasta": _dia(hasta),
                "saldo_inicial": inicial,
                "saldo_final": final,
            },
            headers=h,
        )

    def renglon(url: str, dias: int, concepto: str, importe: str) -> None:
        r = c.post(
            f"{url}/renglones",
            json={"fecha": _dia(dias), "concepto": concepto, "importe": importe},
            headers=h,
        )
        assert r.status_code in (200, 201), r.text

    # Primer período: días 20 a 11; segundo: 10 a 1. El 50 del día 11 está en el banco el mismo
    # día; el 200 (cheque) sale del libro el día 11 y del banco el día 9.
    mov("transferencia_recibida", 11, "50", "PRUEBA-P uno")
    mov("debito_bancario", 11, "200", "PRUEBA-P cheque")
    mov("transferencia_recibida", 5, "70", "PRUEBA-P dos")

    r = crear(10, 1, "1.040", "920")  # se puede empezar por el segundo
    assert r.status_code == 201, r.text
    dos = f"{BAN}/conciliaciones/{r.json()['id']}"
    r = crear(20, 10, "1.000", "1.040")
    assert r.status_code == 422 and "no se superponga" in r.json()["mensaje"], r.text
    r = crear(20, 11, "1.000", "1.050")
    assert r.status_code == 422 and "saldo inicial de la conciliación" in r.json()["mensaje"]
    r = crear(20, 11, "1.000", "1.040")
    assert r.status_code == 201, r.text
    uno = f"{BAN}/conciliaciones/{r.json()['id']}"

    # Corregir el final del primero corrige el inicial del segundo; este no se cambia por su lado.
    saldos = {"saldo_inicial": "1.000", "saldo_final": "1.050"}
    assert c.put(f"{uno}/saldos", json=saldos, headers=h).status_code == 200
    d = c.get(dos, headers=h).json()
    assert d["saldo_inicial"] == "1050.00"
    assert [x["hasta"] for x in d["abiertos_antes"]] == [_dia(11)]
    malo = {"saldo_inicial": "1.000", "saldo_final": "920"}
    assert c.put(f"{dos}/saldos", json=malo, headers=h).status_code == 422

    renglon(uno, 11, "TRANSF UNO", "50")
    renglon(dos, 10, "TRANSF PARECIDA", "50")
    renglon(dos, 9, "CHEQUE", "-200")
    renglon(dos, 5, "TRANSF DOS", "70")
    filas = {x["numero"]: x for x in c.get(f"{BAN}/cuentas", headers=h).json()}
    assert [x["hasta"] for x in filas["999-8"]["conciliaciones_abiertas"]] == [_dia(11), _dia(1)]

    # Lo automático del segundo no toma los movimientos del primero, que sigue abierto.
    r = c.post(f"{dos}/automatico", headers=h)
    assert r.status_code == 200 and r.json()["pares"] == 1, r.text
    d = c.get(dos, headers=h).json()
    por = {x["concepto"]: x for x in d["renglones"]}
    assert por["TRANSF DOS"]["grupo_id"] and por["TRANSF PARECIDA"]["grupo_id"] is None
    # A mano sí: el cheque del primero que el banco debitó en el segundo.
    cheque = next(m for m in d["pendientes"] if m["concepto"] == "PRUEBA-P cheque")
    url_cheque = f"{dos}/renglones/{por['CHEQUE']['id']}"
    r = c.post(f"{url_cheque}/vincular", json={"movimientos": [cheque["id"]]}, headers=h)
    assert r.status_code == 200, r.text

    # En el primero el cheque sigue siendo una partida pendiente, y concilia igual.
    assert c.post(f"{uno}/automatico", headers=h).json()["pares"] == 1
    d = c.get(uno, headers=h).json()
    assert d["pendientes"] == []
    assert [m["concepto"] for m in d["conciliados_despues"]] == ["PRUEBA-P cheque"]
    assert d["resumen"]["saldo_libro"] == "850.00"
    assert d["resumen"]["egresos_pendientes"] == "200.00"
    assert d["resumen"]["concilia"] is True, d["resumen"]

    # El renglón que solo está en el banco se registra; el segundo queda listo, pero cierra después.
    r = c.post(
        f"{dos}/renglones/{por['TRANSF PARECIDA']['id']}/registrar",
        json={"tipo": "transferencia_recibida", "concepto": "PRUEBA-P del banco"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    final = {"saldo_inicial": "1.050", "saldo_final": "970"}
    r = c.put(f"{dos}/saldos", json=final, headers=h)
    assert r.status_code == 200, r.text
    r = c.post(f"{dos}/cerrar", headers=h)
    assert r.status_code == 422 and "Primero hay que cerrar" in r.json()["mensaje"], r.text
    r = c.post(f"{uno}/cerrar", headers=h)
    assert r.status_code == 200, r.text
    assert [m["concepto"] for m in r.json()["pendientes"]] == ["PRUEBA-P cheque"]
    r = c.post(f"{dos}/cerrar", headers=h)
    assert r.status_code == 200 and r.json()["resumen"]["diferencia"] == "0.00", r.text


def test_no_cierra_si_falta_un_periodo_del_medio(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    cta = _cuenta(c, "PRUEBA-Banco Hueco", "999-9")
    h = _de("tesoreria")
    libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=h).status_code == 204
    urls = []
    for desde, hasta, saldo in ((20, 16, "0"), (10, 5, "100")):
        r = c.post(
            f"{BAN}/conciliaciones",
            json={
                "cuenta_id": cta,
                "desde": _dia(desde),
                "hasta": _dia(hasta),
                "saldo_inicial": saldo,
                "saldo_final": saldo,
            },
            headers=h,
        )
        assert r.status_code == 201, r.text
        urls.append(f"{BAN}/conciliaciones/{r.json()['id']}")
    assert c.post(f"{urls[0]}/cerrar", headers=h).status_code == 200
    r = c.post(f"{urls[1]}/cerrar", headers=h)
    assert r.status_code == 422 and "período del medio" in r.json()["mensaje"], r.text


def test_corregir_saldo_del_libro(cliente: TestClient) -> None:  # noqa: F811
    """Desde la conciliación se corrige el saldo inicial del libro: se mueven todos los períodos,
    con motivo, y ya no se puede si hay una conciliación cerrada."""
    c = cliente
    _integrantes()
    cta = _cuenta(c, "PRUEBA-Banco Saldo", "999-10")
    h = _de("tesoreria")
    libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "1.000"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=h).status_code == 204
    mov = {"tipo": "debito_bancario", "fecha": _dia(12), "importe": "100", "concepto": "PRUEBA-S"}
    r = c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=h)
    assert r.status_code == 201, r.text
    urls = []
    for desde, hasta in ((18, 16), (8, 1)):
        r = c.post(
            f"{BAN}/conciliaciones",
            json={
                "cuenta_id": cta,
                "desde": _dia(desde),
                "hasta": _dia(hasta),
                "saldo_inicial": "1.500",
                "saldo_final": "1.500",
            },
            headers=h,
        )
        assert r.status_code == 201, r.text
        urls.append(f"{BAN}/conciliaciones/{r.json()['id']}")
    uno, dos = urls
    d = c.get(dos, headers=h).json()
    assert d["resumen"]["saldo_libro"] == "900.00" and d["puede_corregir_libro"] is True
    assert d["huecos_antes"] == [
        {"desde": _dia(20), "hasta": _dia(19)},
        {"desde": _dia(15), "hasta": _dia(9)},
    ]

    bien = {"saldo_visto": "900.00", "saldo_correcto": "1.400", "motivo": "PRUEBA-Saldo mal"}
    url = f"{dos}/saldo-libro"
    assert c.put(url, json=bien, headers=_de("conta")).status_code == 403
    for malo in (
        {**bien, "motivo": ""},
        {**bien, "saldo_visto": "901.00"},
        {**bien, "saldo_correcto": "900"},
        {**bien, "saldo_correcto": "mil"},
    ):
        assert c.put(url, json=malo, headers=h).status_code == 422, malo
    assert c.get(dos, headers=h).json()["resumen"]["saldo_libro"] == "900.00"

    r = c.put(url, json=bien, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["saldo_libro"] == "1400.00"
    assert r.json()["saldo_inicial_libro"] == "1500.00"
    d = c.get(uno, headers=h).json()
    assert d["resumen"]["saldo_libro"] == "1500.00" and d["resumen"]["concilia"] is True

    assert c.post(f"{uno}/cerrar", headers=h).status_code == 200
    r = c.put(url, json={**bien, "saldo_visto": "1400.00", "saldo_correcto": "1.300"}, headers=h)
    assert r.status_code == 422 and "conciliada hasta" in r.json()["mensaje"], r.text
    assert c.get(dos, headers=h).json()["puede_corregir_libro"] is False


def test_vinculos_contables_y_asientos(cliente: TestClient) -> None:  # noqa: F811
    """Cada cuenta bancaria y tipo de movimiento con su cuenta contable (cuentas «PRUEBA-…»), y
    los asientos que propone la conciliación con esos vínculos."""
    c = cliente
    _integrantes()
    a = _cuenta(c, "PRUEBA-Banco Asientos", "999-5")
    b = _cuenta(c, "PRUEBA-Banco Destino", "999-6")
    ahora = datetime.now(UTC)
    uuids = {k: str(uuid.uuid4()) for k in ("ba", "bb", "deb", "tasas", "titulo")}
    ids = {k: f"cuenta:{v}" for k, v in uuids.items()}
    _sql(
        [
            (
                "INSERT INTO contabilidad.cuenta (id, codigo, nombre, padre_id, imputable, activo, "
                "actualizado_en, actualizado_por) VALUES (:id, :cod, :n, NULL, :imp, true, :t, "
                "'PRUEBA')",
                {"id": uuids[k], "cod": cod, "n": n, "imp": imp, "t": ahora},
            )
            for k, cod, n, imp in (
                ("ba", "PRUEBA-1.1.1.02", "Banco A", True),
                ("bb", "PRUEBA-1.1.1.03", "Banco B", True),
                ("deb", "PRUEBA-5.1.1", "Gastos bancarios", True),
                ("tasas", "PRUEBA-4.1.1", "Tasas", True),
                ("titulo", "PRUEBA-1", "Activo", False),
            )
        ]
    )
    for cta in (a, b):
        libro = {"fecha_inicio": INICIO.isoformat(), "saldo_inicial": "1.000"}
        r = c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria"))
        assert r.status_code == 204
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

    # La lista: cuentas bancarias, tipos y retenciones; solo cuentas imputables para elegir.
    v = c.get(f"{BAN}/vinculos-contables", headers=_de("conta")).json()
    assert v["puede_editar"]
    claves = {f["clave"]: f for f in v["filas"]}
    assert f"banco:{a}" in claves and "tipo:debito_bancario" in claves
    assert "tipo:transferencia_salida" not in claves  # usa la cuenta del otro banco
    elegibles = {x["codigo"]: x for x in v["cuentas"]}
    assert "PRUEBA-1.1.1.02" in elegibles and "PRUEBA-1" not in elegibles
    # También las partidas: las de recursos de la migración 0017 y las de gastos.
    assert elegibles["10101010101"]["grupo"] == "Partidas de recursos"
    assert elegibles["10101010101"]["id"] == "partida:10101010101"
    assert any(x["grupo"] == "Partidas de gastos" for x in v["cuentas"])
    assert c.get(f"{BAN}/vinculos-contables", headers=_de("pide")).status_code == 403

    # Permisos y validaciones.
    cambio = {"vinculos": [{"clave": f"banco:{a}", "cuenta_id": ids["ba"]}]}
    assert c.put(f"{BAN}/vinculos-contables", json=cambio, headers=_de("pide")).status_code == 403
    titulo = {"vinculos": [{"clave": f"banco:{a}", "cuenta_id": ids["titulo"]}]}
    r = c.put(f"{BAN}/vinculos-contables", json=titulo, headers=_de("conta"))
    assert r.status_code == 422 and "imputable" in r.json()["mensaje"]
    rara = {"vinculos": [{"clave": "banco:otra-cosa", "cuenta_id": ids["ba"]}]}
    assert c.put(f"{BAN}/vinculos-contables", json=rara, headers=_de("conta")).status_code == 422
    for mala in ("partida:19999999999", f"cuenta:{uuid.uuid4()}", "cuenta:no-es-uuid"):
        sin = {"vinculos": [{"clave": f"banco:{a}", "cuenta_id": mala}]}
        r = c.put(f"{BAN}/vinculos-contables", json=sin, headers=_de("conta"))
        assert r.status_code == 404, (mala, r.text)
    otra = {"vinculos": [{"clave": f"banco:{a}", "cuenta_id": uuids["ba"]}]}  # sin «cuenta:»
    assert c.put(f"{BAN}/vinculos-contables", json=otra, headers=_de("conta")).status_code == 422

    # Sin vínculos: los asientos salen, pero dicen qué falta.
    ext = {
        "cuenta_id": a,
        "desde": INICIO.isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "1.000",
        "saldo_final": "1.084,50",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}/asientos"
    d = c.get(url, headers=_de("conta")).json()
    assert len(d["asientos"]) == 3 and not any(x["completo"] for x in d["asientos"])
    assert "PRUEBA-Banco Asientos n.º 999-5" in d["faltan"]

    # Contaduría vincula todo y los asientos quedan completos.
    todo = {
        "vinculos": [
            {"clave": f"banco:{a}", "cuenta_id": ids["ba"]},
            {"clave": f"banco:{b}", "cuenta_id": ids["bb"]},
            {"clave": "tipo:debito_bancario", "cuenta_id": ids["deb"]},
            # Un ingreso del banco contra una partida de recursos (decidido el 04/12/2026).
            {"clave": "tipo:transferencia_recibida", "cuenta_id": "partida:10101010101"},
        ]
    }
    r = c.put(f"{BAN}/vinculos-contables", json=todo, headers=_de("conta"))
    assert r.status_code == 200 and r.json()["cambiados"] == 4, r.text
    r = c.put(f"{BAN}/vinculos-contables", json=todo, headers=_de("tesoreria"))
    assert r.json()["cambiados"] == 0  # nada cambió: no se registra de nuevo
    d = c.get(url, headers=_de("tesoreria")).json()
    assert d["faltan"] == [] and all(x["completo"] for x in d["asientos"]), d
    deb = next(x for x in d["asientos"] if x["tipo"] == "Débito del banco")
    assert [(li["cuenta"], li["debe"], li["haber"]) for li in deb["lineas"]] == [
        ("PRUEBA-5.1.1 Gastos bancarios", "15.50", "0.00"),
        ("PRUEBA-1.1.1.02 Banco A", "0.00", "15.50"),
    ]
    rec = next(x for x in d["asientos"] if x["tipo"] == "Transferencia recibida")
    assert [li["cuenta"] for li in rec["lineas"]] == [
        "PRUEBA-1.1.1.02 Banco A",
        "10101010101 INMUEBLES VIGENTE",
    ]
    tr = next(x for x in d["asientos"] if x["concepto"] == "PRUEBA-Entre cuentas")
    assert [li["cuenta"] for li in tr["lineas"]] == [
        "PRUEBA-1.1.1.03 Banco B",
        "PRUEBA-1.1.1.02 Banco A",
    ]
    eventos = _sql(
        [
            (
                "SELECT count(*) FROM auditoria.evento WHERE accion = 'bancos.vinculo_contable' "
                "AND entidad_id = :b",
                {"b": f"banco:{a}"},
            )
        ]
    )
    assert eventos[0][0][0] == 1

    # Quitar un vínculo: el asiento vuelve a avisar.
    quitar = {"vinculos": [{"clave": "tipo:debito_bancario", "cuenta_id": None}]}
    assert c.put(f"{BAN}/vinculos-contables", json=quitar, headers=_de("conta")).is_success
    d = c.get(url, headers=_de("conta")).json()
    assert d["faltan"] == ["Débito del banco"]


def test_resumen_pdf_y_libro_anterior(cliente: TestClient) -> None:  # noqa: F811
    """El libro banco del sistema anterior (Excel) y el resumen del Banco San Juan (PDF), con
    datos ficticios en el formato de los reales de octubre de 2026."""
    c = cliente
    _integrantes()
    cta = _cuenta(c, "PRUEBA-Banco San Juan PDF", "999/1")
    libro = {"fecha_inicio": "2026-09-01", "saldo_inicial": "1.000"}
    r = c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria"))
    assert r.status_code == 204

    # Libro del sistema anterior: solo Tesorería; se puede volver a subir sin duplicar.
    planilla = {"xlsx": base64.b64encode(_xlsx(LIBRO)).decode()}
    url_libro = f"{BAN}/cuentas/{cta}/libro/importar"
    assert c.post(url_libro, json=planilla, headers=_de("conta")).status_code == 403
    r = c.post(url_libro, json=planilla, headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    assert r.json() == {"importados": 4, "repetidos": 0, "ingresos": "500.00", "egresos": "1202.10"}
    r = c.post(url_libro, json=planilla, headers=_de("tesoreria"))
    assert r.json()["importados"] == 0 and r.json()["repetidos"] == 4
    lib = c.get(
        f"{BAN}/cuentas/{cta}/libro?desde=2026-09-01&hasta=2026-10-31", headers=_de("conta")
    ).json()
    tipos = {m["tipo_etiqueta"] for m in lib["movimientos"]}
    assert tipos == {"Ingreso del libro banco anterior", "Egreso del libro banco anterior"}

    # Conciliación de octubre con saldos equivocados: el PDF lo avisa.
    ext = {
        "cuenta_id": cta,
        "desde": "2026-10-01",
        "hasta": "2026-10-30",
        "saldo_inicial": "1.000",
        "saldo_final": "2.000",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    pdf = {"pdf": base64.b64encode(_pdf(PRIMERA + SEGUNDA)).decode()}
    r = c.post(f"{url}/importar", json=pdf, headers=_de("tesoreria"))
    assert r.status_code == 422 and "Según el PDF" in r.json()["mensaje"], r.text
    saldos = {"saldo_inicial": "1.000", "saldo_final": "2.287,90"}
    assert c.put(f"{url}/saldos", json=saldos, headers=_de("tesoreria")).status_code == 200
    # El libro subido como extracto: se avisa dónde va.
    r = c.post(f"{url}/importar", json=planilla, headers=_de("tesoreria"))
    assert r.status_code == 422 and "libro banco" in r.json()["mensaje"]
    assert (
        c.post(f"{url}/importar", json={"pdf": "no!"}, headers=_de("tesoreria")).status_code == 422
    )
    # El renglón del 30/09 (antes del período) entra por la tolerancia de días.
    r = c.post(f"{url}/importar", json=pdf, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["cantidad"] == 5, r.text

    # Automático: el ingreso, los dos pagos al mismo proveedor que el banco debitó juntos, la
    # comisión y la del 30/09, que el libro todavía no tiene: no se agrega (el sistema anterior la
    # carga después), se concilia por el total del mes. Queda la transferencia entre cuentas
    # propias.
    r = c.post(f"{url}/automatico", headers=_de("tesoreria"))
    assert r.json() == {
        "pares": 4,
        "comisiones": 0,
        "casi_iguales": 0,
        "comisiones_del_mes": 1,
        "con_comision": 0,
        "anulaciones": 0,
    }, r.text
    d = c.get(url, headers=_de("tesoreria")).json()
    sueltos = [x for x in d["renglones"] if x["grupo_id"] is None]
    assert sorted(x["importe"] for x in sueltos) == ["2000.00"]
    debito = next(x for x in d["renglones"] if x["importe"] == "-1200.00")
    assert len(debito["movimientos"]) == 2


def test_extractos_de_otros_bancos(cliente: TestClient) -> None:  # noqa: F811
    """Excel del Santander (.xlsx) y del Banco Nación (.xls) y resúmenes en PDF del BBVA, del
    Santander y del Banco Nación, con datos ficticios en el
    formato de los reales de 2026."""
    c = cliente
    _integrantes()

    def conciliacion(numero: str, inicial: str, final: str) -> str:
        cta = _cuenta(c, f"PRUEBA-{numero}", numero)
        libro = {"fecha_inicio": "2026-09-01", "saldo_inicial": inicial}
        assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria")).is_success
        ext = {
            "cuenta_id": cta,
            "desde": "2026-10-01",
            "hasta": "2026-10-31",
            "saldo_inicial": inicial,
            "saldo_final": final,
        }
        r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
        return f"{BAN}/conciliaciones/{r.json()['id']}"

    def subir(url: str, campo: str, datos: bytes) -> Any:
        cuerpo = {campo: base64.b64encode(datos).decode()}
        return c.post(f"{url}/importar", json=cuerpo, headers=_de("tesoreria"))

    # Santander: la planilla dice la cuenta; si no es la de la conciliación, no se carga.
    santander = _xlsx(SANTANDER)
    otra = conciliacion("111-222222/3", "0", "0")
    r = subir(otra, "xlsx", santander)
    assert r.status_code == 422 and "es de la cuenta 999-000001/1" in r.json()["mensaje"], r.text
    url = conciliacion("999-000001/1", "0", "1150,50")
    r = subir(url, "xlsx", santander)
    assert r.status_code == 200 and r.json()["cantidad"] == 3, r.text

    # Banco Nación: el .xls viejo va por el mismo campo que el .xlsx.
    url = conciliacion("9999999", "0", "0")
    r = subir(url, "xlsx", NACION_XLS.read_bytes())
    assert r.status_code == 200 and r.json()["cantidad"] == 3, r.text
    comprobantes = sorted(
        x["comprobante"] for x in c.get(url, headers=_de("tesoreria")).json()["renglones"]
    )
    assert comprobantes == ["0002", "0003", "0004"]

    # BBVA: los saldos del PDF tienen que coincidir con los de la conciliación.
    pdf = _pdf(_bbva([UNA]))
    url = conciliacion("999-000002/2", "1.000", "2.000")
    r = subir(url, "pdf", pdf)
    assert r.status_code == 422 and "Según el PDF" in r.json()["mensaje"], r.text
    saldos = {"saldo_inicial": "1.000", "saldo_final": "1.950"}
    assert c.put(f"{url}/saldos", json=saldos, headers=_de("tesoreria")).status_code == 200
    r = subir(url, "pdf", pdf)
    assert r.status_code == 200 and r.json()["cantidad"] == 4, r.text

    # Santander en PDF: trae dos cuentas y se toma la de la conciliación.
    pdf = _pdf(SANTANDER_PDF)
    cta = _cuenta(c, "PRUEBA-SANTANDER-PDF", "999-000001/1")
    libro = {"fecha_inicio": "2026-04-01", "saldo_inicial": "1.000"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria")).is_success
    ext = {
        "cuenta_id": cta,
        "desde": "2026-04-01",
        "hasta": "2026-04-30",
        "saldo_inicial": "1.000",
        "saldo_final": "250",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    r = subir(url, "pdf", pdf)
    assert r.status_code == 422 and "Según el PDF" in r.json()["mensaje"], r.text
    saldos = {"saldo_inicial": "1.000", "saldo_final": "300"}
    assert c.put(f"{url}/saldos", json=saldos, headers=_de("tesoreria")).status_code == 200
    r = subir(url, "pdf", pdf)
    assert r.status_code == 200 and r.json()["cantidad"] == 4, r.text

    # Banco Nación en PDF: el estado de cuenta (dos quincenas) y «Últimos movimientos».
    cta = _cuenta(c, "PRUEBA-NACION-PDF", "99999/01")
    libro = {"fecha_inicio": "2026-01-01", "saldo_inicial": "1.000"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=_de("tesoreria")).is_success
    for desde, hasta, inicial, final, lineas, cantidad in (
        ("2026-01-01", "2026-01-31", "1.000", "929,50", NACION_PDF, 3),
        ("2026-11-01", "2026-11-30", "900", "1.079", NACION_ULTIMOS, 2),
    ):
        ext = {
            "cuenta_id": cta,
            "desde": desde,
            "hasta": hasta,
            "saldo_inicial": inicial,
            "saldo_final": final,
        }
        r = c.post(f"{BAN}/conciliaciones", json=ext, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
        url = f"{BAN}/conciliaciones/{r.json()['id']}"
        r = subir(url, "pdf", _pdf(lineas))
        assert r.status_code == 200 and r.json()["cantidad"] == cantidad, r.text
