"""Resumen del circuito del expediente (pantalla nueva del expediente) contra PostgreSQL real.

Usa los mismos datos de prueba que `test_gasto_db` y `test_tesoreria_db` (oficina «PRBA»,
integrantes `@prueba.test`, expedientes «ZZZ», proveedor «PRUEBA-Gasto …»). Todo se borra al
terminar.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import (
    ANIO,
    API,
    EXP,
    PARTIDA,
    _admin,
    _de,
    _forma,
    _mesa,
    _pedido_adjudicado,
    cliente,  # noqa: F401 (fixture)
)
from tests.integration.test_tesoreria_db import _comprometido

ASI = "/api/v1/asistente"


def _circuito(c: TestClient, exp_id: str, quien: dict[str, str]) -> dict[str, Any]:
    r = c.get(f"{ASI}/expedientes/{exp_id}/circuito", headers=quien)
    assert r.status_code == 200, r.text
    return r.json()


def _estados(d: dict[str, Any]) -> dict[str, str]:
    return {e["clave"]: e["estado"] for e in d["etapas"]}


def test_circuito_de_compra_y_proximo_paso(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    # Expediente con compromiso de gastos, en Contaduría: falta la orden de pago.
    exp_id, _ = _comprometido(c)
    d = _circuito(c, exp_id, _de("conta"))
    estados = _estados(d)
    assert estados["compromiso"] == "hecha" and estados["orden"] == "actual"
    assert estados["pago"] == "pendiente"
    assert d["proximo"]["texto"] == "Falta la orden de pago"
    assert d["proximo"]["destino"] == "pedido" and d["proximo"]["te_toca"] is True
    assert d["compra"]["importe_adjudicado"] == "50000.00"
    assert d["compra"]["preventiva"] and d["compra"]["decreto"] == f"n.º 999462/{ANIO}"
    assert d["compra"]["orden_pago"] is None

    # Otro expediente, recién adjudicado y en Contaduría: falta la preventiva.
    exp2, pedido = _pedido_adjudicado(c, 99972)
    d = _circuito(c, exp2, _de("conta"))
    estados = _estados(d)
    assert estados["pedido"] == "hecha" and estados["cotizacion"] == "hecha"
    assert estados["preventiva"] == "actual" and estados["decreto"] == "pendiente"
    assert d["proximo"]["texto"] == "Falta la imputación preventiva"
    assert d["proximo"]["te_toca"] is True and d["proximo"]["pase_sugerido"] is None
    assert d["dias_en_oficina"] == 0

    # El administrador lo ve, pero no le toca actuar.
    assert _circuito(c, exp2, _admin())["proximo"]["te_toca"] is False
    # Auditoría todavía no lo tuvo: no lo ve.
    r = c.get(f"{ASI}/expedientes/{exp2}/circuito", headers=_de("auditor"))
    assert r.status_code == 404, r.text

    # Con la preventiva emitida sigue en Contaduría: hay que darle pase a Hacienda.
    r = c.post(
        f"{API}/pedidos/{pedido}/preventiva",
        json={
            "forma_id": _forma(c),
            "lineas": [{"partida": PARTIDA, "importe": "50000"}],
            "fojas": 1,
        },
        headers=_de("conta"),
    )
    assert r.status_code == 200, r.text
    d = _circuito(c, exp2, _de("conta"))
    assert d["proximo"]["texto"] == "Falta la factibilidad financiera: hay que darle pase"
    assert d["proximo"]["pase_sugerido"] == "SHAC" and d["proximo"]["destino"] == "expediente"

    # En pase sin recibir: lo primero es que Hacienda lo reciba.
    r = c.post(
        f"{EXP}/{exp2}/pases",
        json={"hacia_oficina": "SHAC", "texto": "PRUEBA-Pase.", "fojas": 1},
        headers=_de("conta"),
    )
    assert r.status_code == 201, r.text
    d = _circuito(c, exp2, _de("hacienda"))
    assert d["proximo"]["oficina"] == "SHAC" and d["proximo"]["te_toca"] is True
    assert d["proximo"]["texto"] == "Falta que la oficina de destino reciba el expediente"
    assert _circuito(c, exp2, _de("conta"))["proximo"]["te_toca"] is False

    # Un expediente que no es compra: sin etapas.
    r = c.post(
        EXP,
        json={
            "numero": 99973,
            "letra": "ZZZ",
            "anio": ANIO,
            "asunto": "PRUEBA-Nota sin compra",
            "fecha_caratula": f"{ANIO}-01-02",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    d = _circuito(c, r.json()["id"], _de("pide"))
    assert d["compra"] is None and d["etapas"] == []
    assert d["proximo"]["texto"] == "Agregar una actuación, dar pase o archivar"
    assert d["proximo"]["te_toca"] is True
