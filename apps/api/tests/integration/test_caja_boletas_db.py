"""Caja: boletas de Rentas por código de barras, cobro con tarjeta y por transferencia.

Datos de prueba identificables: cajas, conceptos, posnets y cuentas «PRUEBA-…», boletas con
números ficticios (99xxxxx) e integrantes `@prueba.test`. Todo se borra al terminar (la limpieza
es la de `test_gasto_db`).
"""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import BAN, CAJA, _cuenta, _integrantes
from tests.integration.test_gasto_db import (
    HOY,
    _admin,
    _de,
    cliente,  # noqa: F401 (fixture)
)
from tests.unit.test_caja_boleta import armar


def _boleta(numero: int, *, vence_en: int = 10, importe: int = 660000) -> str:
    vto = HOY + timedelta(days=vence_en)
    return armar(
        importe_centavos=importe,
        anio=vto.year,
        dia_del_anio=vto.timetuple().tm_yday,
        boleta=numero,
        recargo_centavos=3203,
        dias=7,
    )


def test_boletas_tarjeta_y_transferencia(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    teso = _de("tesoreria")
    cuenta = _cuenta(c, "PRUEBA-Banco San Juan", "998-1")

    # Configuración: concepto con código de boleta y ramo; otro sin ramo; un posnet.
    r = c.post(
        f"{CAJA}/configuracion/conceptos",
        json={
            "nombre": "PRUEBA-Contribución sobre Inmuebles",
            "codigo_boleta": "03",
            "ramo": "inmuebles",
        },
        headers=_admin(),
    )
    assert r.status_code == 201, r.text
    inmuebles = r.json()
    assert inmuebles["codigo_boleta"] == "03" and inmuebles["ramo"] == "inmuebles"
    r = c.post(
        f"{CAJA}/configuracion/conceptos",
        json={"nombre": "PRUEBA-Otro con el mismo código", "codigo_boleta": "03"},
        headers=_admin(),
    )
    assert r.status_code == 409
    r = c.post(
        f"{CAJA}/configuracion/conceptos",
        json={"nombre": "PRUEBA-Código mal", "codigo_boleta": "3A"},
        headers=_admin(),
    )
    assert r.status_code == 422
    r = c.post(
        f"{CAJA}/configuracion/conceptos", json={"nombre": "PRUEBA-Sellado"}, headers=_admin()
    )
    sellado = r.json()["id"]
    r = c.post(
        f"{CAJA}/configuracion/posnets",
        json={"nombre": "PRUEBA-Clover Mini · Fiserv"},
        headers=_de("conta"),
    )
    assert r.status_code == 403
    r = c.post(
        f"{CAJA}/configuracion/posnets",
        json={"nombre": "PRUEBA-Clover Mini · Fiserv"},
        headers=teso,
    )
    assert r.status_code == 201, r.text
    posnet = r.json()["id"]

    r = c.post(f"{CAJA}/configuracion/cajas", json={"nombre": "PRUEBA-Caja B"}, headers=teso)
    id_caja = r.json()["id"]
    r = c.post(f"{CAJA}/cajas/{id_caja}/abrir", json={"fondo_inicial": "0"}, headers=teso)
    assert r.status_code == 201, r.text
    url_dia = f"{CAJA}/dias/{r.json()['id']}"

    # Leer: no guarda nada, propone el concepto y el importe del día.
    b1 = _boleta(9900101)
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": b1}, headers=_de("conta"))
    assert r.status_code == 403  # lee quien opera la caja
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": b1}, headers=teso)
    assert r.status_code == 200, r.text
    leida = r.json()
    assert leida["numero"] == "9900101" and leida["importe"] == "6600.00"
    assert leida["concepto_id"] == inmuebles["id"] and leida["recibo_anterior"] is None
    r = c.post(
        f"{CAJA}/boletas/leer", json={"codigo": b1[:-1] + str((int(b1[-1]) + 1) % 10)}, headers=teso
    )
    assert r.status_code == 422 and "verificadores" in r.json()["mensaje"]
    # Sellado: mismo código 03, un solo vencimiento y un importe fijo configurado.
    r = c.put(
        f"{CAJA}/configuracion/conceptos/{sellado}",
        json={"nombre": "PRUEBA-Sellado", "importe_boleta": "1.300,00"},
        headers=_admin(),
    )
    assert r.status_code == 200 and r.json()["importe_boleta"] == "1300.00", r.text
    r = c.post(
        f"{CAJA}/configuracion/conceptos",
        json={"nombre": "PRUEBA-Otro con el mismo importe", "importe_boleta": "1300"},
        headers=_admin(),
    )
    assert r.status_code == 409
    vto_s = HOY + timedelta(days=20)
    un_vto = armar(
        importe_centavos=130000,
        anio=vto_s.year,
        dia_del_anio=vto_s.timetuple().tm_yday,
        boleta=9900190,
    )
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": un_vto}, headers=teso)
    assert r.json()["concepto_id"] == sellado, r.text
    # Con dos vencimientos, aunque el importe coincida, va con el concepto del código.
    dos_vto = _boleta(9900191, importe=130000)
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": dos_vto}, headers=teso)
    assert r.json()["concepto_id"] == inmuebles["id"]
    # Otro importe de un solo vencimiento: concepto del código.
    otro = armar(
        importe_centavos=150000,
        anio=vto_s.year,
        dia_del_anio=vto_s.timetuple().tm_yday,
        boleta=9900192,
    )
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": otro}, headers=teso)
    assert r.json()["concepto_id"] == inmuebles["id"]
    vencida = _boleta(9900199, vence_en=-30)
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": vencida}, headers=teso)
    assert r.status_code == 422 and "venció" in r.json()["mensaje"]

    # Cobro en efectivo de dos boletas: el importe sale del código. Quién paga y su DNI o CUIT
    # van siempre con boletas (el código de barras no trae el titular).
    b2 = _boleta(9900102, importe=3465000)
    dos = {
        "medio": "efectivo",
        "lineas": [
            {"concepto_id": inmuebles["id"], "codigo_barras": b1, "importe": "1"},
            {"concepto_id": inmuebles["id"], "codigo_barras": b2},
        ],
    }
    r = c.post(f"{url_dia}/cobros", json=dos, headers=teso)
    assert r.status_code == 422 and "quién paga" in r.json()["mensaje"]
    dos["contribuyente"] = "PRUEBA-Vecino Ficticio"
    r = c.post(f"{url_dia}/cobros", json=dos, headers=teso)
    assert r.status_code == 422 and "DNI o CUIT" in r.json()["mensaje"]
    dos["documento"] = "20000000001"
    r = c.post(f"{url_dia}/cobros", json=dos, headers=teso)
    assert r.status_code == 201, r.text
    efectivo = r.json()
    # La misma boleta no se cobra dos veces.
    r = c.post(
        f"{url_dia}/cobros",
        json={
            "medio": "efectivo",
            "contribuyente": "PRUEBA-Vecino Ficticio",
            "documento": "20000000001",
            "lineas": [{"concepto_id": inmuebles["id"], "codigo_barras": b1}],
        },
        headers=teso,
    )
    assert r.status_code == 409 and efectivo["recibo"] in r.json()["mensaje"]
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": b1}, headers=teso)
    assert r.json()["recibo_anterior"] == efectivo["recibo"]
    # Con un concepto sin boleta hay que escribir quién paga.
    r = c.post(
        f"{url_dia}/cobros",
        json={"medio": "efectivo", "lineas": [{"concepto_id": sellado, "importe": "500"}]},
        headers=teso,
    )
    assert r.status_code == 422

    # Tarjeta: pide posnet y que el concepto tenga ramo; pasa a Tesorería → Tarjetas.
    b3 = _boleta(9900103)
    tarjeta = {
        "medio": "tarjeta",
        "contribuyente": "PRUEBA-Vecino Ficticio",
        "documento": "20000000001",
        "tarjeta_clase": "debito",
        "tarjeta_marca": "Visa",
        "tarjeta_cupon": "123",
        "lineas": [{"concepto_id": inmuebles["id"], "codigo_barras": b3}],
    }
    r = c.post(f"{url_dia}/cobros", json=tarjeta, headers=teso)
    assert r.status_code == 422 and "posnet" in r.json()["mensaje"]
    r = c.post(
        f"{url_dia}/cobros",
        json={
            **tarjeta,
            "posnet_id": posnet,
            "lineas": [{"concepto_id": sellado, "importe": "500"}],
        },
        headers=teso,
    )
    assert r.status_code == 422 and "ramo" in r.json()["mensaje"]
    r = c.post(f"{url_dia}/cobros", json={**tarjeta, "posnet_id": posnet}, headers=teso)
    assert r.status_code == 201, r.text
    con_tarjeta = r.json()
    dia_txt = HOY.isoformat()
    t = c.get(f"{BAN}/tarjetas?desde={dia_txt}&hasta={dia_txt}", headers=teso)
    assert t.status_code == 200, t.text
    cobros_t = [x for x in t.json()["cobros"] if con_tarjeta["recibo"] in x["detalle"]]
    assert len(cobros_t) == 1
    assert cobros_t[0]["importe"] == "6600.00" and cobros_t[0]["ramo"] == "inmuebles"
    # No se anula desde Tarjetas: se anula el recibo.
    r = c.post(
        f"{BAN}/tarjetas/cobros/{cobros_t[0]['id']}/anular",
        json={"motivo": "PRUEBA-no corresponde anular desde acá"},
        headers=teso,
    )
    assert r.status_code == 422, r.text

    # Transferencia: pide la cuenta del municipio.
    transf = {
        "medio": "transferencia",
        "contribuyente": "PRUEBA-Vecino Ficticio",
        "transferencia_referencia": "OP-555",
        "lineas": [{"concepto_id": sellado, "importe": "500"}],
    }
    r = c.post(f"{url_dia}/cobros", json=transf, headers=teso)
    assert r.status_code == 422 and "cuenta" in r.json()["mensaje"]
    r = c.post(
        f"{url_dia}/cobros", json={**transf, "transferencia_cuenta_id": cuenta}, headers=teso
    )
    assert r.status_code == 201, r.text

    j = c.get(url_dia, headers=_de("conta")).json()
    assert j["arqueo"]["cobrado_efectivo"] == "41250.00"  # solo el efectivo va al arqueo
    assert j["cobrado_tarjeta"] == "6600.00" and j["cobrado_transferencia"] == "500.00"
    assert j["cobrado_total"] == "48350.00"
    por_recibo = {x["recibo"]: x for x in j["cobros"]}
    assert por_recibo[efectivo["recibo"]]["contribuyente"] == "PRUEBA-Vecino Ficticio"
    assert [x["boleta"] for x in por_recibo[efectivo["recibo"]]["lineas"]] == [
        "9900101",
        "9900102",
    ]
    assert "Boleta n.º 9900101" in por_recibo[efectivo["recibo"]]["lineas"][0]["detalle"]
    detalle_t = por_recibo[con_tarjeta["recibo"]]["medio_detalle"]
    assert "Visa débito" in detalle_t and "cupón 123" in detalle_t and "Clover" in detalle_t

    # Anular el recibo con tarjeta: anula su cobro en Tarjetas y libera la boleta.
    r = c.post(
        f"{url_dia}/cobros/{con_tarjeta['id']}/anular",
        json={"motivo": "PRUEBA-El posnet rechazó la operación"},
        headers=teso,
    )
    assert r.status_code == 200, r.text
    t = c.get(f"{BAN}/tarjetas?desde={dia_txt}&hasta={dia_txt}", headers=teso).json()
    anulados = [x for x in t["cobros"] if con_tarjeta["recibo"] in x["detalle"]]
    assert anulados and all(x["anulado"] and x["de_caja"] for x in anulados)
    r = c.post(f"{CAJA}/boletas/leer", json={"codigo": b3}, headers=teso)
    assert r.json()["recibo_anterior"] is None
