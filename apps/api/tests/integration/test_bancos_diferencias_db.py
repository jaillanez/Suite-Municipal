"""Lista de diferencias para revisar, de punta a punta contra la base."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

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

DIF = f"{BAN}/diferencias"


def test_diferencias(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    ids = {}
    for nombre, acredita in (("Bruto", "bruto"), ("Neto", "neto")):
        r = c.post(
            f"{BAN}/canales",
            json={
                "nombre": f"PRUEBA-Dif {nombre}",
                "frases_credito": f"PRUEBA CR DIF {nombre.upper()}",
                "frases_libro": f"PRUEBA LIBRO DIF {nombre.upper()}",
                "acredita": acredita,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
        ids[nombre] = r.json()["id"]
    cta = _cuenta(c, "PRUEBA-Banco Diferencias", "999-8")
    fin = HOY.replace(day=1) - timedelta(days=1)
    inicio = fin.replace(day=1)
    dia = fin.replace(day=10)
    libro = {"fecha_inicio": inicio.isoformat(), "saldo_inicial": "0"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    for importe, concepto, corrido in (
        ("4399670,66", "PRUEBA LIBRO DIF BRUTO uno", 1),
        ("1000", "PRUEBA LIBRO DIF BRUTO dos", 1),
        ("500", "PRUEBA LIBRO DIF NETO uno", 1),
        ("600", "PRUEBA LIBRO DIF NETO dos", 2),
    ):
        mov = {
            "tipo": "transferencia_recibida",
            "fecha": (dia + timedelta(days=corrido)).isoformat(),
            "importe": importe,
            "concepto": concepto,
        }
        assert c.post(f"{BAN}/cuentas/{cta}/movimientos", json=mov, headers=t).status_code == 201
    # Banco: 4.384.370,66 + 1.100 + 480 + 570 + un crédito suelto de 15.000 = 4.401.520,66
    ext = {
        "cuenta_id": cta,
        "desde": inicio.isoformat(),
        "hasta": fin.isoformat(),
        "saldo_inicial": "0",
        "saldo_final": "4401520,66",
    }
    r = c.post(f"{BAN}/conciliaciones", json=ext, headers=t)
    assert r.status_code == 201, r.text
    id_ext = r.json()["id"]
    url = f"{BAN}/conciliaciones/{id_ext}"
    f = dia.strftime("%d/%m/%Y")
    filas = [
        "Fecha;Concepto;Comprobante;Importe",
        f"{f};PRUEBA CR DIF BRUTO;1;4384370,66",
        f"{f};PRUEBA CR DIF BRUTO;2;1100,00",
        f"{f};PRUEBA CR DIF NETO;3;480,00",
        f"{f};PRUEBA CR DIF NETO;4;570,00",
        f"{f};PRUEBA ACREDITACION SUELTA;5;15000,00",
    ]
    r = c.post(f"{url}/importar", json={"texto": "\n".join(filas)}, headers=t)
    assert r.status_code == 200, r.text

    def resumen() -> dict[str, str]:
        res = c.get(url, headers=t).json()["resumen"]
        # Pase lo que pase con las diferencias, la cuenta tiene que seguir cerrando salvo por lo
        # que sigue suelto en el banco.
        return res

    d = c.get(url, headers=t).json()
    ren = {x["comprobante"]: x["id"] for x in d["renglones"]}
    mov_ = {m["concepto"]: m["id"] for m in d["pendientes"]}

    def elegir(canal: str, comp: str, concepto: str, **mas: object) -> None:
        r = c.post(
            f"{url}/canales/{ids[canal]}/elegidos",
            json={
                "renglones": [ren[comp]],
                "movimientos": [mov_[f"PRUEBA LIBRO DIF {concepto}"]],
                **mas,
            },
            headers=t,
        )
        assert r.status_code == 200, r.text

    elegir("Bruto", "1", "BRUTO uno", nota="Revisar con la liquidación")
    elegir("Bruto", "2", "BRUTO dos")
    elegir("Neto", "3", "NETO uno", es_comision=True)
    elegir("Neto", "4", "NETO dos")
    assert resumen()["diferencias_canal"] == "15250.00"
    assert resumen()["diferencia"] == "15000.00"  # lo suelto del banco

    def lista(filtro: str = "") -> dict[str, object]:
        r = c.get(f"{DIF}?cuenta={cta}{filtro}", headers=t)
        assert r.status_code == 200, r.text
        return r.json()

    def por() -> dict[str, dict]:  # type: ignore[type-arg]
        return {x["importe"]: x for x in lista()["pendientes"]}  # type: ignore[attr-defined]

    x = por()
    assert set(x) == {"15300.00", "-100.00", "20.00", "30.00"}
    quince = x["15300.00"]
    assert quince["clase"] == "revisar" and not quince["puede_ser_comision"]
    assert quince["nota"] == "Revisar con la liquidación"
    assert [i["importe"] for i in quince["banco"]] == ["4384370.66"]
    assert [i["importe"] for i in quince["libro"]] == ["4399670.66"]
    assert x["20.00"]["clase"] == "comision" and x["30.00"]["puede_ser_comision"]
    assert lista()["total"] == "15250.00"
    assert len(lista("&clase=comision")["pendientes"]) == 1  # type: ignore[arg-type]
    assert lista(f"&hasta={dia.isoformat()}")["pendientes"] == []
    r = c.get(f"{BAN}/diferencias.csv?cuenta={cta}", headers=t)
    assert r.status_code == 200 and ";-100,00;" in r.text and "4384370,66" in r.text, r.text

    # Quién puede: Contaduría mira, no revisa.
    assert c.get(DIF, headers=_de("conta")).json()["opera"] is False
    marcada = {"diferencias": [quince["id"]]}
    for ruta, cuerpo in (
        ("candidatos", marcada),
        ("conciliar", marcada),
        ("al-libro", marcada | {"juntas": True}),
        ("destino", marcada | {"es_comision": False}),
    ):
        r = c.post(f"{DIF}/{ruta}", json=cuerpo, headers=_de("conta"))
        assert r.status_code == 403, (ruta, r.text)

    # Destino: Plus Pago (bruto) no puede ser comisión; la otra sí.
    r = c.post(f"{DIF}/destino", json=marcada | {"es_comision": True}, headers=t)
    assert r.status_code == 422, r.text
    treinta = {"diferencias": [x["30.00"]["id"]]}
    r = c.post(f"{DIF}/destino", json=treinta | {"es_comision": True}, headers=t)
    assert r.status_code == 200, r.text
    com = f"{BAN}/comisiones?anio={fin.year}&mes={fin.month}"

    def comisiones() -> str:
        canales = c.get(com, headers=t).json()["canales"]
        return next(k["total"] for k in canales if k["canal"] == "PRUEBA-Dif Neto")

    assert comisiones() == "50.00"

    # Conciliar con lo suelto del banco: quedan 300 de resto.
    r = c.post(f"{DIF}/candidatos", json=marcada, headers=t)
    assert r.status_code == 200, r.text
    assert [(k["es_banco"], k["resto"]) for k in r.json()["candidatos"]] == [(True, "300.00")]
    assert r.json()["libro_anterior"] is False
    r = c.post(f"{DIF}/conciliar", json=marcada | {"renglones": [ren["5"]]}, headers=t)
    assert r.status_code == 200 and r.json()["resto"] == "300.00", r.text
    assert resumen()["diferencia"] == "0.00" and resumen()["concilia"]
    x = por()
    assert set(x) == {"300.00", "-100.00", "20.00", "30.00"} and x["300.00"]["clase"] == "resto"
    r = c.post(f"{DIF}/conciliar", json=marcada | {"renglones": [ren["5"]]}, headers=t)
    assert r.status_code == 422  # ya revisada
    # No se desconcilia lo que ya se revisó, ni desde el origen ni desde la revisión.
    for comp in ("1", "5"):
        r = c.post(f"{url}/renglones/{ren[comp]}/desvincular", headers=t)
        assert r.status_code == 422 and "Diferencias" in r.text, r.text

    # Cruzar entre sí: hacen falta los dos signos.
    dos = {"diferencias": [x["300.00"]["id"], x["20.00"]["id"]]}
    assert c.post(f"{DIF}/conciliar", json=dos, headers=t).status_code == 422
    dos = {"diferencias": [x["300.00"]["id"], x["-100.00"]["id"]]}
    r = c.post(f"{DIF}/conciliar", json=dos, headers=t)
    assert r.status_code == 200 and r.json()["resto"] == "200.00", r.text
    assert resumen()["diferencia"] == "0.00"
    x = por()
    assert set(x) == {"200.00", "20.00", "30.00"}

    # Al libro, por separado: cada una con su fecha; las comisiones no se cuentan dos veces.
    saldo = Decimal(resumen()["saldo_libro"])
    sueltas = {"diferencias": [x["20.00"]["id"], x["30.00"]["id"]], "juntas": False}
    r = c.post(f"{DIF}/al-libro", json=sueltas, headers=t)
    assert r.status_code == 200 and r.json()["revisiones"] == 2, r.text
    assert Decimal(resumen()["saldo_libro"]) == saldo - 50
    assert resumen()["diferencia"] == "0.00" and comisiones() == "50.00"
    hechas = [
        k
        for k in lista()["revisadas"]  # type: ignore[attr-defined]
        if k["como"] == "libro"
    ]
    assert {k["libro"][0]["fecha"] for k in hechas} == {
        (dia + timedelta(days=n)).isoformat() for n in (1, 2)
    }
    for k in hechas:
        r = c.post(f"{DIF}/revisiones/{k['id']}/deshacer", headers=t)
        assert r.status_code == 204, r.text
    assert Decimal(resumen()["saldo_libro"]) == saldo

    # Juntas, con el libro del sistema anterior: hay que confirmar que no está ya cargado.
    _sql(
        [
            (
                "UPDATE bancos.movimiento SET origen = 'importado' WHERE cuenta_id = :c "
                "AND origen = 'manual'",
                {"c": cta},
            )
        ]
    )
    todas = {
        "diferencias": [k["id"] for k in por().values()],
        "juntas": True,
        "fecha": fin.isoformat(),
        "concepto": "PRUEBA ajuste del mes",
    }
    r = c.post(f"{DIF}/al-libro", json=todas, headers=t)
    assert r.status_code == 422 and "sistema anterior" in r.text, r.text
    afuera = todas | {"ya_revisado": True, "fecha": HOY.isoformat()}
    r = c.post(f"{DIF}/al-libro", json=afuera, headers=t)
    assert r.status_code == 422 and "conciliación abierta" in r.text, r.text
    r = c.post(f"{DIF}/al-libro", json=todas | {"ya_revisado": True}, headers=t)
    assert r.status_code == 200 and r.json()["revisiones"] == 1, r.text
    assert Decimal(resumen()["saldo_libro"]) == saldo - 250
    assert por() == {} and resumen()["diferencias_canal"] == "0.00" and resumen()["concilia"]

    # Deshacer va de la última a la primera.
    revisadas = lista()["revisadas"]
    assert [k["como"] for k in revisadas] == ["libro", "cruzada", "conciliada"]  # type: ignore[attr-defined]
    ultima, medio, primera = revisadas  # type: ignore[misc]
    assert c.post(f"{DIF}/revisiones/{primera['id']}/deshacer", headers=t).status_code == 422
    for k in (ultima, medio, primera):
        r = c.post(f"{DIF}/revisiones/{k['id']}/deshacer", headers=t)
        assert r.status_code == 204, r.text
    assert set(por()) == {"15300.00", "-100.00", "20.00", "30.00"}
    assert resumen()["diferencia"] == "15000.00"
    r = c.post(f"{url}/renglones/{ren['1']}/desvincular", headers=t)
    assert r.status_code == 200, r.text

    # Con el período cerrado, lo que quedó suelto en la revisión no se puede deshacer.
    elegir("Bruto", "1", "BRUTO uno")
    quince = por()["15300.00"]
    cuerpo = {"diferencias": [quince["id"]], "renglones": [ren["5"]]}
    assert c.post(f"{DIF}/conciliar", json=cuerpo, headers=t).status_code == 200
    r = c.post(f"{url}/cerrar", headers=t)
    assert r.status_code == 200, r.text
    hecha = lista()["revisadas"][0]  # type: ignore[index]
    assert hecha["deshacible"] is False
    assert c.post(f"{DIF}/revisiones/{hecha['id']}/deshacer", headers=t).status_code == 422
