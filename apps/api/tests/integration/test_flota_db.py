"""Flota contra PostgreSQL real: permisos, alta sin duplicar, borradores y confirmación,
corrección manual que la importación no pisa, documentos y «no debe salir», póliza del seguro,
lecturas, choferes, fotos, QR, ficha pública, pedidos de mantenimiento y configuración.

Datos de prueba identificables: oficinas «PRBFL» (Flota) y «PRBCO» (consulta), integrantes
`@prueba.test`, patentes que empiezan con «ZZ» y sedes «PRUEBA-…». Todo se borra al terminar
(también el legajo, con el rol dueño del esquema); la configuración vuelve a como estaba.
"""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_gasto_db import HOY, _admin, _de, _mesa, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.unit.test_bancos_caja_reglas import _xlsx

pytestmark = pytest.mark.integration
API = "/api/v1/flota"
CONFIG = "/api/v1/expedientes-config"
JPG = b"\xff\xd8\xff\xe0" + b"PRUEBA-foto" * 10
PNG = b"\x89PNG\r\n\x1a\n" + b"PRUEBA" * 10

_UNIDADES = (
    "SELECT id FROM flota.unidad WHERE dominio LIKE 'ZZ%' OR sede LIKE 'PRUEBA-%' "
    "OR nro_chasis LIKE 'PRUEBA-%'"
)


def _limpiar_flota() -> None:
    sentencias = [
        f"DELETE FROM flota.{t} WHERE unidad_id IN ({_UNIDADES})"
        for t in ("pedido", "alta_idempotencia", "legajo", "asignacion", "lectura", "documento")
    ]
    sentencias += [
        f"DELETE FROM flota.procedencia WHERE unidad_id IN ({_UNIDADES})",
        f"UPDATE flota.unidad SET padre_id = NULL WHERE id IN ({_UNIDADES})",
        f"DELETE FROM flota.evidencia WHERE unidad_id IN ({_UNIDADES})",
        "DELETE FROM flota.unidad WHERE dominio LIKE 'ZZ%' OR sede LIKE 'PRUEBA-%' "
        "OR nro_chasis LIKE 'PRUEBA-%'",
        "DELETE FROM flota.poliza_item WHERE dominio LIKE 'ZZ%'",
        "DELETE FROM flota.catalogo WHERE nombre LIKE 'PRUEBA-%'",
        "DELETE FROM flota.correlativo WHERE prefijo LIKE 'FL-PR%' OR prefijo LIKE 'FL-P2%'",
    ]
    _sql([(s, {}) for s in sentencias])


@pytest.fixture
def cliente(_cliente_base: TestClient) -> Iterator[TestClient]:  # noqa: F811
    cfg = _sql([("SELECT row_to_json(c) FROM flota.configuracion c", {})])[0][0][0]
    _limpiar_flota()
    yield _cliente_base
    _limpiar_flota()
    _sql(
        [
            (
                "UPDATE flota.configuracion SET oficina_flota = :of, oficinas_consulta = :oc, "
                "dias_aviso = CAST(:d AS jsonb), criticos = :cr, fuente_seguro = :fs, "
                "telefono_contacto = :t",
                {
                    "of": cfg["oficina_flota"],
                    "oc": cfg["oficinas_consulta"],
                    "d": json.dumps(cfg["dias_aviso"]),
                    "cr": cfg["criticos"],
                    "fs": cfg["fuente_seguro"],
                    "t": cfg["telefono_contacto"],
                },
            )
        ]
    )


def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode()


def _oficinas(c: TestClient) -> None:
    for codigo, nombre, quien in (
        ("PRBFL", "PRUEBA-Flota", "flota"),
        ("PRBCO", "PRUEBA-Consulta", "consulta"),
    ):
        r = c.post(f"{CONFIG}/oficinas", json={"codigo": codigo, "nombre": nombre}, headers=_mesa())
        assert r.status_code == 201, r.text
        r = c.post(
            f"{CONFIG}/integrantes",
            json={
                "oficina_codigo": codigo,
                "email": f"{quien}@prueba.test",
                "nombre": f"PRUEBA {quien}",
            },
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text


def _config(c: TestClient, quien: dict[str, str], **cambios: object) -> dict[str, object]:
    actual = c.get(f"{API}/configuracion", headers=_admin()).json()
    # Trae las oficinas para elegir (código → nombre).
    assert {"PRBFL", "PRBCO"} <= set(actual["oficinas"])
    cuerpo = {
        k: actual[k]
        for k in (
            "oficina_flota",
            "oficinas_consulta",
            "dias_aviso",
            "criticos",
            "fuente_seguro",
            "telefono_contacto",
        )
    }
    cuerpo.update(cambios)
    r = c.put(f"{API}/configuracion", json=cuerpo, headers=quien)
    return {"status": r.status_code, **r.json()}


def _alta(c: TestClient, **datos: object) -> dict[str, object]:
    cuerpo = {"clave": uuid.uuid4().hex, **datos}
    r = c.post(f"{API}/alta", json=cuerpo, headers=_de("flota"))
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_flota_completa(cliente: TestClient) -> None:
    c = cliente
    _oficinas(c)

    # Sin oficina de Flota elegida, solo el administrador entra.
    assert c.get(f"{API}/unidades", headers=_de("flota")).status_code == 403
    assert c.get(f"{API}/acceso", headers=_admin()).json()["opera"]
    # Las oficinas las elige solo un administrador.
    assert _config(c, _admin(), oficina_flota="NOEXISTE")["status"] == 422
    r = _config(
        c,
        _admin(),
        oficina_flota="PRBFL",
        oficinas_consulta=["PRBCO"],
        telefono_contacto="264 400-0000",
    )
    assert r["status"] == 200, r
    assert _config(c, _de("flota"), oficinas_consulta=[])["status"] == 403
    acc = c.get(f"{API}/acceso", headers=_de("consulta")).json()
    assert acc["ve"] and not acc["opera"]
    assert c.get(f"{API}/acceso", headers=_de("pide")).json()["ve"] is False
    assert c.get(f"{API}/unidades", headers=_de("pide")).status_code == 403
    # La oficina de Flota cambia parámetros pero no oficinas.
    assert _config(c, _de("flota"), dias_aviso={"VTV": 15})["status"] == 200

    # Configuración: sedes con sigla automática y sin repetir.
    r = c.post(
        f"{API}/configuracion/sedes", json={"nombre": "PRUEBA-Corralón"}, headers=_de("flota")
    )
    assert r.status_code == 201 and r.json()["sigla"] == "PRU", r.text
    r = c.post(
        f"{API}/configuracion/sedes", json={"nombre": "prueba-corralon"}, headers=_de("flota")
    )
    assert r.status_code == 409
    r = c.post(f"{API}/configuracion/sedes", json={"nombre": "PRUEBA-Norte"}, headers=_de("flota"))
    assert r.status_code == 201 and r.json()["sigla"] != "PRU"
    norte = r.json()["id"]
    assert (
        c.post(
            f"{API}/configuracion/sedes", json={"nombre": "X"}, headers=_de("consulta")
        ).status_code
        == 403
    )

    # Alta: patente inválida, sin patente ni chasis, y alta correcta con foto y lectura.
    r = c.post(
        f"{API}/alta", json={"clave": uuid.uuid4().hex, "dominio": "XX"}, headers=_de("flota")
    )
    assert r.status_code == 422
    r = c.post(f"{API}/alta", json={"clave": uuid.uuid4().hex}, headers=_de("flota"))
    assert r.status_code == 422
    clave = uuid.uuid4().hex
    cuerpo = {
        "clave": clave,
        "dominio": "zz 123 zz",
        "tipo": "Camión",
        "sede": "PRUEBA-Corralón",
        "datos": {"marca": "PRUEBA-Marca", "anio": "2015"},
        "lectura": 120500,
        "fotos": [{"tipo": "PATENTE", "contenido_base64": _b64(JPG)}],
    }
    r = c.post(f"{API}/alta", json=cuerpo, headers=_de("flota"))
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["creada"] and a["unidad"]["dominio"] == "ZZ123ZZ" and a["unidad"]["tipo"] == "CAMION"
    uid = a["unidad"]["id"]
    # Reintento del mismo envío: no crea otra.
    r = c.post(f"{API}/alta", json=cuerpo, headers=_de("flota"))
    assert r.json()["repetido"] and r.json()["unidad"]["id"] == uid
    # Otra alta con la misma patente completa la existente (no duplica).
    b = _alta(c, dominio="ZZ123ZZ", datos={"color": "Blanco", "marca": "OTRA"})
    assert not b["creada"] and b["unidad"]["id"] == uid
    assert b["unidad"]["color"] == "Blanco" and b["unidad"]["marca"] == "PRUEBA-Marca"
    # Archivo que no es imagen: rechazado.
    r = c.post(
        f"{API}/alta",
        json={
            "clave": uuid.uuid4().hex,
            "dominio": "ZZ124ZZ",
            "fotos": [{"tipo": "GENERAL", "contenido_base64": _b64(b"MZ\x90")}],
        },
        headers=_de("flota"),
    )
    assert r.status_code == 422
    # Maquinaria sin patente, identificada por chasis.
    maq = _alta(c, tipo="Maquinaria", sede="PRUEBA-Norte", datos={"nro_chasis": "PRUEBA-CH-1"})
    assert maq["unidad"]["dominio"] is None

    # Borradores y confirmación con código interno.
    borr = c.get(f"{API}/borradores", headers=_de("consulta")).json()
    assert {x["unidad"]["id"] for x in borr} >= {uid, maq["unidad"]["id"]}
    r = c.post(
        f"{API}/borradores/confirmar",
        json={"ids": [uid, maq["unidad"]["id"]]},
        headers=_de("flota"),
    )
    res = {x["id_unidad"]: x for x in r.json()}
    assert res[uid]["ok"] and res[uid]["codigo"] == "FL-PRU-CA-001", res
    assert res[maq["unidad"]["id"]]["ok"]
    r = c.post(f"{API}/borradores/confirmar", json={"ids": [uid]}, headers=_de("flota"))
    assert not r.json()[0]["ok"]

    # Corrección manual: queda confirmada; una sede renombrada se corrige en las unidades.
    r = c.patch(
        f"{API}/unidades/{uid}", json={"cambios": {"modelo": "PRUEBA-Modelo"}}, headers=_de("flota")
    )
    assert r.status_code == 200 and r.json()["modelo"] == "PRUEBA-Modelo"
    otra = _alta(c, dominio="ZZ200ZZ")["unidad"]["id"]
    r = c.patch(
        f"{API}/unidades/{otra}", json={"cambios": {"dominio": "ZZ123ZZ"}}, headers=_de("flota")
    )
    assert r.status_code == 409
    r = c.put(
        f"{API}/configuracion/sedes/{norte}",
        json={"nombre": "PRUEBA-Norte Bis"},
        headers=_de("flota"),
    )
    assert r.status_code == 200
    assert (
        c.get(f"{API}/unidades/{maq['unidad']['id']}", headers=_de("flota")).json()["unidad"][
            "sede"
        ]
        == "PRUEBA-Norte Bis"
    )
    assert c.delete(f"{API}/configuracion/sedes/{norte}", headers=_de("flota")).status_code == 409

    # Importación patrimonial: vista previa sin guardar, después aplica; no pisa lo confirmado.
    planilla = _xlsx(
        [
            ["Patente", "Tipo", "Marca", "Modelo", "Sede", "Patrimonio"],
            ["ZZ123ZZ", "Camión", "PISADA", "PISADO", "PRUEBA-Corralón", "1"],
            ["ZZ300ZZ", "Pick-up", "PRUEBA-Ford", "Ranger", "PRUEBA-Corralón", "2"],
            ["XX", "Auto", "", "", "", "3"],
            ["ZZ300ZZ", "Auto", "", "", "", "4"],
        ]
    )
    r = c.post(
        f"{API}/importar/patrimonial/previsualizar",
        json={"archivo_base64": _b64(planilla)},
        headers=_de("flota"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["mapeo_sugerido"]["dominio"] == "Patente" and r.json()["total_filas"] == 4
    r = c.post(
        f"{API}/importar/patrimonial", json={"archivo_base64": _b64(planilla)}, headers=_de("flota")
    )
    vista = r.json()
    assert not vista["confirmado"] and vista["ok"] == 2 and vista["con_error"] == 2, vista
    assert not any(
        x["unidad"]["dominio"] == "ZZ300ZZ"
        for x in c.get(f"{API}/unidades?q=ZZ300", headers=_de("flota")).json()
    )
    r = c.post(
        f"{API}/importar/patrimonial",
        json={"archivo_base64": _b64(planilla), "confirmar": True},
        headers=_de("flota"),
    )
    assert r.json()["confirmado"] and r.json()["ok"] == 2
    u = c.get(f"{API}/unidades/{uid}", headers=_de("flota")).json()["unidad"]
    assert (
        u["marca"] == "PRUEBA-Marca" and u["modelo"] == "PRUEBA-Modelo"
    )  # lo confirmado no se pisa
    nueva = c.get(f"{API}/unidades?q=ZZ300ZZ", headers=_de("flota")).json()
    assert (
        len(nueva) == 1
        and nueva[0]["unidad"]["tipo"] == "LIVIANO"
        and nueva[0]["unidad"]["estado"] == "BORRADOR"
    )

    # Documentos: VTV vencida (crítica) → no debe salir; renovada → deja de bloquear.
    vencida = (HOY - timedelta(days=2)).isoformat()
    r = c.post(
        f"{API}/unidades/{uid}/documentos",
        json={"tipo": "VTV", "fecha_vencimiento": vencida, "archivo_base64": _b64(PNG)},
        headers=_de("flota"),
    )
    assert r.status_code == 201, r.text
    fila = c.get(f"{API}/unidades?q=ZZ123ZZ", headers=_de("consulta")).json()[0]
    assert fila["semaforo"] == "ROJO" and fila["no_debe_salir"] == ["VTV"]
    assert c.get(f"{API}/unidades?semaforo=ROJO&q=ZZ123", headers=_de("flota")).json()
    c.post(
        f"{API}/unidades/{uid}/documentos",
        json={"tipo": "VTV", "fecha_vencimiento": (HOY + timedelta(days=10)).isoformat()},
        headers=_de("flota"),
    )
    fila = c.get(f"{API}/unidades?q=ZZ123ZZ", headers=_de("flota")).json()[0]
    assert fila["no_debe_salir"] == [] and fila["semaforo"] == "AMARILLO"  # 10 días < 15 de aviso
    assert fila["ultima_lectura"]["valor"] == 120500

    # Póliza del seguro: completa el seguro y lo vacío (marca) sin pisar lo confirmado.
    poliza = _xlsx(
        [
            ["Dominio", "Compañía", "Póliza", "Vto", "Marca"],
            ["ZZ123ZZ", "PRUEBA-Seguros", "P-1", "31/12/2030", "PISADA"],
            ["ZZ200ZZ", "PRUEBA-Seguros", "P-2", "31/12/2030", "PRUEBA-Fiat"],
        ]
    )
    r = c.post(
        f"{API}/importar/poliza",
        json={"archivo_base64": _b64(poliza), "confirmar": True},
        headers=_de("flota"),
    )
    assert r.status_code == 200 and r.json()["unidades_completadas"] == 2, r.text
    ficha = c.get(f"{API}/unidades/{otra}", headers=_de("flota")).json()
    assert ficha["unidad"]["marca"] == "PRUEBA-Fiat"
    assert any(
        d["tipo"] == "SEGURO" and d["emisor"] == "PRUEBA-Seguros" for d in ficha["documentos"]
    )
    assert (
        c.get(f"{API}/unidades/{uid}", headers=_de("flota")).json()["unidad"]["marca"]
        == "PRUEBA-Marca"
    )

    # Lecturas, fotos, choferes, jerarquía y estado.
    assert (
        c.post(
            f"{API}/unidades/{uid}/lecturas", json={"valor": 121000}, headers=_de("flota")
        ).status_code
        == 201
    )
    r = c.post(
        f"{API}/unidades/{uid}/fotos",
        json={"contenido_base64": _b64(PNG), "principal": True},
        headers=_de("flota"),
    )
    foto = r.json()["id"]
    ev = c.get(f"{API}/evidencias/{foto}", headers=_de("consulta"))
    assert ev.status_code == 200 and ev.content == PNG and ev.headers["content-type"] == "image/png"
    assert c.get(f"{API}/evidencias/{foto}", headers=_de("pide")).status_code == 403
    r = c.post(
        f"{API}/unidades/{uid}/choferes",
        json={"nombre": "PRUEBA Chofer", "telefono": "264 555 1234"},
        headers=_de("flota"),
    )
    asig = r.json()["id"]
    assert (
        c.delete(f"{API}/unidades/{uid}/choferes/{asig}", headers=_de("flota")).status_code == 204
    )
    assert (
        c.delete(f"{API}/unidades/{uid}/choferes/{asig}", headers=_de("flota")).status_code == 422
    )
    assert (
        c.post(
            f"{API}/unidades/{otra}/padre", json={"padre_id": uid}, headers=_de("flota")
        ).status_code
        == 200
    )
    assert (
        c.post(
            f"{API}/unidades/{uid}/padre", json={"padre_id": otra}, headers=_de("flota")
        ).status_code
        == 422
    )
    r = c.post(
        f"{API}/unidades/{uid}/estado",
        json={"estado": "INOPERATIVA", "motivo": "x"},
        headers=_de("flota"),
    )
    assert r.status_code == 422
    r = c.post(
        f"{API}/unidades/{uid}/estado",
        json={"estado": "INOPERATIVA", "motivo": "PRUEBA en taller"},
        headers=_de("flota"),
    )
    assert r.status_code == 200 and r.json()["estado"] == "INOPERATIVA"
    assert (
        c.post(
            f"{API}/unidades/{uid}/estado",
            json={"estado": "ACTIVA", "motivo": "PRUEBA"},
            headers=_de("consulta"),
        ).status_code
        == 403
    )

    # Pedidos de mantenimiento: prioridad sugerida por la criticidad, cambio de estado.
    r = c.post(
        f"{API}/unidades/{uid}/pedidos",
        json={"descripcion": "PRUEBA pierde aceite", "foto_base64": _b64(JPG)},
        headers=_de("flota"),
    )
    assert r.status_code == 201, r.text
    pedido = r.json()
    assert (
        pedido["numero"].startswith("S-")
        and pedido["prioridad"] == "MEDIA"
        and pedido["estado"] == "NUEVA"
    )
    assert c.get(f"{API}/pedidos?estado=NUEVA", headers=_de("consulta")).json()
    r = c.patch(
        f"{API}/pedidos/{pedido['id']}",
        json={"estado": "RESUELTA", "prioridad": "ALTA"},
        headers=_de("flota"),
    )
    assert r.json()["estado"] == "RESUELTA" and r.json()["prioridad"] == "ALTA"
    assert (
        c.patch(
            f"{API}/pedidos/{pedido['id']}", json={"estado": "VISTA"}, headers=_de("consulta")
        ).status_code
        == 403
    )

    # Ficha y legajo completos; el legajo no se puede modificar desde la app.
    ficha = c.get(f"{API}/unidades/{uid}", headers=_de("consulta")).json()
    tipos = {x["tipo"] for x in ficha["legajo"]}
    assert {
        "alta",
        "foto",
        "dato",
        "confirmacion",
        "documento",
        "lectura",
        "chofer",
        "estado",
        "pedido",
        "enriquecimiento",
    } <= tipos, tipos
    assert ficha["procedencias"]["modelo"]["confirmado"] and ficha["hijos"][0]["id"] == otra
    assert ficha["url_qr"].endswith(ficha["unidad"]["codigo_qr"])

    # QR: etiquetas con su SVG; ficha pública mínima; dada de baja ya no se muestra.
    r = c.get(f"{API}/qr?ids={uid},{otra}", headers=_de("flota"))
    assert r.status_code == 200 and len(r.json()) == 2 and r.json()[0]["svg"].startswith("<svg")
    codigo = ficha["unidad"]["codigo_qr"]
    pub = c.get(f"/api/v1/publico/flota/{codigo.lower()}").json()
    assert pub == {
        "dominio_visible": "ZZ 123 ZZ",
        "codigo": "FL-PRU-CA-001",
        "tipo_nombre": "Camión",
        "sede": "PRUEBA-Corralón",
        "telefono_contacto": "264 400-0000",
    }
    assert c.get("/api/v1/publico/flota/NOEXISTE00").status_code == 404
    c.post(
        f"{API}/unidades/{uid}/estado",
        json={"estado": "BAJA", "motivo": "PRUEBA rematada"},
        headers=_de("flota"),
    )
    assert c.get(f"/api/v1/publico/flota/{codigo}").status_code == 404

    # Eventos de auditoría.
    eventos = _sql([("SELECT accion FROM auditoria.evento WHERE entidad_id = :id", {"id": uid})])[0]
    acciones = {e[0] for e in eventos}
    assert {
        "flota.alta",
        "flota.unidad.confirmacion",
        "flota.documento",
        "flota.unidad.estado",
    } <= acciones
