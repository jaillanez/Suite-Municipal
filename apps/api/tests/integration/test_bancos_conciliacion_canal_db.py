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
    assert r.json() == {"pares": 2, "comisiones": 0, "casi_iguales": 1}, r.text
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
                "contenido) SELECT gen_random_uuid(), id, 'liq-prueba.pdf', 'application/pdf', "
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
        assert adj["nombre"] == "liq-prueba.pdf" and adj["tipo"] == "application/pdf"
        base = f"{BAN}/correo/mensajes/{liq[0]['mensaje_id']}/adjuntos/{adj['id']}"
        r = c.get(base, headers=t)
        assert r.headers["content-disposition"].startswith("attachment;"), r.headers
        r = c.get(f"{base}?ver=true", headers=t)
        assert r.status_code == 200 and r.headers["content-disposition"].startswith("inline;")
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
