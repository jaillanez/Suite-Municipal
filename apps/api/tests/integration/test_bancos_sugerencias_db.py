"""«Dame sugerencias»: qué falta para cerrar una conciliación, contra PostgreSQL."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import (  # noqa: F401
    BAN,
    HOY,
    _cuenta,
    _de,
    _integrantes,
    cliente,
)


def test_sugerencias(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    _integrantes()
    t = _de("tesoreria")
    cta = _cuenta(c, "PRUEBA-Banco Sugerencias", "999-2")
    fin = HOY.replace(day=1) - timedelta(days=1)
    ini = fin.replace(day=1)
    dia = ini + timedelta(days=9)
    libro = {"fecha_inicio": ini.isoformat(), "saldo_inicial": "100"}
    assert c.put(f"{BAN}/cuentas/{cta}/libro", json=libro, headers=t).status_code == 204
    for tipo, importe, concepto in (
        # Dos iguales que el banco pagó en un solo importe, con otro.
        ("transferencia_recibida", "1264940", "PRUEBA COBRO"),
        ("transferencia_recibida", "1264940", "PRUEBA COBRO"),
        ("transferencia_recibida", "888292", "PRUEBA OTRO COBRO"),
        ("debito_bancario", "5000000,85", "PRUEBA HABERES"),
        ("transferencia_recibida", "777,10", "PRUEBA PAR"),
        # Con tantos cerca, «Conciliar automáticamente» no busca el grupo.
        *(("transferencia_recibida", "0,03", f"PRUEBA CHICO {i}") for i in range(26)),
    ):
        r = c.post(
            f"{BAN}/cuentas/{cta}/movimientos",
            json={
                "tipo": tipo,
                "fecha": dia.isoformat(),
                "importe": importe,
                "concepto": concepto,
            },
            headers=t,
        )
        assert r.status_code == 201, r.text
    r = c.post(
        f"{BAN}/conciliaciones",
        json={
            "cuenta_id": cta,
            "desde": ini.isoformat(),
            "hasta": fin.isoformat(),
            "saldo_inicial": "150",
            "saldo_final": "-1610901,75",
        },
        headers=t,
    )
    assert r.status_code == 201, r.text
    url = f"{BAN}/conciliaciones/{r.json()['id']}"
    filas = [
        ("PRUEBA CR INTERBANKING", "3418172"),
        ("PRUEBA PAGO AUT", "-5030000,85"),
        ("PRUEBA CREDITO PAR", "777,10"),
        ("PRUEBA DEBITO SUELTO 123", "-10"),
        ("PRUEBA DEBITO SUELTO 456", "-20"),
        ("PRUEBA CREDITO SUELTO", "30"),
    ]
    texto = "\n".join(["Fecha;Concepto;Importe", *(f"{dia:%d/%m/%Y};{x};{i}" for x, i in filas)])
    r = c.post(f"{url}/importar", json={"texto": texto}, headers=t)
    assert r.status_code == 200, r.text

    antes = c.get(url, headers=t).json()
    r = c.get(f"{url}/sugerencias", headers=t)
    assert r.status_code == 200, r.text
    s = r.json()
    assert (s["sueltos"], s["listo"], s["opera"]) == (6, False, True)
    assert s["diferencia"] == antes["resumen"]["diferencia"]
    # El par exacto lo resuelve el automático y no se repite en los otros pasos.
    assert s["automatico"] == 1
    (g,) = s["grupos"]
    assert [x["importe"] for x in g["renglones"]] == ["3418172.00"]
    assert sorted(m["importe"] for m in g["movimientos"]) == [
        "1264940.00",
        "1264940.00",
        "888292.00",
    ]
    # Los dos iguales están en el banco: avisa que no se marquen.
    (igual,) = s["iguales"]
    assert (igual["movimiento"]["importe"], igual["marcar"]) == ("1264940.00", False)
    (falta,) = s["faltantes"]
    assert falta["diferencia"] == "-30000.00"
    assert {x["buscar"]: (x["cantidad"], x["importe"]) for x in s["resto"]} == {
        "PRUEBA CREDITO SUELTO": (1, "30.00"),
        "PRUEBA DEBITO SUELTO": (2, "-30.00"),
    }
    assert (s["comienzo_libro"], s["comienzo_banco"]) == ("100.00", "150.00")
    # Mirar no concilia nada.
    assert c.get(url, headers=t).json() == antes

    # Lo sugerido se concilia con la acción de siempre y deja de aparecer.
    r = c.post(
        f"{url}/grupos",
        json={
            "renglones": [x["id"] for x in g["renglones"]],
            "movimientos": [m["id"] for m in g["movimientos"]],
        },
        headers=t,
    )
    assert r.status_code in (200, 201, 204), r.text
    s = c.get(f"{url}/sugerencias", headers=t).json()
    assert (s["sueltos"], s["grupos"], s["iguales"]) == (5, [], [])

    # Quien no ve Bancos tampoco ve las sugerencias.
    assert c.get(f"{url}/sugerencias", headers=_de("compras")).status_code == 403
