"""Cobros armados con depósitos de varios períodos, anulaciones y cobros cargados dos veces."""

from __future__ import annotations

import base64
from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import (  # noqa: F401
    BAN,
    HOY,
    _cuenta,
    _de,
    _integrantes,
    _sql,
    cliente,
)
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_bancos_resumen_pdf import _hoja, _mov, _pdf


def _corta(d: date) -> str:
    return d.strftime("%d/%m/%y")


def test_cobros_armados(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    r = c.post(
        f"{BAN}/canales",
        json={
            "nombre": "PRUEBA-Partes",
            "frases_credito": "PRUEBA CR PARTES",
            "frases_comision": "PRUEBA COM PARTES",
            "frases_libro": "PRUEBA LIBRO PARTES",
            "acredita": "bruto",
            "tasas_comision": "1,15; 2,15",
        },
        headers=t,
    )
    assert r.status_code == 201, r.text
    cta = _cuenta(c, "PRUEBA-Banco Partes", "999-1")
    fin2 = HOY.replace(day=1) - timedelta(days=1)
    ini2 = fin2.replace(day=1)
    fin1 = ini2 - timedelta(days=1)
    ini1 = fin1.replace(day=1)
    antes = ini1 - timedelta(days=1)
    # El libro arranca sin los dos depósitos del mes anterior, que el banco ya tenía.
    libro = {"fecha_inicio": ini1.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    credito1 = ini1 + timedelta(days=8)
    debito2 = ini1 + timedelta(days=19)
    credito2 = debito2 + timedelta(days=26)
    assert credito2 > fin1
    movs = [
        ("transferencia_recibida", 11, "1944461,20", "PRUEBA LIBRO PARTES", "196"),
        ("transferencia_recibida", 11, "1944461,20", "PRUEBA LIBRO PARTES", "197"),
        ("debito_bancario", 11, "123886,36", "Transferencia · PRUEBA UNO · Exp. 99992025", "247"),
        ("debito_bancario", 11, "123886,36", "Transferencia · PRUEBA DOS · Exp. 99992025", "248"),
        ("credito_bancario", 12, "123886,36", "Anul.Transferencia · Exp. 99992025", "247"),
    ]
    for tipo, dia, importe, concepto, comp in movs:
        r = c.post(
            f"{BAN}/cuentas/{cta}/movimientos",
            json={
                "tipo": tipo,
                "fecha": (ini1 + timedelta(days=dia)).isoformat(),
                "importe": importe,
                "concepto": concepto,
                "comprobante": comp,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
    r = c.post(
        f"{BAN}/cuentas/{cta}/movimientos",
        json={
            "tipo": "transferencia_recibida",
            "fecha": (credito2 + timedelta(days=1)).isoformat(),
            "importe": "1500,75",
            "concepto": "PRUEBA LIBRO PARTES",
        },
        headers=t,
    )
    assert r.status_code == 201, r.text
    _sql([("UPDATE bancos.movimiento SET origen = 'importado' WHERE cuenta_id = :c", {"c": cta})])

    def crear(desde: date, hasta: date, inicial: str, final: str, filas: list[str]) -> str:
        r = c.post(
            f"{BAN}/conciliaciones",
            json={
                "cuenta_id": cta,
                "desde": desde.isoformat(),
                "hasta": hasta.isoformat(),
                "saldo_inicial": inicial,
                "saldo_final": final,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
        url = f"{BAN}/conciliaciones/{r.json()['id']}"
        texto = "\n".join(["Fecha;Concepto;Comprobante;Importe", *filas])
        r = c.post(f"{url}/importar", json={"texto": texto}, headers=t)
        assert r.status_code == 200, r.text
        return url

    def f(d: date) -> str:
        return d.strftime("%d/%m/%Y")

    uno = crear(
        ini1,
        fin1,
        "1393229,79",
        "1821575,40",
        [
            f"{f(credito1)};PRUEBA CR PARTES;11;551231,47",
            f"{f(ini1 + timedelta(days=11))};PRUEBA PAGO DOS;248;-123886,36",
            f"{f(debito2)};PRUEBA CR PARTES;12;1000,50",
        ],
    )
    dos = crear(
        ini2, fin2, "1821575,40", "1822075,65", [f"{f(credito2)};PRUEBA CR PARTES;13;500,25"]
    )

    def ver(url: str) -> dict:  # type: ignore[type-arg]
        r = c.get(f"{url}/armados", headers=t)
        assert r.status_code == 200, r.text
        return r.json()

    # Sin el extracto anterior solo se arma el que cruza de un mes al otro, y se ve en los dos.
    x = ver(uno)
    assert [p["cobro"]["importe"] for p in x["propuestas"]] == ["1500.75"]
    assert ver(dos)["propuestas"] == x["propuestas"]
    assert [p["desde"] for p in x["propuestas"][0]["partes"]] == [
        ini1.isoformat(),
        ini2.isoformat(),
    ]
    assert x["pide_anterior"] and x["depositos_anteriores"] == 0
    assert x["antes_del_libro"] == "-1393229.79"
    assert [r["otro"]["comprobante"] for r in x["repetidos"]] == ["196"]

    # El extracto anterior: toma solo los depósitos, y dos veces no duplica.
    dia = credito1 - timedelta(days=28)
    hoja = _hoja(
        1,
        _corta(antes.replace(day=1)),
        _corta(antes),
        [
            f"{'':15}SALDO DEL PERIODO ANTERIOR{'':>60}0,00",
            _mov(
                _corta(dia), "PRUEBA CR PARTES NRO.0000000001", "", "1.372.347,99", "1.372.347,99"
            ),
            _mov(_corta(dia), "PRUEBA CR PARTES NRO.0000000002", "", "20.881,80", "1.393.229,79"),
            _mov(_corta(dia), "CR POR DEBIN NRO.0000000003", "", "10,00", "1.393.239,79"),
            _mov(_corta(dia), "PRUEBA DEBITO NRO.0000000004", "10,00", "", "1.393.229,79"),
            "   >>> SALDO AL CIERRE DE CUENTA CORRIENTE: 999/1-018" + f"{'':>50}1.393.229,79",
        ],
    )
    pdf = {"pdf": base64.b64encode(_pdf(hoja)).decode()}
    assert c.post(f"{uno}/depositos-anteriores", json=pdf, headers=_de("conta")).status_code == 403
    r = c.post(f"{uno}/depositos-anteriores", json=pdf, headers=t)
    assert r.status_code == 200 and r.json() == {"nuevos": 2, "repetidos": 0}, r.text
    assert c.post(f"{uno}/depositos-anteriores", json=pdf, headers=t).json()["repetidos"] == 2

    x = ver(uno)
    grande = next(p for p in x["propuestas"] if p["cobro"]["importe"] == "1944461.20")
    assert grande["cobro"]["comprobante"] == "196" and grande["diferencia"] == "-0.06"
    assert [p["importe"] for p in grande["partes"]] == ["1372347.99", "20881.80", "551231.47"]
    assert [p["desde"] for p in grande["partes"]] == [None, None, ini1.isoformat()]

    # Registrar en el libro un depósito que ya está dentro de un cobro: avisa.
    detalle = c.get(uno, headers=t).json()
    ren = {r["comprobante"]: r["id"] for r in detalle["renglones"]}
    cuerpo = {"tipo": "transferencia_recibida"}
    r = c.post(f"{uno}/renglones/{ren['11']}/registrar", json=cuerpo, headers=t)
    assert r.status_code == 422 and "lo duplicaría" in r.json()["mensaje"], r.text

    # El automático concilia el pago con su anulación, y el otro igual con el banco.
    r = c.post(f"{uno}/automatico", headers=t)
    assert r.status_code == 200, r.text
    assert r.json()["anulaciones"] == 1 and r.json()["pares"] == 1, r.text
    x = ver(uno)
    (anulada,) = x["apartados"]
    assert anulada["especie"] == "anulacion"
    assert [m["comprobante"] for m in anulada["movimientos"]] == ["247", "247"]
    assert c.post(f"{uno}/automatico", headers=t).json()["anulaciones"] == 0

    # Se concilian los dos cobros y se marca el repetido: los dos períodos cierran justo.
    cobros = {"cobros": [p["cobro"]["id"] for p in x["propuestas"]]}
    assert len(cobros["cobros"]) == 2
    assert c.post(f"{uno}/armados", json=cobros, headers=_de("conta")).status_code == 403
    r = c.post(f"{uno}/armados", json=cobros, headers=t)
    assert r.status_code == 200 and r.json()["cantidad"] == 2, r.text
    assert c.post(f"{uno}/armados", json=cobros, headers=t).status_code == 422
    (rep,) = ver(uno)["repetidos"]
    r = c.post(f"{uno}/repetidos", json={"movimiento": rep["movimiento_id"]}, headers=t)
    assert r.status_code == 204, r.text
    x = ver(uno)
    assert x["propuestas"] == [] and x["repetidos"] == [] and not x["pide_anterior"]
    assert x["antes_del_libro"] == "0.00"  # eran los dos depósitos del mes anterior
    for url in (uno, dos):
        d = c.get(url, headers=t).json()
        assert d["pendientes"] == [] and all(r["grupo_id"] for r in d["renglones"])
        assert d["resumen"]["concilia"], d["resumen"]
    assert all(r["en_un_cobro"] for r in c.get(dos, headers=t).json()["renglones"])

    # En Diferencias está solo el repetido; la contrapartida lo saca y la cuenta sigue cerrando.
    def lista() -> dict:  # type: ignore[type-arg]
        return c.get(f"{BAN}/diferencias?cuenta={cta}", headers=t).json()

    (dif,) = lista()["pendientes"]
    assert (dif["clase"], dif["importe"]) == ("repetido", "1944461.20")
    assert "comprobante 196" in dif["nota"]
    pasar = {"diferencias": [dif["id"]], "juntas": True, "fecha": fin2.isoformat()}
    r = c.post(f"{BAN}/diferencias/al-libro", json=pasar, headers=t)
    assert r.status_code == 422, r.text  # el libro viene del sistema anterior: hay que confirmar
    r = c.post(f"{BAN}/diferencias/al-libro", json={**pasar, "ya_revisado": True}, headers=t)
    assert r.status_code == 200, r.text
    x = lista()
    assert x["pendientes"] == []
    assert x["revisadas"][0]["libro"][0]["importe"] == "-1944461.20"
    assert "Contrapartida por carga repetida" in x["revisadas"][0]["libro"][0]["concepto"]
    for url in (uno, dos):
        assert c.get(url, headers=t).json()["resumen"]["concilia"]

    # Deshacer: el repetido, recién cuando se deshace la contrapartida; el cobro, en los dos meses.
    grupos = {(a["especie"], a["movimientos"][0]["importe"]): a for a in ver(uno)["apartados"]}
    repetido = grupos[("repetido", "1944461.20")]
    assert repetido["revisado"] and not repetido["deshacible"]
    ruta = f"{uno}/apartados/{repetido['grupo_id']}/deshacer"
    assert c.post(ruta, headers=t).status_code == 422
    rev = x["revisadas"][0]["id"]
    assert c.post(f"{BAN}/diferencias/revisiones/{rev}/deshacer", headers=t).status_code == 204
    assert c.post(ruta, headers=t).status_code == 204
    assert c.post(ruta, headers=t).status_code == 404
    r = c.post(f"{uno}/renglones/{ren['12']}/desvincular", headers=t)
    assert r.status_code == 200, r.text
    assert c.get(dos, headers=t).json()["renglones"][0]["grupo_id"] is None
    assert [p["cobro"]["importe"] for p in ver(dos)["propuestas"]] == ["1500.75"]
    ruta = f"{uno}/apartados/{grupos[('anulacion', '123886.36')]['grupo_id']}/deshacer"
    assert c.post(ruta, headers=t).status_code == 204
    assert c.post(f"{uno}/automatico", headers=t).json()["anulaciones"] == 1

    # Con un período cerrado, el cobro que tiene una parte ahí ya no se deshace.
    pend = [p["cobro"]["id"] for p in ver(uno)["propuestas"]]
    assert c.post(f"{uno}/armados", json={"cobros": pend}, headers=t).status_code == 200
    (rep,) = ver(uno)["repetidos"]
    r = c.post(f"{uno}/repetidos", json={"movimiento": rep["movimiento_id"]}, headers=t)
    assert r.status_code == 204, r.text
    r = c.post(f"{uno}/cerrar", headers=t)
    assert r.status_code == 200, r.text
    id_ren = c.get(dos, headers=t).json()["renglones"][0]["id"]
    r = c.post(f"{dos}/renglones/{id_ren}/desvincular", headers=t)
    assert r.status_code == 422 and "cerrada" in r.json()["mensaje"], r.text
    assert c.post(f"{dos}/cerrar", headers=t).status_code == 200


def test_conciliar_con_planilla(cliente: TestClient) -> None:  # noqa: F811
    """Una planilla con un cobro en dos meses y otro con comisión, los dos con parte en el mes
    siguiente al del libro o al revés: se revisa sin guardar y se concilia lo elegido."""
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    for nombre, extra in (
        (
            "PARTES",
            {
                "acredita": "bruto",
                "tasas_comision": "1,15; 2,15",
                "frases_comision": "PRUEBA COM PARTES",
            },
        ),
        ("NETO", {"acredita": "neto", "porcentaje": "3,5695"}),
    ):
        r = c.post(
            f"{BAN}/canales",
            json={
                "nombre": f"PRUEBA-{nombre}",
                "frases_credito": f"PRUEBA CR {nombre}",
                "frases_libro": f"PRUEBA LIBRO {nombre}",
                **extra,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
    cta = _cuenta(c, "PRUEBA-Banco Planilla", "999-1")
    fin2 = HOY.replace(day=1) - timedelta(days=1)
    ini2 = fin2.replace(day=1)
    fin1 = ini2 - timedelta(days=1)
    ini1 = fin1.replace(day=1)
    libro = {"fecha_inicio": ini1.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    dia1, dia2 = ini1 + timedelta(days=4), ini2 + timedelta(days=2)
    for fecha, importe, concepto in (
        (dia2, "1500,75", "PRUEBA LIBRO PARTES"),
        (fin1, "7200", "PRUEBA LIBRO NETO"),
    ):
        r = c.post(
            f"{BAN}/cuentas/{cta}/movimientos",
            json={
                "tipo": "transferencia_recibida",
                "fecha": fecha.isoformat(),
                "importe": importe,
                "concepto": concepto,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
    urls = []
    for desde, hasta, inicial, final, filas in (
        (ini1, fin1, "0", "1000,50", [(dia1, "PRUEBA CR PARTES", "1000,50")]),
        (
            ini2,
            fin2,
            "1000,50",
            "8443,75",
            [(dia2, "PRUEBA CR PARTES", "500,25"), (dia2, "PRUEBA CR NETO", "6943,00")],
        ),
    ):
        r = c.post(
            f"{BAN}/conciliaciones",
            json={
                "cuenta_id": cta,
                "desde": desde.isoformat(),
                "hasta": hasta.isoformat(),
                "saldo_inicial": inicial,
                "saldo_final": final,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
        url = f"{BAN}/conciliaciones/{r.json()['id']}"
        texto = "\n".join(
            ["Fecha;Concepto;Importe", *(f"{f:%d/%m/%Y};{x};{i}" for f, x, i in filas)]
        )
        r = c.post(f"{url}/importar", json={"texto": texto}, headers=t)
        assert r.status_code == 200, r.text
        urls.append(url)
    uno, dos = urls

    def planilla(*filas: list[object]) -> dict[str, str]:
        return {"xlsx": base64.b64encode(_xlsx(list(filas))).decode()}

    def serie(d: date) -> int:
        return (d - date(1899, 12, 30)).days

    partes = planilla(
        ["contable", "extracto"],
        [serie(dia2), serie(dia1), 1000.5],
        [serie(dia2), serie(dia2), 500.25],
    )
    neto = planilla(["parte", "contable", "extracto"], [serie(fin1), 7200, 6943, serie(dia2)])

    # Solo Tesorería; y lo que no es una planilla de cobros se explica.
    assert c.post(f"{uno}/planilla", json=partes, headers=_de("conta")).status_code == 403
    r = c.post(f"{uno}/planilla", json=planilla(["cualquier", "cosa"]), headers=t)
    assert r.status_code == 422 and "No se reconocen" in r.json()["mensaje"], r.text

    r = c.post(f"{uno}/planilla", json=partes, headers=t)
    assert r.status_code == 200, r.text
    (p,) = r.json()["propuestos"]
    assert [x["importe"] for x in p["partes"]] == ["1000.50", "500.25"]
    assert (p["diferencia"], p["es_comision"], r.json()["avisos"]) == ("0.00", False, [])
    r = c.post(f"{uno}/planilla", json=neto, headers=t)
    (n,) = r.json()["propuestos"]
    assert (n["diferencia"], n["es_comision"], n["cobro"]["fecha"]) == (
        "257.00",
        True,
        fin1.isoformat(),
    )
    # Revisar no guarda nada.
    for url in urls:
        assert all(x["grupo_id"] is None for x in c.get(url, headers=t).json()["renglones"])

    ruta = f"{uno}/planilla/conciliar"
    si = {"cobros": [p["cobro"]["id"]]}
    assert c.post(ruta, json={**partes, **si}, headers=_de("conta")).status_code == 403
    assert c.post(ruta, json={**partes, "cobros": []}, headers=t).status_code == 422
    # Un cobro que no está en esa planilla no se concilia.
    assert c.post(ruta, json={**neto, **si}, headers=t).status_code == 422
    r = c.post(ruta, json={**partes, **si}, headers=t)
    assert r.status_code == 200 and r.json() == {"cantidad": 1}, r.text
    # El de la comisión, desde el mes del libro aunque el depósito esté en el siguiente.
    r = c.post(ruta, json={**neto, "cobros": [n["cobro"]["id"]]}, headers=t)
    assert r.status_code == 200, r.text
    r = c.post(ruta, json={**neto, "cobros": [n["cobro"]["id"]]}, headers=t)
    assert r.status_code == 422 and "volvé a revisar" in r.json()["mensaje"], r.text
    assert c.post(f"{dos}/planilla", json=neto, headers=t).json()["ya_conciliados"] == 1

    d1, d2 = (c.get(url, headers=t).json() for url in urls)
    assert all(x["grupo_id"] for d in (d1, d2) for x in d["renglones"])
    assert d1["resumen"]["concilia"] and d2["resumen"]["concilia"], (d1["resumen"], d2["resumen"])
    (con_comision,) = [x for x in d2["renglones"] if x["es_comision"]]
    assert con_comision["diferencia_del_grupo"] == "257.00"
    # No se agregó ningún movimiento al libro.
    r = c.get(f"{BAN}/cuentas/{cta}/libro?desde={ini1}&hasta={fin2}", headers=t)
    assert len(r.json()["movimientos"]) == 2, r.text
