"""Pedido de precios contra PostgreSQL real: invitados, enlace del proveedor, precios cerrados
hasta el cierre, archivo original, avisos y renglón desierto. Mismos datos ficticios que
`test_compras_db`."""

from __future__ import annotations

import base64
import re
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.shared.domain.tiempo import ahora_local, hoy_local
from municipal.shared.infrastructure.correo import Mensaje, get_correo
from tests.integration.test_compras_db import (
    API,
    CFG,
    EXP,
    _admin,
    _compras,
    _pase,
    _pide,
    _preparar,
    _proveedor,
    _sql,
    cliente,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.integration
PUBLICO = "/api/v1/publico/cotizaciones"
PDF = b"%PDF-1.4 PRUEBA presupuesto ficticio"
HOY = hoy_local(CFG.municipio_timezone)


def _archivo(contenido: bytes = PDF) -> dict[str, str]:
    return {"nombre": "PRUEBA.pdf", "contenido_base64": base64.b64encode(contenido).decode()}


def _cierre(**delta: int) -> str:
    """Hora local sin zona, como la manda el formulario."""
    return (ahora_local(CFG.municipio_timezone) + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M")


def _en_compras(c: TestClient) -> tuple[str, str, list[str]]:
    """Pedido confirmado de dos artículos con el expediente en Compras."""
    exp = _preparar(c)
    r = c.post(
        f"{API}/pedidos",
        json={
            "expediente_id": exp["id"],
            "oficina_destino": "PRBA",
            "justificacion": "PRUEBA-reservado",
            "valor_estimado": "987.654,00",
            "lugar_entrega": "Depósito PRUEBA",
        },
        headers=_pide(),
    )
    url = f"{API}/pedidos/{r.json()['id']}"
    for desc in ("Azúcar", "Café"):
        r = c.post(
            f"{url}/items",
            json={"descripcion": f"PRUEBA {desc}", "cantidad": "10", "unidad": "Kilogramo"},
            headers=_pide(),
        )
    items = [i["id"] for i in r.json()["items"]]
    assert c.post(f"{url}/confirmar", json={"fojas": 1}, headers=_pide()).status_code == 200
    _pase(c, exp["id"], _pide(), "COMP", _compras())
    return exp["id"], url, items


def _pedir(c: TestClient, url: str, proveedores: list[str], **delta: int) -> Any:
    return c.put(
        f"{url}/cotizacion",
        json={
            "cierre": _cierre(**(delta or {"days": 2})),
            "condiciones": "PRUEBA-Con flete incluido",
            "proveedores": proveedores,
        },
        headers=_compras(),
    )


def _token_de(c: TestClient, url: str, invitacion: str) -> str:
    r = c.post(f"{url}/cotizacion/invitados/{invitacion}/enlace", headers=_compras())
    assert r.status_code == 200, r.text
    return str(r.json()["enlace"].rsplit("/", 1)[1])


def _vencer(url: str) -> None:
    _sql(
        [
            (
                "UPDATE compras.solicitud SET cierre_en = now() - interval '1 minute' "
                "WHERE pedido_id = :p",
                {"p": url.rsplit("/", 1)[1]},
            )
        ]
    )


def test_precios_del_proveedor_cerrados_hasta_el_plazo(cliente: TestClient) -> None:  # noqa: F811
    _, url, (azucar, cafe) = _en_compras(cliente)
    alfa, beta, gama = _proveedor("Alfa"), _proveedor("Beta"), _proveedor("Gama")

    # Solo Compras pide precios, a alguien, con un plazo futuro.
    cuerpo = {"cierre": _cierre(days=1), "proveedores": [alfa]}
    assert cliente.put(f"{url}/cotizacion", json=cuerpo, headers=_pide()).status_code == 403
    assert _pedir(cliente, url, []).status_code == 422
    assert _pedir(cliente, url, [alfa], hours=-1).status_code == 422
    r = _pedir(cliente, url, [alfa, beta, gama])
    assert r.status_code == 200, r.text
    inv = {i["proveedor_id"]: i["id"] for i in r.json()["invitados"]}
    assert {i["respuesta"] for i in r.json()["invitados"]} == {"esperando"}
    assert _pedir(cliente, url, [alfa]).status_code == 409

    # El enlace muestra lo que hay que cotizar, sin datos internos.
    token = _token_de(cliente, url, inv[alfa])
    r = cliente.get(f"{PUBLICO}/{token}")
    assert r.status_code == 200 and r.json()["abierta"] is True
    assert [i["descripcion"] for i in r.json()["items"]] == ["PRUEBA Azúcar", "PRUEBA Café"]
    assert "987654" not in r.text and "reservado" not in r.text
    assert cliente.get(f"{PUBLICO}/no-existe").status_code == 404

    # Uno nuevo reemplaza al anterior.
    viejo, token = token, _token_de(cliente, url, inv[alfa])
    assert cliente.get(f"{PUBLICO}/{viejo}").status_code == 404

    precios = {"precios": {azucar: "1.234,50", cafe: ""}, "plazo_entrega": "10 días"}
    assert cliente.put(f"{PUBLICO}/{token}", json={"precios": {}}).status_code == 422
    malo = {**precios, "archivo": _archivo(b"no es un pdf")}
    assert cliente.put(f"{PUBLICO}/{token}", json=malo).status_code == 422
    r = cliente.put(f"{PUBLICO}/{token}", json={**precios, "archivo": _archivo()})
    assert r.status_code == 200, r.text

    # Hasta el cierre nadie ve los precios: ni el pedido, ni el enlace, ni la auditoría.
    r = cliente.get(url, headers=_compras())
    assert r.json()["presupuestos"] == [] and "1234" not in r.text
    assert r.json()["acciones"]["adjudicar"] is False and r.json()["recepcion_hasta"]
    r = cliente.get(f"{url}/cotizacion", headers=_compras())
    respuestas = {i["proveedor_id"]: i for i in r.json()["invitados"]}
    assert respuestas[alfa]["respuesta"] == "cotizo" and respuestas[alfa]["con_enlace"] is True
    assert "1234" not in r.text
    r = cliente.get(f"{PUBLICO}/{token}")
    assert r.json()["presentado_en"] and "1234" not in r.text
    pedido = url.rsplit("/", 1)[1]
    pres, *_ = _sql(
        [("SELECT id::text FROM compras.presupuesto WHERE pedido_id = :p", {"p": pedido})]
    )[0][0]
    archivo = f"{url}/presupuestos/{pres}/archivo"
    assert cliente.get(archivo, headers=_compras()).status_code == 404
    assert cliente.delete(f"{url}/presupuestos/{pres}", headers=_compras()).status_code == 404
    eventos = _sql(
        [("SELECT datos::text FROM auditoria.evento WHERE entidad_id = :p", {"p": pedido})]
    )[0]
    assert not any("1234" in e[0] for e in eventos)

    # Con precios cerrados el plazo no se acorta, y Compras no pisa lo del proveedor.
    assert _pedir(cliente, url, [], hours=1).status_code == 422
    assert _pedir(cliente, url, [], days=3).status_code == 200
    a_mano = {"proveedor_id": alfa, "fecha": HOY.isoformat(), "precios": {azucar: "1"}}
    r = cliente.post(f"{url}/presupuestos", json=a_mano, headers=_compras())
    assert r.status_code == 409 and "enlace" in r.json()["mensaje"]
    borrar = f"{url}/cotizacion/invitados/{inv[alfa]}"
    assert cliente.delete(borrar, headers=_compras()).status_code == 422

    # El proveedor puede reemplazar entero su presupuesto (sin archivo: el anterior no queda).
    r = cliente.put(f"{PUBLICO}/{token}", json={"precios": {azucar: "1.100"}})
    assert r.status_code == 200, r.text

    # Beta avisa por su enlace que no cotiza; Gama entrega en papel.
    t_beta = _token_de(cliente, url, inv[beta])
    r = cliente.post(f"{PUBLICO}/{t_beta}/no-cotiza", json={"motivo": "PRUEBA-Sin stock"})
    assert r.status_code == 200
    papel = {
        "proveedor_id": gama,
        "fecha": HOY.isoformat(),
        "precios": {azucar: "1.150"},
        "valido_hasta": HOY.isoformat(),
        "forma_pago": "Contado",
        "archivo": _archivo(),
    }
    r = cliente.post(f"{url}/presupuestos", json=papel, headers=_compras())
    assert r.status_code == 201, r.text
    assert [p["proveedor_id"] for p in r.json()["presupuestos"]] == [gama]
    id_gama = r.json()["presupuestos"][0]["id"]
    assert r.json()["presupuestos"][0]["archivo"] == "PRUEBA.pdf"
    r = cliente.get(f"{url}/presupuestos/{id_gama}/archivo", headers=_compras())
    assert r.content == PDF and r.headers["content-type"] == "application/pdf"
    r = cliente.post(f"{url}/adjudicar", json={"desiertos": [cafe]}, headers=_compras())
    assert r.status_code == 422 and "plazo" in r.json()["mensaje"]

    # Vence el plazo: se abren los precios y el enlace ya no recibe.
    _vencer(url)
    d = cliente.get(url, headers=_compras()).json()
    por_prov = {p["proveedor_id"]: p for p in d["presupuestos"]}
    assert por_prov[alfa]["precios"] == {azucar: "1100.0000"}
    assert por_prov[alfa]["del_proveedor"] is True and por_prov[alfa]["archivo"] is None
    assert d["acciones"]["adjudicar"] is True
    assert cliente.put(f"{PUBLICO}/{token}", json=precios).status_code == 422
    assert cliente.get(f"{PUBLICO}/{token}").json()["abierta"] is False
    assert _pedir(cliente, url, [], days=1).status_code == 422  # no se reabre
    r = cliente.put(
        f"{url}/presupuestos/{por_prov[alfa]['id']}",
        json={"fecha": HOY.isoformat(), "precios": {azucar: "1"}},
        headers=_compras(),
    )
    assert r.status_code == 422  # Compras no cambia lo que mandó el proveedor

    # El café no lo cotizó nadie: sin declararlo desierto no se adjudica.
    r = cliente.post(f"{url}/adjudicar", json={}, headers=_compras())
    assert r.status_code == 422 and "desierto" in r.json()["mensaje"]
    r = cliente.post(f"{url}/adjudicar", json={"desiertos": [cafe]}, headers=_compras())
    assert r.status_code == 200, r.text
    por_item = {i["id"]: i for i in r.json()["items"]}
    assert por_item[cafe]["desierto"] is True and por_item[cafe]["adjudicado_a"] is None
    assert por_item[azucar]["adjudicado_a"] == por_prov[alfa]["id"]
    assert r.json()["total_adjudicado"] == "11000.00"
    exp = r.json()["expediente_id"]
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert "Desiertos (nadie los cotizó): PRUEBA Café" in texto
    r = cliente.post(f"{url}/reabrir", json={"motivo": "PRUEBA-Conseguir café"}, headers=_compras())
    assert not any(i["desierto"] for i in r.json()["items"])


def test_invitados_rubro_avisos_y_cupo(cliente: TestClient) -> None:  # noqa: F811
    _, url, (azucar, _cafe) = _en_compras(cliente)
    alfa, beta, gama = _proveedor("Alfa"), _proveedor("Beta"), _proveedor("Gama")
    susp = _proveedor("Suspendido", estado="suspendido")
    _sql(
        [
            (
                "INSERT INTO proveedores.rubro (id, nombre, activo, actualizado_en, "
                "actualizado_por) VALUES (gen_random_uuid(), 'PRUEBA-Compras Almacén', true, "
                "now(), 'PRUEBA')",
                {},
            ),
            (
                "INSERT INTO proveedores.proveedor_rubro SELECT :p, id FROM proveedores.rubro "
                "WHERE nombre = 'PRUEBA-Compras Almacén'",
                {"p": gama},
            ),
            (
                "UPDATE compras.pedido SET rubro_id = (SELECT id FROM proveedores.rubro WHERE "
                "nombre = 'PRUEBA-Compras Almacén') WHERE id = :id",
                {"id": url.rsplit("/", 1)[1]},
            ),
            (
                "INSERT INTO proveedores.documento_requerido (id, nombre, descripcion, "
                "obligatorio, exige_vencimiento, activo, actualizado_en, actualizado_por) VALUES "
                "(gen_random_uuid(), 'PRUEBA-Compras Constancia', '', false, true, false, now(), "
                "'PRUEBA')",
                {},
            ),
            (
                "INSERT INTO proveedores.archivo (id, proveedor_id, documento_id, nombre_archivo, "
                "tipo, tamano, contenido, vencimiento, vigente, subido_en) SELECT "
                "gen_random_uuid(), :p, id, 'PRUEBA.pdf', 'application/pdf', 3, 'abc'::bytea, "
                "DATE '2020-01-31', true, now() FROM proveedores.documento_requerido WHERE "
                "nombre = 'PRUEBA-Compras Constancia'",
                {"p": gama},
            ),
        ]
    )
    vencido = "Papel vencido: PRUEBA-Compras Constancia (31/01/2020)."

    c = cliente.get(f"{url}/cotizacion", headers=_compras()).json()
    ids = [i["id"] for i in c["invitables"]]
    assert ids[0] == gama and c["invitables"][0]["del_rubro"] is True  # primero los del rubro
    assert c["invitables"][0]["avisos"] == [vencido]
    assert {alfa, beta} <= set(ids) and susp not in ids
    # La oficina que pidió lo mira, sin la lista para invitar.
    otra = cliente.get(f"{url}/cotizacion", headers=_pide()).json()
    assert otra["puede"] is False and otra["invitables"] == []

    assert _pedir(cliente, url, [susp]).status_code == 422
    cfg = {"oficina_compras": "COMP", "max_presupuestos": 2}
    assert cliente.put(f"{API}/configuracion", json=cfg, headers=_admin()).status_code == 200
    r = _pedir(cliente, url, [alfa, beta, gama])
    assert r.status_code == 422 and "hasta 2" in r.json()["mensaje"]
    r = _pedir(cliente, url, [alfa, gama])
    assert r.status_code == 200, r.text
    inv = {i["proveedor_id"]: i["id"] for i in r.json()["invitados"]}

    # El lugar de los invitados queda guardado hasta que contesten.
    papel = {"fecha": HOY.isoformat(), "precios": {azucar: "5"}}
    r = cliente.post(
        f"{url}/presupuestos", json={**papel, "proveedor_id": beta}, headers=_compras()
    )
    assert r.status_code == 422 and "todavía pueden contestar" in r.json()["mensaje"]
    r = cliente.post(
        f"{url}/cotizacion/invitados/{inv[alfa]}/no-cotiza",
        json={"motivo": "PRUEBA-Avisó por teléfono"},
        headers=_compras(),
    )
    assert {i["respuesta"] for i in r.json()["invitados"]} == {"no_cotiza", "esperando"}
    r = cliente.post(
        f"{url}/presupuestos", json={**papel, "proveedor_id": beta}, headers=_compras()
    )
    assert r.status_code == 201, r.text
    r = cliente.post(
        f"{url}/presupuestos",
        json={**papel, "proveedor_id": gama, "fecha": "2026-01-02", "valido_hasta": "2026-01-10"},
        headers=_compras(),
    )
    assert r.status_code == 201, r.text
    avisos = {p["proveedor_id"]: p["avisos"] for p in r.json()["presupuestos"]}
    assert avisos == {beta: [], gama: ["El presupuesto venció el 10/01/2026.", vencido]}

    # PDF del pedido, en general y para un invitado.
    for extra in ("", f"?invitado={inv[gama]}"):
        r = cliente.get(f"{url}/cotizacion/pdf{extra}", headers=_compras())
        assert r.status_code == 200 and r.content.startswith(b"%PDF-")


class _CorreoFalso:
    def __init__(self) -> None:
        self.mensajes: list[Mensaje] = []
        self.anda = True

    def enviar(self, mensaje: Mensaje) -> bool:
        self.mensajes.append(mensaje)
        return self.anda


def test_correo_apagado_hasta_que_lo_prenda_un_administrador(
    cliente: TestClient,  # noqa: F811
) -> None:
    correo = _CorreoFalso()
    cliente.app.dependency_overrides[get_correo] = lambda: correo  # type: ignore[attr-defined]
    _, url, (azucar, _) = _en_compras(cliente)
    alfa = _proveedor("Alfa")
    inv = _pedir(cliente, url, [alfa]).json()["invitados"][0]["id"]
    mandar = f"{url}/cotizacion/invitados/{inv}/correo"
    r = cliente.post(mandar, headers=_compras())
    assert r.status_code == 422 and "apagado" in r.json()["mensaje"]
    assert correo.mensajes == []

    cfg = {"oficina_compras": "COMP", "max_presupuestos": 6, "invitar_por_correo": True}
    assert cliente.put(f"{API}/configuracion", json=cfg, headers=_compras()).status_code == 403
    assert cliente.put(f"{API}/configuracion", json=cfg, headers=_admin()).status_code == 200
    correo.anda = False
    assert cliente.post(mandar, headers=_compras()).status_code == 503
    c = cliente.get(f"{url}/cotizacion", headers=_compras()).json()
    assert c["invitados"][0]["enviada_en"] is None
    correo.anda = True
    r = cliente.post(mandar, headers=_compras())
    assert r.status_code == 200 and r.json()["invitados"][0]["enviada_en"]
    mensaje = correo.mensajes[-1]
    assert mensaje.destinatario == "alfa@prueba.test"
    encontrado = re.search(r"/cotizar/(\S+)", mensaje.texto)
    assert encontrado is not None
    r = cliente.put(f"{PUBLICO}/{encontrado[1]}", json={"precios": {azucar: "10"}})
    assert r.status_code == 200, r.text
