"""Conciliación: parejas casi iguales (con ajuste) y un canal por el total del mes, contra
PostgreSQL real.

Datos de prueba identificables: cuenta «PRUEBA-…», canal «PRUEBA-…», integrantes `@prueba.test`.
Importes ficticios. Todo se borra al terminar (la limpieza es la de `test_gasto_db`).
"""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import BAN, _cuenta, _integrantes
from tests.integration.test_gasto_db import (
    HOY,
    _de,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

AYER = HOY - timedelta(days=1)
BORRAR_LIQ = "DELETE FROM bancos.correo_mensaje WHERE message_id = 'subida:prueba-liq'"


def test_casi_iguales_y_canal_por_mes(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    canal = {
        "nombre": "PRUEBA-Canal por mes",
        "frases_credito": "PRUEBA CR CANAL",
        "frases_comision": "",
        "frases_libro": "PRUEBA LIBRO CANAL",
        "acredita": "neto",
    }
    r = c.post(f"{BAN}/canales", json=canal, headers=t)
    assert r.status_code == 201, r.text
    id_canal = r.json()["id"]
    assert r.json()["frases_libro"] == "PRUEBA LIBRO CANAL"

    cta = _cuenta(c, "PRUEBA-Banco Casi Iguales", "999-7")
    libro = {"fecha_inicio": (HOY - timedelta(days=10)).isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    for concepto, importe in (
        ("PRUEBA TRANSF JUAN PEREZ", "1000,40"),  # el banco dice 1000,00 (error de tipeo)
        ("PRUEBA LIBRO CANAL dia 1", "500"),
        ("PRUEBA LIBRO CANAL dia 2", "300"),
        ("PRUEBA TRANSF EXACTA", "2000"),
    ):
        mov = {
            "tipo": "transferencia_recibida",
            "fecha": AYER.isoformat(),
            "importe": importe,
            "concepto": concepto,
        }
        r = c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=t)
        assert r.status_code == 201, r.text

    ext = {
        "cuenta_id": cta,
        "desde": (HOY - timedelta(days=10)).isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "3770,00",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=t)
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    f = AYER.strftime("%d/%m/%Y")
    texto = "\n".join(
        [
            "Fecha;Concepto;Comprobante;Importe;Saldo",
            f"{f};CR POR DEBIN PRUEBA JUAN;1;1000,00;1000,00",
            f"{f};CR PRUEBA CR CANAL LOTE A;2;450,00;1450,00",
            f"{f};CR PRUEBA CR CANAL LOTE B;3;320,00;1770,00",
            f"{f};CR PRUEBA OTRA;4;2000,00;3770,00",
        ]
    )
    r = c.post(f"{url}/importar", json={"texto": texto}, headers=t)
    assert r.status_code == 200 and r.json()["cantidad"] == 4, r.text
    d = c.get(url, headers=t).json()
    assert d["tolerancia_importe"] == "1.00"
    assert d["libro_importado"] is False  # movimientos cargados a mano
    # Pistas antes de conciliar: lo parecido del libro y lo del canal ese día.
    por = {x["comprobante"]: x for x in d["renglones"]}
    assert por["1"]["parecido"]["concepto"] == "PRUEBA TRANSF JUAN PEREZ"
    assert por["1"]["diferencia_parecido"] == "-0.40"
    dia = por["2"]["dia"]
    assert dia["canal"] == "PRUEBA-Canal por mes" and dia["renglones"] == 2
    assert dia["total_banco"] == "770.00" and dia["total_libro"] == "800.00"
    assert dia["diferencia"] == "30.00"
    assert por["2"]["primero_del_dia"] and not por["3"]["primero_del_dia"]
    pistas = {p["movimiento_id"]: p for p in d["pistas_libro"]}
    assert len(pistas) == 3  # Juan (parecido) y los dos del canal (día)

    # Con el libro del sistema anterior (importado), registrar la recaudación la duplicaría.
    _sql(
        [
            (
                "UPDATE bancos.movimiento SET origen = 'importado' WHERE cuenta_id = :c",
                {"c": cta},
            )
        ]
    )
    d = c.get(url, headers=t).json()
    assert d["libro_importado"] is True
    r = c.post(f"{url}/recaudacion", headers=t)
    assert r.status_code == 422 and "duplicaría" in r.json()["mensaje"], r.text

    # El automático hace todo lo seguro: el par exacto y la pareja casi igual con su ajuste.
    assert c.post(f"{url}/automatico", headers=_de("conta")).status_code == 403
    r = c.post(f"{url}/automatico", headers=t)
    assert r.json() == {
        "pares": 2,
        "comisiones": 0,
        "casi_iguales": 1,
        "comisiones_del_mes": 0,
        "con_comision": 0,
        "anulaciones": 0,
    }, r.text
    d = c.get(url, headers=t).json()
    assert d["casi_iguales"] == []
    juan = next(x for x in d["renglones"] if x["comprobante"] == "1")
    assert sorted(m["tipo"] for m in juan["movimientos"]) == [
        "ajuste_egreso",
        "transferencia_recibida",
    ]
    ajuste = next(m for m in juan["movimientos"] if m["tipo"] == "ajuste_egreso")
    assert ajuste["importe"] == "0.40"

    # Deshacer la pareja anula su ajuste; se vuelve a conciliar a mano desde la pista.
    r = c.post(f"{url}/renglones/{juan['id']}/desvincular", headers=t)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["resumen"]["saldo_libro"] == "3800.40"
    juan = next(x for x in d["renglones"] if x["comprobante"] == "1")
    mov = juan["parecido"]["id"]
    cuerpo = {"renglon": juan["id"], "movimiento": mov}
    assert c.post(f"{url}/con-ajuste", json=cuerpo, headers=_de("conta")).status_code == 403
    r = c.post(f"{url}/con-ajuste", json=cuerpo, headers=t)
    assert r.status_code == 200, r.text
    assert c.post(f"{url}/con-ajuste", json=cuerpo, headers=t).status_code == 422
    assert c.post(f"{url}/casi-iguales", headers=t).status_code == 422  # ya no quedan

    # «Ver el día»: el canal de cada cobro del libro y la liquidación subida del canal.
    _sql([(BORRAR_LIQ, {})])
    _sql(
        [
            (
                "INSERT INTO bancos.correo_mensaje (id, message_id, uid, carpeta, remitente, "
                "asunto, recibido_en, texto, omitidos, estado, nota, leido_en) VALUES "
                "(gen_random_uuid(), 'subida:prueba-liq', 0, 'Subida a mano', 'PRUEBA', "
                "'Liquidación PRUEBA-Canal por mes: liq-prueba.pdf', now(), '', '', "
                "'pendiente', '', now())",
                {},
            ),
            (
                "INSERT INTO bancos.correo_adjunto (id, mensaje_id, nombre, tipo, tamanio, "
                "contenido) SELECT gen_random_uuid(), id, 'liq-prueba.pdf', "
                "'application/octet-stream', "
                "8, '%PDF-1.4'::bytea FROM bancos.correo_mensaje "
                "WHERE message_id = 'subida:prueba-liq'",
                {},
            ),
        ]
    )
    try:
        d = c.get(url, headers=t).json()
        dia1 = next(m for m in d["pendientes"] if m["concepto"] == "PRUEBA LIBRO CANAL dia 1")
        dia2 = next(m for m in d["pendientes"] if m["concepto"] == "PRUEBA LIBRO CANAL dia 2")
        assert d["canal_libro"] == {dia1["id"]: id_canal, dia2["id"]: id_canal}
        liq = [x for x in d["liquidaciones"] if x["canal_id"] == id_canal]
        assert [x["asunto"] for x in liq] == ["Liquidación PRUEBA-Canal por mes: liq-prueba.pdf"]
        adj = liq[0]["adjuntos"][0]
        # El correo lo declaró genérico (así llegan los de Gire): se reconoce por el contenido.
        assert adj["nombre"] == "liq-prueba.pdf" and adj["tipo"] == "application/pdf"
        base = f"{BAN}/correo/mensajes/{liq[0]['mensaje_id']}/adjuntos/{adj['id']}"
        r = c.get(base, headers=t)
        assert r.headers["content-disposition"].startswith("attachment;"), r.headers
        r = c.get(f"{base}?ver=true", headers=t)
        assert r.status_code == 200 and r.headers["content-disposition"].startswith("inline;")
        assert r.headers["content-type"] == "application/pdf"
    finally:
        _sql([(BORRAR_LIQ, {})])
    por = {x["comprobante"]: x for x in d["renglones"]}
    elegidos = {"renglones": [por["2"]["id"]], "movimientos": [dia1["id"]]}
    r = c.post(f"{url}/canales/{id_canal}/elegidos", json=elegidos, headers=_de("conta"))
    assert r.status_code == 403
    mal = {"renglones": [por["2"]["id"]], "movimientos": [mov]}  # Juan: no es del canal
    r = c.post(f"{url}/canales/{id_canal}/elegidos", json=mal, headers=t)
    assert r.status_code == 422, r.text
    r = c.post(f"{url}/canales/{id_canal}/elegidos", json=elegidos, headers=t)
    assert r.status_code == 200 and r.json()["diferencia"] == "50.00", r.text

    # Lo que queda del canal, por día (lote B 320 contra el libro 300).
    assert c.post(f"{url}/canales/{id_canal}", headers=_de("conta")).status_code == 403
    otro_dia = (AYER - timedelta(days=1)).isoformat()
    r = c.post(f"{url}/canales/{id_canal}?fecha={otro_dia}", headers=t)
    assert r.status_code == 422, r.text
    r = c.post(f"{url}/canales/{id_canal}?fecha={AYER.isoformat()}", headers=t)
    assert r.status_code == 200 and r.json()["diferencia"] == "-20.00", r.text

    d = c.get(url, headers=t).json()
    por = {x["comprobante"]: x for x in d["renglones"]}
    lote = por["2"]
    assert lote["canal_del_grupo"] == "PRUEBA-Canal por mes"
    assert lote["diferencia_del_grupo"] == "50.00" and lote["movimientos"] == []
    res = d["resumen"]
    assert res["saldo_libro"] == "3800.00" and res["diferencias_canal"] == "30.00"
    assert res["saldo_ajustado"] == "3770.00" and res["concilia"], res

    r = c.post(f"{url}/cerrar", headers=t)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["cerrado"] and d["resumen"]["diferencias_canal"] == "30.00"
    assert d["casi_iguales"] == [] and d["canales_mes"] == []


def test_comisiones_con_libro_del_sistema_anterior(cliente: TestClient) -> None:  # noqa: F811
    """El libro del sistema anterior carga las comisiones del banco juntas y más tarde: el
    automático no las agrega (las duplicaría), las concilia por el total del mes y la diferencia
    pasa al período siguiente, donde el libro las trae y se compensa."""
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    cta = _cuenta(c, "PRUEBA-Banco Comisiones Anterior", "999-6")
    d1, d2 = HOY - timedelta(days=20), HOY - timedelta(days=11)
    d3, d4 = HOY - timedelta(days=10), HOY - timedelta(days=1)
    libro = {"fecha_inicio": d1.isoformat(), "saldo_inicial": "1000"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    for tipo, dia, importe, concepto in (
        ("transferencia_recibida", d1, "500", "PRUEBA COBRO UNO"),
        ("transferencia_recibida", d3, "700", "PRUEBA COBRO DOS"),
        # Trae lo del período 1 (12,10) y lo del 2 (24,20).
        ("debito_bancario", d4, "36,30", "Comisiones Bancarias · PRUEBA TESORERIA"),
    ):
        mov = {"tipo": tipo, "fecha": dia.isoformat(), "importe": importe, "concepto": concepto}
        r = c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=t)
        assert r.status_code == 201, r.text
    _sql([("UPDATE bancos.movimiento SET origen = 'importado' WHERE cuenta_id = :c", {"c": cta})])

    urls = []
    for desde, hasta, ini, fin, cobro, com, iva in (
        (d1, d2, "1000,00", "1487,90", "500,00", "-10,00", "-2,10"),
        (d3, d4, "1487,90", "2163,70", "700,00", "-20,00", "-4,20"),
    ):
        ext = {
            "cuenta_id": cta,
            "desde": desde.isoformat(),
            "hasta": hasta.isoformat(),
            "saldo_inicial": ini,
            "saldo_final": fin,
        }
        r = c.post(f"{BAN}/conciliaciones", json=ext, headers=t)
        assert r.status_code == 201, r.text
        url = f"{BAN}/conciliaciones/{r.json()['id']}"
        f = desde.strftime("%d/%m/%Y")
        filas = [
            "Fecha;Concepto;Comprobante;Importe",
            f"{f};CR PRUEBA COBRO;1;{cobro}",
            f"{f};DB COMICION BOTON DE PAGO;77;{com}",
            f"{f};I.V.A.;77;{iva}",
        ]
        r = c.post(f"{url}/importar", json={"texto": "\n".join(filas)}, headers=t)
        assert r.status_code == 200 and r.json()["cantidad"] == 3, r.text
        urls.append(url)

    def movimientos() -> list[dict[str, object]]:
        q = {"desde": d1.isoformat(), "hasta": HOY.isoformat()}
        r = c.get(f"{BAN}/cuentas/{cta}/libro", params=q, headers=t)
        assert r.status_code == 200, r.text
        return list(r.json()["movimientos"])

    antes = len(movimientos())
    r = c.post(f"{urls[0]}/comisiones", headers=t)
    assert r.status_code == 422 and "duplicaría" in r.json()["mensaje"], r.text

    esperado = {
        "pares": 3,
        "comisiones": 0,
        "casi_iguales": 0,
        "comisiones_del_mes": 2,
        "con_comision": 0,
        "anulaciones": 0,
    }
    r = c.post(f"{urls[0]}/automatico", headers=t)
    assert r.json() == esperado, r.text
    d = c.get(urls[0], headers=t).json()
    assert len(movimientos()) == antes  # el libro no cambia
    assert d["resumen"]["saldo_libro"] == "1500.00"
    assert d["resumen"]["diferencias_canal"] == "12.10"
    assert d["resumen"]["diferencia"] == "0.00"
    com = next(x for x in d["renglones"] if x["concepto"] == "I.V.A.")
    assert com["canal_del_grupo"] == "Comisiones del banco"
    assert com["diferencia_del_grupo"] == "12.10" and com["movimientos"] == []

    # Se puede deshacer y volver a hacer, sin rastros en el libro.
    r = c.post(f"{urls[0]}/renglones/{com['id']}/desvincular", headers=t)
    assert r.status_code == 200 and r.json()["resumen"]["diferencias_canal"] == "0.00", r.text
    r = c.post(f"{urls[0]}/automatico", headers=t)
    assert r.json()["comisiones_del_mes"] == 2, r.text
    assert len(movimientos()) == antes

    # El listado del mes las sigue mostrando, sacadas del extracto.
    q2 = {"anio": d1.year, "mes": d1.month}
    lista = c.get(f"{BAN}/comisiones", params=q2, headers=t).json()
    propias = [
        x["importe"] for k in lista["canales"] for x in k["filas"] if x["banco"].endswith("999-6")
    ]
    assert {"10.00", "2.10"} <= set(propias)

    assert c.post(f"{urls[0]}/cerrar", headers=t).status_code == 200

    # Período 2: el libro trae las de los dos y la diferencia queda en cero.
    r = c.post(f"{urls[1]}/automatico", headers=t)
    assert r.json() == esperado, r.text
    d = c.get(urls[1], headers=t).json()
    assert d["resumen"]["diferencias_canal"] == "0.00"
    assert d["resumen"]["diferencia"] == "0.00" and d["pendientes"] == []
    assert c.post(f"{urls[1]}/cerrar", headers=t).status_code == 200


def test_comision_por_empresa(cliente: TestClient) -> None:  # noqa: F811
    """Una empresa que descuenta: con el porcentaje cargado el automático aparea lo acreditado con
    lo cobrado y registra la comisión; sin porcentaje, la marca la persona. El listado del mes la
    suma por empresa y la compara con lo que cargó el sistema anterior, sin agregar movimientos."""
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    canal = {
        "nombre": "PRUEBA-Empresa con porcentaje",
        "frases_credito": "PRUEBA CR EMPRESA",
        "frases_libro": "PRUEBA LIBRO EMPRESA",
        "acredita": "bruto",
        "porcentaje": "4,84",
    }
    assert c.post(f"{BAN}/canales", json=canal, headers=t).status_code == 422  # acredita el total
    canal["acredita"] = "neto"
    for malo in ("cuatro", "0", "-1", "100", "4,84123"):
        r = c.post(f"{BAN}/canales", json=canal | {"porcentaje": malo}, headers=t)
        assert r.status_code == 422, (malo, r.text)
    r = c.post(f"{BAN}/canales", json=canal, headers=t)
    assert r.status_code == 201 and r.json()["porcentaje"] == "4.8400", r.text
    con = r.json()["id"]
    # Sin mandar el porcentaje, no se cambia.
    r = c.put(
        f"{BAN}/canales/{con}",
        json={k: v for k, v in canal.items() if k != "porcentaje"},
        headers=t,
    )
    assert r.json()["porcentaje"] == "4.8400", r.text
    otra = {"nombre": "PRUEBA-Tarjeta", "frases_credito": "PRUEBA CR TARJETA", "acredita": "neto"}
    r = c.post(f"{BAN}/canales", json=otra, headers=t)
    assert r.status_code == 201 and r.json()["porcentaje"] is None, r.text
    sin = r.json()["id"]

    cta = _cuenta(c, "PRUEBA-Banco Comision Empresa", "999-5")
    # Todo dentro de un mes ya terminado, para mirar el listado de ese mes.
    fin = HOY.replace(day=1) - timedelta(days=1)
    dia = fin.replace(day=10)
    inicio = fin.replace(day=1)
    libro = {"fecha_inicio": inicio.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    for tipo, corrido, importe, concepto in (
        ("transferencia_recibida", 1, "10000", "PRUEBA LIBRO EMPRESA uno"),  # neto 9516,00
        ("transferencia_recibida", 0, "6000", "PRUEBA LIBRO EMPRESA dos"),  # sin acreditar justo
        ("transferencia_recibida", 0, "1000", "PRUEBA COBROS VARIOS"),  # no dice de quién es
        ("debito_bancario", 5, "774,40", "Comisiones Bancarias · PRUEBA TESORERIA"),
    ):
        mov = {
            "tipo": tipo,
            "fecha": (dia + timedelta(days=corrido)).isoformat(),
            "importe": importe,
            "concepto": concepto,
        }
        r = c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=t)
        assert r.status_code == 201, r.text
    _sql([("UPDATE bancos.movimiento SET origen = 'importado' WHERE cuenta_id = :c", {"c": cta})])
    ext = {
        "cuenta_id": cta,
        "desde": inicio.isoformat(),
        "hasta": fin.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "16000,00",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=t)
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    f = dia.strftime("%d/%m/%Y")
    filas = [
        "Fecha;Concepto;Comprobante;Importe",
        f"{f};PRUEBA CR EMPRESA;1;9516,00",
        f"{f};PRUEBA CR EMPRESA;2;5500,00",
        f"{f};PRUEBA CR TARJETA;3;984,00",
    ]
    r = c.post(f"{url}/importar", json={"texto": "\n".join(filas)}, headers=t)
    assert r.status_code == 200, r.text

    r = c.post(f"{url}/automatico", headers=t)
    assert r.json()["con_comision"] == 1 and r.json()["casi_iguales"] == 0, r.text
    d = c.get(url, headers=t).json()
    por = {x["comprobante"]: x for x in d["renglones"]}
    assert por["1"]["es_comision"] and por["1"]["diferencia_del_grupo"] == "484.00"
    assert por["2"]["grupo_id"] is None  # no coincide con el porcentaje: queda para la persona
    assert por["3"]["dia"]["movimientos"] == 0  # el libro no nombra a la tarjeta
    movs = {m["concepto"]: m["id"] for m in d["pendientes"]}

    # La tarjeta, a mano, con un cobro que el libro no le atribuye a nadie.
    marcados = {
        "renglones": [por["3"]["id"]],
        "movimientos": [movs["PRUEBA LIBRO EMPRESA dos"]],
        "es_comision": True,
    }
    r = c.post(f"{url}/canales/{sin}/elegidos", json=marcados, headers=t)
    assert r.status_code == 422, r.text  # es un cobro de otra empresa
    marcados["movimientos"] = [movs["PRUEBA COBROS VARIOS"]]
    r = c.post(f"{url}/canales/{sin}/elegidos", json=marcados, headers=_de("conta"))
    assert r.status_code == 403
    r = c.post(f"{url}/canales/{sin}/elegidos", json=marcados, headers=t)
    assert r.status_code == 200 and r.json()["diferencia"] == "16.00", r.text
    # La otra se concilia sin decir que es comisión: no entra en el total, pero se avisa.
    marcados = {
        "renglones": [por["2"]["id"]],
        "movimientos": [movs["PRUEBA LIBRO EMPRESA dos"]],
    }
    r = c.post(f"{url}/canales/{con}/elegidos", json=marcados, headers=t)
    assert r.status_code == 200 and r.json()["diferencia"] == "500.00", r.text

    r = c.get(f"{BAN}/comisiones?anio={fin.year}&mes={fin.month}", headers=t)
    assert r.status_code == 200, r.text
    mes = r.json()
    totales = {x["canal"]: x["total"] for x in mes["canales"]}
    assert totales["PRUEBA-Empresa con porcentaje"] == "484.00"
    assert totales["PRUEBA-Tarjeta"] == "16.00"
    assert mes["sin_registrar"] == 1
    control = {x["canal"]: x for x in mes["control"]}
    empresa = control["PRUEBA-Empresa con porcentaje"]
    assert empresa["cobrado"] == "16000.00" and empresa["esperada"] == "774.40"
    assert empresa["registrada"] == "484.00" and empresa["cargada"] == "774.40"
    assert control["PRUEBA-Tarjeta"]["esperada"] is None
    assert [x["canal"] for x in mes["cargadas"]] == ["PRUEBA-Empresa con porcentaje"]
    r = c.get(f"{BAN}/comisiones.csv?anio={fin.year}&mes={fin.month}", headers=t)
    assert "Descontada de lo acreditado;484,00" in r.text

    # No se agregó ningún movimiento, y al deshacer la comisión sale del listado.
    r = c.post(f"{url}/renglones/{por['1']['id']}/desvincular", headers=t)
    assert r.status_code == 200, r.text
    assert r.json()["resumen"]["saldo_libro"] == "16225.60"  # 17000 − 774,40
    mes = c.get(f"{BAN}/comisiones?anio={fin.year}&mes={fin.month}", headers=t).json()
    assert "PRUEBA-Empresa con porcentaje" not in {x["canal"] for x in mes["canales"]}


def test_automatico_suma_lotes_dentro_del_canal(cliente: TestClient) -> None:  # noqa: F811
    """Con muchos créditos cerca, en la cuenta entera no se prueban sumas; dentro del canal sí: un
    cobro del libro con los lotes que suman exacto. Lo que no suma queda suelto."""
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    canal = {
        "nombre": "PRUEBA-Canal en lotes",
        "frases_credito": "PRUEBA CR LOTES",
        "frases_libro": "PRUEBA LIBRO LOTES",
        "acredita": "bruto",
    }
    assert c.post(f"{BAN}/canales", json=canal, headers=t).status_code == 201
    cta = _cuenta(c, "PRUEBA-Banco Lotes", "999-4")
    inicio = HOY - timedelta(days=20)
    libro = {"fecha_inicio": inicio.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    dia = HOY - timedelta(days=9)
    for corrido, importe, concepto in (
        (0, "600,60", "PRUEBA LIBRO LOTES uno"),  # 100,10 + 200,20 + 300,30
        (0, "777,77", "PRUEBA LIBRO LOTES dos"),  # un lote, 8 días después
        (0, "5000", "PRUEBA LIBRO LOTES tres"),  # nada suma esto
    ):
        mov = {
            "tipo": "transferencia_recibida",
            "fecha": (dia + timedelta(days=corrido)).isoformat(),
            "importe": importe,
            "concepto": concepto,
        }
        r = c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=t)
        assert r.status_code == 201, r.text
    f, tarde = dia.strftime("%d/%m/%Y"), (dia + timedelta(days=8)).strftime("%d/%m/%Y")
    filas = ["Fecha;Concepto;Comprobante;Importe"]
    filas += [
        f"{f};PRUEBA CR LOTES;{i};{x}" for i, x in enumerate(("100,10", "200,20", "300,30"), 1)
    ]
    # 30 créditos ajenos al canal: pasan el máximo de candidatos de la cuenta entera.
    filas += [f"{f};PRUEBA OTRO CREDITO;{100 + i};{10 + i},01" for i in range(30)]
    filas.append(f"{tarde};PRUEBA CR LOTES;4;777,77")
    total = sum(10 + i for i in range(30)) + 0.30 + 600.60 + 777.77
    ext = {
        "cuenta_id": cta,
        "desde": inicio.isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": f"{total:.2f}".replace(".", ","),
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=t)
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    r = c.post(f"{url}/importar", json={"texto": "\n".join(filas)}, headers=t)
    assert r.status_code == 200, r.text

    r = c.post(f"{url}/automatico", headers=t)
    assert r.json()["pares"] == 4, r.text
    d = c.get(url, headers=t).json()
    por = {x["comprobante"]: x for x in d["renglones"]}
    assert len({por[i]["grupo_id"] for i in "123"}) == 1 and por["1"]["grupo_id"]
    assert [m["importe"] for m in por["1"]["movimientos"]] == ["600.60"]
    assert [m["importe"] for m in por["4"]["movimientos"]] == ["777.77"]
    assert por["1"]["diferencia_del_grupo"] is None  # suma exacto: no deja diferencia
    assert por["100"]["grupo_id"] is None
    assert [m["importe"] for m in d["pendientes"]] == ["5000.00"]


def test_cada_comision_debitada_con_su_deposito(cliente: TestClient) -> None:  # noqa: F811
    """La comisión que el banco debita aparte se muestra con su depósito; si no da el porcentaje,
    avisa. No concilia ni agrega movimientos."""
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    canal = {
        "nombre": "PRUEBA-Canal con comisión",
        "frases_credito": "PRUEBA CR DEBITA",
        "frases_comision": "PRUEBA DB COMISION",
        "acredita": "bruto",
        "tasas_comision": "1,15; 2,15",
    }
    for malo in ({"acredita": "neto"}, {"tasas_comision": "x"}, {"frases_comision": ""}):
        assert c.post(f"{BAN}/canales", json=canal | malo, headers=t).status_code == 422
    r = c.post(f"{BAN}/canales", json=canal, headers=t)
    assert r.status_code == 201 and r.json()["tasas_comision"] == "1,15; 2,15", r.text
    # Sin mandarlas no se cambian.
    sin = {k: v for k, v in canal.items() if k != "tasas_comision"}
    r = c.put(f"{BAN}/canales/{r.json()['id']}", json=sin, headers=t)
    assert r.json()["tasas_comision"] == "1,15; 2,15", r.text
    cta = _cuenta(c, "PRUEBA-Banco Debita", "999-5")
    dia = HOY - timedelta(days=3)
    inicio = dia.replace(day=1)
    libro = {"fecha_inicio": inicio.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    f = dia.strftime("%d/%m/%Y")
    filas = [
        "Fecha;Concepto;Comprobante;Importe",
        f"{f};PRUEBA CR DEBITA;100;10000,00",
        f"{f};PRUEBA CR DEBITA;205;40000,00",
        f"{f};PRUEBA DB COMISION;900;-115,00",
        f"{f};I.V.A.;900;-24,15",
        f"{f};PRUEBA DB COMISION;901;-830,00",
        f"{f};I.V.A.;901;-174,30",
    ]
    ext = {
        "cuenta_id": cta,
        "desde": inicio.isoformat(),
        "hasta": HOY.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "48856,55",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=t)
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    r = c.post(f"{url}/importar", json={"texto": "\n".join(filas)}, headers=t)
    assert r.status_code == 200, r.text
    d = c.get(url, headers=t).json()
    por = {(x["comprobante"], x["concepto"]): x for x in d["renglones"]}
    bien = por["100", "PRUEBA CR DEBITA"]["comision"]
    assert (bien["importe"], bien["iva"], bien["tasa"]) == ("115.00", "24.15", "1.1500")
    assert bien["coincide"] is True and bien["lotes"] == 1
    mal = por["205", "PRUEBA CR DEBITA"]["comision"]
    assert (mal["importe"], mal["esperada"], mal["coincide"]) == ("830.00", "860.00", False)
    assert por["900", "PRUEBA DB COMISION"]["comision"] is None
    assert all(x["grupo_id"] is None for x in d["renglones"])

    # Registradas en el libro, el listado del mes dice de qué depósito es cada una.
    r = c.post(f"{url}/comisiones", headers=t)
    assert r.status_code == 200, r.text
    mes = {"anio": dia.year, "mes": dia.month}
    r = c.get(f"{BAN}/comisiones", params=mes, headers=t).json()
    filas_canal = next(x for x in r["canales"] if x["canal"] == canal["nombre"])["filas"]
    lotes = {x["importe"]: x["lote"] for x in filas_canal}
    assert lotes["115.00"]["total_lotes"] == "10000.00" and lotes["115.00"]["coincide"]
    assert lotes["830.00"]["total_lotes"] == "40000.00" and not lotes["830.00"]["coincide"]
    assert lotes["24.15"] is None  # el IVA va con su comisión
    csv = c.get(f"{BAN}/comisiones.csv", params=mes, headers=t).text
    assert ";115,00;10000,00;1,15;115,00" in csv
