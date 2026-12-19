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
    r = c.post(f"{url}/automatico", headers=t)
    assert r.status_code == 200, r.text

    d = c.get(url, headers=t).json()
    assert d["tolerancia_importe"] == "1.00"
    assert d["libro_importado"] is False  # movimientos cargados a mano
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
    assert len(d["casi_iguales"]) == 1
    casi = d["casi_iguales"][0]
    assert casi["importe_banco"] == "1000.00" and casi["importe_libro"] == "1000.40"
    assert casi["diferencia"] == "-0.40"
    mes = [x for x in d["canales_mes"] if x["canal_id"] == id_canal]
    assert len(mes) == 1
    assert mes[0]["renglones"] == 2 and mes[0]["total_banco"] == "770.00"
    assert mes[0]["movimientos"] == 2 and mes[0]["total_libro"] == "800.00"
    assert mes[0]["diferencia"] == "30.00" and mes[0]["diferencia_anterior"] == "0.00"
    assert not d["resumen"]["concilia"]

    # Solo Tesorería.
    assert c.post(f"{url}/casi-iguales", headers=_de("conta")).status_code == 403
    assert c.post(f"{url}/canales/{id_canal}", headers=_de("conta")).status_code == 403

    r = c.post(f"{url}/casi-iguales", headers=t)
    assert r.status_code == 200 and r.json() == {"conciliados": 1}, r.text
    assert c.post(f"{url}/casi-iguales", headers=t).status_code == 422  # ya no quedan
    r = c.post(f"{url}/canales/{id_canal}", headers=t)
    assert r.status_code == 200 and r.json()["diferencia"] == "30.00", r.text
    assert c.post(f"{url}/canales/{id_canal}", headers=t).status_code == 422

    d = c.get(url, headers=t).json()
    por = {x["comprobante"]: x for x in d["renglones"]}
    juan = por["1"]
    assert sorted(m["tipo"] for m in juan["movimientos"]) == [
        "ajuste_egreso",
        "transferencia_recibida",
    ]
    ajuste = next(m for m in juan["movimientos"] if m["tipo"] == "ajuste_egreso")
    assert ajuste["importe"] == "0.40"
    lote = por["2"]
    assert lote["canal_del_grupo"] == "PRUEBA-Canal por mes"
    assert lote["diferencia_del_grupo"] == "30.00" and lote["movimientos"] == []
    res = d["resumen"]
    assert res["saldo_libro"] == "3800.00" and res["diferencias_canal"] == "30.00"
    assert res["saldo_ajustado"] == "3770.00" and res["concilia"], res

    # Deshacer la pareja anula su ajuste; volver a conciliarla crea otro.
    r = c.post(f"{url}/renglones/{juan['id']}/desvincular", headers=t)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["resumen"]["saldo_libro"] == "3800.40"
    assert len(d["casi_iguales"]) == 1
    assert c.post(f"{url}/casi-iguales", headers=t).json() == {"conciliados": 1}

    r = c.post(f"{url}/cerrar", headers=t)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["cerrado"] and d["resumen"]["diferencias_canal"] == "30.00"
    assert d["casi_iguales"] == [] and d["canales_mes"] == []
