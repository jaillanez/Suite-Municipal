"""Resumen del circuito del expediente (pantalla nueva del expediente) contra PostgreSQL real.

Usa los mismos datos de prueba que `test_gasto_db` y `test_tesoreria_db` (oficina «PRBA»,
integrantes `@prueba.test`, expedientes «ZZZ», proveedor «PRUEBA-Gasto …»). Todo se borra al
terminar.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from municipal.modules.asistente.api.rutas import proveedor_ia
from municipal.modules.asistente.infrastructure.proveedor_ia import Propuesta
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
    datos: dict[str, Any] = r.json()
    return datos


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
    # Recién caratulado, sin actuaciones: lo primero es la nota de la oficina que lo inicia.
    assert d["proximo"]["accion"] == "Agregar la nota inicial" and d["proximo"]["te_toca"] is True
    assert d["proximo"]["te_toca"] is True


# --- Asistente de IA (con un servicio de IA falso: no sale nada a internet) --------------------


class _IAFalsa:
    """Reemplaza al servicio real; guarda lo que se le mandó para revisarlo."""

    def __init__(self) -> None:
        self.pedidos: list[str] = []
        self.configurado = True

    async def proponer(self, sistema: str, pedido: str) -> Propuesta:
        self.pedidos.append(pedido)
        return Propuesta(
            texto="PRUEBA-Pasen las presentes actuaciones a Hacienda para su factibilidad.",
            advertencias=("Revisar el importe",),
            modelo="modelo-de-prueba",
            tokens_entrada=1_000_000,
            tokens_salida=100_000,
        )


def _config(c: TestClient, **cambios: Any) -> dict[str, Any]:
    datos: dict[str, Any] = {
        "activo": False,
        "oficinas": [],
        "tope_mensual_usd": "10",
        "precio_entrada_usd": "1.32",
        "precio_salida_usd": "3.96",
        "dias_parado": None,
    }
    datos.update(cambios)
    r = c.put(f"{ASI}/configuracion", json=datos, headers=_admin())
    assert r.status_code == 200, r.text
    guardada: dict[str, Any] = r.json()
    return guardada


def test_asistente_ia_borradores_tope_y_registro(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    ia = _IAFalsa()
    c.app.dependency_overrides[proveedor_ia] = lambda: ia  # type: ignore[attr-defined]
    original = c.get(f"{ASI}/configuracion", headers=_admin()).json()
    try:
        exp_id, _ = _pedido_adjudicado(c, 99971)
        pedir = f"{ASI}/expedientes/{exp_id}/sugerencias"

        # Solo un administrador ve y cambia la configuración.
        assert c.get(f"{ASI}/configuracion", headers=_de("conta")).status_code == 403
        r = c.put(
            f"{ASI}/configuracion",
            json={**original, "activo": True},
            headers=_de("conta"),
        )
        assert r.status_code == 403

        # Apagado: no se manda nada.
        _config(c, activo=False)
        r = c.post(pedir, json={"tipo": "resumen"}, headers=_de("conta"))
        assert r.status_code == 409 and "apagado" in r.json()["mensaje"]
        assert ia.pedidos == []
        d = c.get(f"{ASI}/disponibilidad", headers=_de("conta")).json()
        assert d["disponible"] is False

        # Encendido solo para Hacienda: Contaduría no lo puede usar.
        _config(c, activo=True, oficinas=["SHAC"])
        r = c.post(pedir, json={"tipo": "resumen"}, headers=_de("conta"))
        assert r.status_code == 409 and "oficina" in r.json()["mensaje"]

        # Oficina inexistente en la configuración: error claro.
        r = c.put(
            f"{ASI}/configuracion",
            json={**original, "activo": True, "oficinas": ["NOEXISTE"]},
            headers=_admin(),
        )
        assert r.status_code == 422

        # Para todas las oficinas. Borrador de pase: se ocultan los datos personales.
        cfg = _config(c, activo=True, oficinas=[], tope_mensual_usd="100", dias_parado=1)
        assert cfg["servicio_configurado"] is True
        r = c.post(
            pedir,
            json={
                "tipo": "pase",
                "destino": "SHAC",
                "instruccion": "Para factibilidad. Consultas al DNI 30.123.456 o a x@prueba.test",
            },
            headers=_de("conta"),
        )
        assert r.status_code == 201, r.text
        s = r.json()
        assert s["texto"].startswith("PRUEBA-Pasen") and s["advertencias"] == ["Revisar el importe"]
        assert s["datos_ocultados"] >= 2
        # 1 millón de entrada × 1,32 + 100 mil de salida × 3,96 = 1,716 dólares.
        assert s["costo_usd"] == "1.716000"
        enviado = ia.pedidos[-1]
        assert "30.123.456" not in enviado and "x@prueba.test" not in enviado
        assert "[DNI OCULTO]" in enviado and "[CORREO OCULTO]" in enviado
        assert "PRUEBA" in enviado  # el asunto y las actuaciones van
        assert "PRUEBA conta-prueba" not in enviado  # nunca el nombre de quien firmó

        # Solo la oficina que tiene el expediente pide borradores; las demás no.
        r = c.post(pedir, json={"tipo": "actuacion"}, headers=_de("hacienda"))
        assert r.status_code in (403, 404)

        # Lo que hizo la persona: lo usó con cambios. Solo quien lo pidió lo registra.
        url = f"{ASI}/sugerencias/{s['id']}/resultado"
        assert c.post(url, json={"texto_final": "x"}, headers=_de("hacienda")).status_code == 404
        r = c.post(url, json={"texto_final": "Pasen a Hacienda."}, headers=_de("conta"))
        assert r.status_code == 200 and r.json()["resultado"] == "editada"
        # Una segunda vez no cambia lo registrado.
        r = c.post(url, json={"texto_final": None}, headers=_de("conta"))
        assert r.json()["resultado"] == "editada"

        # Uso del mes y aviso de parado (configurado en 1 día; hoy lleva 0).
        cfg = c.get(f"{ASI}/configuracion", headers=_admin()).json()
        assert cfg["uso_del_mes"]["editadas"] >= 1
        d = _circuito(c, exp_id, _de("conta"))
        assert d["dias_parado"] == 1 and d["parado"] is False

        # Reservado: el asistente no lo procesa (no se manda nada al servicio de IA).
        url_reserva = f"/api/v1/expedientes/{exp_id}/reserva"
        motivo = {"reservado": True, "motivo": "PRUEBA reserva del expediente."}
        assert c.put(url_reserva, json=motivo, headers=_mesa()).status_code == 200
        antes = len(ia.pedidos)
        r = c.post(pedir, json={"tipo": "resumen"}, headers=_de("conta"))
        assert r.status_code == 409 and "reservado" in r.json()["mensaje"]
        assert len(ia.pedidos) == antes
        quitar = {"reservado": False, "motivo": "PRUEBA fin de la reserva."}
        assert c.put(url_reserva, json=quitar, headers=_mesa()).status_code == 200

        # Tope alcanzado: no se manda más.
        _config(c, activo=True, tope_mensual_usd="0")
        antes = len(ia.pedidos)
        r = c.post(pedir, json={"tipo": "resumen"}, headers=_de("conta"))
        assert r.status_code == 409 and "tope" in r.json()["mensaje"]
        assert len(ia.pedidos) == antes

        # Servicio sin configurar (sin clave en el servidor).
        ia.configurado = False
        _config(c, activo=True, tope_mensual_usd="100")
        r = c.post(pedir, json={"tipo": "resumen"}, headers=_de("conta"))
        assert r.status_code == 409 and "configurado" in r.json()["mensaje"]
    finally:
        c.app.dependency_overrides.pop(proveedor_ia, None)  # type: ignore[attr-defined]
        _config(
            c,
            **{k: original[k] for k in ("activo", "oficinas", "dias_parado")},
            tope_mensual_usd=str(original["tope_mensual_usd"]),
            precio_entrada_usd=str(original["precio_entrada_usd"]),
            precio_salida_usd=str(original["precio_salida_usd"]),
        )


def test_modelos_de_texto(cliente: TestClient) -> None:  # noqa: F811
    c = cliente
    r = c.get(f"{ASI}/modelos", headers=_mesa())
    assert r.status_code == 200, r.text
    claves = {m["clave"]: m for m in r.json()}
    assert {"nota_inicial", "pase", "actuacion"} <= set(claves)
    anterior = claves["nota_inicial"]["texto"]
    try:
        # Mesa de Entradas los usa pero no los cambia.
        r = c.put(f"{ASI}/modelos/nota_inicial", json={"texto": "x"}, headers=_mesa())
        assert r.status_code == 403, r.text
        # Variable desconocida: error claro.
        r = c.put(f"{ASI}/modelos/nota_inicial", json={"texto": "Hola {nombre}"}, headers=_admin())
        assert r.status_code == 422 and "{nombre}" in r.json()["mensaje"], r.text
        r = c.put(f"{ASI}/modelos/no_existe", json={"texto": "x"}, headers=_admin())
        assert r.status_code == 404, r.text
        r = c.put(
            f"{ASI}/modelos/nota_inicial",
            json={"texto": "  PRUEBA {oficina} pide {asunto}.  "},
            headers=_admin(),
        )
        assert r.status_code == 200, r.text
        assert r.json()["texto"] == "PRUEBA {oficina} pide {asunto}."
    finally:
        r = c.put(f"{ASI}/modelos/nota_inicial", json={"texto": anterior}, headers=_admin())
        assert r.status_code == 200, r.text
