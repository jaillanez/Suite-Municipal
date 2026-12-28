"""Habilitaciones comerciales contra PostgreSQL real: permisos por oficina, listas (calles,
rubros, papeles), formulario público con papeles y correo con enlace, seguimiento, falta de
documentación y completar, carga manual, provisoria, prórroga, inspección no conforme y conforme,
definitiva, decreto con número tipeado (sin repetir), certificado, verificación pública y baja.

Datos de prueba identificables: oficinas «PRBHC» (Comercio) y «PRBHQ» (consulta), integrantes
`@prueba.test`, razón social, calles y rubros «PRUEBA-…», decretos con número 9xxxxx. El correo
no sale: se captura en memoria. Todo se borra al terminar y la configuración vuelve a como estaba.
"""

from __future__ import annotations

import base64
import random
import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.main import crear_app
from municipal.modules.habilitaciones import unificar_codigos
from municipal.modules.identidad.api.deps import get_verificador
from municipal.shared.infrastructure.correo import Mensaje, get_correo
from tests.integration.test_gasto_db import CFG, HOY, _admin, _de, _mesa, _sql
from tests.tokens import verificador_de_prueba

pytestmark = pytest.mark.integration
API = "/api/v1/habilitaciones"
PUB = "/api/v1/publico/habilitaciones"
CONFIG = "/api/v1/expedientes-config"
PDF = b"%PDF-1.4\n% PRUEBA\n%%EOF\n"
JPG = b"\xff\xd8\xff\xe0" + b"PRUEBA" * 10

_SOL = "SELECT id FROM habilitaciones.solicitud WHERE razon_social LIKE 'PRUEBA-%'"
_HAB = f"SELECT id FROM habilitaciones.habilitacion WHERE solicitud_id IN ({_SOL})"


class CorreoDePrueba:
    def __init__(self) -> None:
        self.enviados: list[Mensaje] = []

    def enviar(self, mensaje: Mensaje) -> bool:
        self.enviados.append(mensaje)
        return True

    def para(self, destinatario: str) -> list[Mensaje]:
        return [m for m in self.enviados if m.destinatario == destinatario]

    def ultimo_enlace(self, destinatario: str) -> str:
        for m in reversed(self.para(destinatario)):
            encontrado = re.search(r"/habilitacion/seguimiento/(\S+)", m.texto)
            if encontrado:
                return encontrado.group(1)
        raise AssertionError(f"No llegó enlace a {destinatario}")


def _limpiar() -> None:
    _sql(
        [
            (s, {})
            for s in (
                "UPDATE habilitaciones.decreto SET deja_sin_efecto_id = NULL "
                f"WHERE habilitacion_id IN ({_HAB})",
                f"DELETE FROM habilitaciones.decreto WHERE habilitacion_id IN ({_HAB})",
                f"DELETE FROM habilitaciones.inspeccion WHERE habilitacion_id IN ({_HAB})",
                "DELETE FROM habilitaciones.habilitacion_historial "
                f"WHERE habilitacion_id IN ({_HAB})",
                f"DELETE FROM habilitaciones.habilitacion WHERE solicitud_id IN ({_SOL})",
                "UPDATE habilitaciones.solicitud SET unificada_en_id = NULL "
                "WHERE razon_social LIKE 'PRUEBA-%'",
                f"DELETE FROM habilitaciones.solicitud_archivo WHERE solicitud_id IN ({_SOL})",
                f"DELETE FROM habilitaciones.solicitud_historial WHERE solicitud_id IN ({_SOL})",
                "DELETE FROM habilitaciones.solicitud WHERE razon_social LIKE 'PRUEBA-%'",
                "DELETE FROM habilitaciones.calle WHERE nombre LIKE 'PRUEBA-%'",
                "DELETE FROM habilitaciones.requisito WHERE texto LIKE 'PRUEBA-%'",
                "DELETE FROM habilitaciones.rubro WHERE nombre ILIKE 'PRUEBA-%'",
                "DELETE FROM habilitaciones.documento_requerido WHERE nombre LIKE 'PRUEBA-%'",
                "DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test' "
                "AND oficina_codigo LIKE 'PRBH%'",
                "DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRBH%'",
            )
        ]
    )


@pytest.fixture
def correo() -> CorreoDePrueba:
    return CorreoDePrueba()


@pytest.fixture
def cliente(correo: CorreoDePrueba) -> Iterator[TestClient]:
    cfg = _sql([("SELECT row_to_json(c) FROM habilitaciones.configuracion c", {})])[0][0][0]
    activos = _sql([("SELECT id FROM habilitaciones.documento_requerido WHERE activo", {})])[0]
    correlativo = _sql(
        [("SELECT anio, ultimo FROM habilitaciones.correlativo WHERE anio = :a", {"a": HOY.year})]
    )[0]
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    app.dependency_overrides[get_correo] = lambda: correo
    with TestClient(app) as c:
        yield c
    _limpiar()
    columnas = [k for k in cfg if k != "id"]
    _sql(
        [
            (
                "UPDATE habilitaciones.configuracion SET "
                + ", ".join(f"{k} = :{k}" for k in columnas),
                {k: cfg[k] for k in columnas},
            ),
            ("UPDATE habilitaciones.documento_requerido SET activo = false", {}),
            (
                "UPDATE habilitaciones.documento_requerido SET activo = true WHERE id = ANY(:ids)",
                {"ids": [r[0] for r in activos]},
            ),
        ]
        + (
            [
                (
                    "UPDATE habilitaciones.correlativo SET ultimo = :u WHERE anio = :a",
                    {"a": HOY.year, "u": correlativo[0][1]},
                )
            ]
            if correlativo
            else [("DELETE FROM habilitaciones.correlativo WHERE anio = :a", {"a": HOY.year})]
        )
    )


def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode()


def _oficinas(c: TestClient) -> None:
    for codigo, nombre, quien in (
        ("PRBHC", "PRUEBA-Comercio", "comercio"),
        ("PRBHQ", "PRUEBA-Consulta hab", "consultah"),
    ):
        r = c.post(f"{CONFIG}/oficinas", json={"codigo": codigo, "nombre": nombre}, headers=_mesa())
        assert r.status_code == 201, r.text
        r = c.post(
            f"{CONFIG}/integrantes",
            json={"oficina_codigo": codigo, "email": f"{quien}@prueba.test", "nombre": quien},
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text


def _config(c: TestClient, quien: dict[str, str], **cambios: Any) -> int:
    actual = c.get(f"{API}/configuracion", headers=_admin()).json()
    cuerpo = {
        k: actual[k]
        for k in ("oficina_comercio", "oficinas_consulta", "parametros", "plantilla_decreto")
    }
    cuerpo["firmante"] = actual["firmante"]
    parametros = cambios.pop("parametros", {})
    cuerpo["parametros"] = {**actual["parametros"], **parametros}
    cuerpo.update(cambios)
    return c.put(f"{API}/configuracion", json=cuerpo, headers=quien).status_code


def _formulario(documentos: list[dict[str, Any]], **cambios: Any) -> dict[str, Any]:
    cuerpo: dict[str, Any] = {
        "titular_nombre": "Ana",
        "titular_apellido": "PRUEBA",
        "dni": "30123456",
        "razon_social": "PRUEBA-Almacén SRL",
        "nombre_fantasia": "PRUEBA-Almacén Don Pepe",
        "calle": "PRUEBA-Calle Uno",
        "numero": "123",
        "nomenclatura_catastral": "041234567890",
        "rubro": "PRUEBA-Almacén",
        "telefono": "264 400-0000",
        "email": "titular@prueba.test",
        "archivos": [
            {"documento_id": d["id"], "nombre_archivo": "papel.pdf", "contenido_base64": _b64(PDF)}
            for d in documentos
        ],
    }
    cuerpo.update(cambios)
    return cuerpo


def _id_solicitud(c: TestClient, razon: str) -> str:
    filas = c.post(f"{API}/solicitudes/buscar", json={"q": razon}, headers=_de("comercio")).json()
    assert len(filas) == 1, filas
    return str(filas[0]["id"])


def test_habilitacion_completa(cliente: TestClient, correo: CorreoDePrueba) -> None:
    c = cliente
    com = _de("comercio")
    _oficinas(c)

    # --- Permisos y configuración -------------------------------------------------------------
    assert c.post(f"{API}/solicitudes/buscar", json={}, headers=com).status_code == 403
    assert c.get(f"{API}/acceso", headers=_admin()).json()["opera"]
    assert _config(c, _admin(), oficina_comercio="NOEXISTE") == 422
    assert _config(c, _admin(), oficina_comercio="PRBHC", oficinas_consulta=["PRBHQ"]) == 200
    acc = c.get(f"{API}/acceso", headers=_de("consultah")).json()
    assert acc["ve"] and not acc["opera"]
    assert not c.get(f"{API}/acceso", headers=_de("pide")).json()["ve"]
    # Comercio cambia plazos pero no oficinas; la consulta no cambia nada.
    assert _config(c, com, oficinas_consulta=[]) == 403
    assert _config(c, _de("consultah"), parametros={"provisoria_dias": 20}) == 403
    assert _config(c, com, parametros={"provisoria_dias": 0}) == 422
    assert _config(c, com, plantilla_decreto="Decreto {numero} con {cuit} desconocido") == 422
    assert _config(c, com, firmante="PRUEBA Intendente", parametros={"provisoria_dias": 15}) == 200

    # --- Listas ---------------------------------------------------------------------------------
    r = c.post(f"{API}/callejero", json={"nombre": "PRUEBA-Calle Uno"}, headers=com)
    assert r.status_code == 201, r.text
    assert c.post(
        f"{API}/callejero", json={"nombre": "prueba-calle uno"}, headers=com
    ).status_code == (409)
    r = c.post(
        f"{API}/calles/importar",
        json={"texto": "PRUEBA-Calle Dos\nPRUEBA-Calle Uno\n\nPRUEBA-Calle Tres"},
        headers=com,
    )
    assert r.json() == {"agregadas": 2, "repetidas": 1}, r.text
    assert c.post(
        f"{API}/callejero", json={"nombre": "X"}, headers=_de("consultah")
    ).status_code == (403)
    r = c.post(f"{API}/rubros", json={"nombre": "PRUEBA-Almacén"}, headers=com)
    assert r.status_code == 201, r.text
    rubro = r.json()["id"]
    # El mismo rubro escrito de otra forma queda guardado, pero el vecino lo ve una sola vez.
    otro = c.post(f"{API}/rubros", json={"nombre": "prueba-almacen"}, headers=com)
    assert otro.status_code == 201, otro.text
    r = c.post(
        f"{API}/rubros/{rubro}/requisitos",
        json={"texto": "PRUEBA-Libreta sanitaria"},
        headers=com,
    )
    assert r.status_code == 201, r.text
    r = c.post(
        f"{API}/documentos",
        json={"nombre": "PRUEBA-Papel extra", "obligatorio": False, "orden": 99},
        headers=com,
    )
    assert r.status_code == 201, r.text

    # --- Formulario público ---------------------------------------------------------------------
    req = c.get(f"{PUB}/requisitos").json()
    assert "PRUEBA-Calle Uno" in req["calles"]
    almacen = next(x for x in req["rubros"] if x["nombre"] == "PRUEBA-Almacén")
    assert almacen["requisitos"] == ["PRUEBA-Libreta sanitaria"]
    assert "prueba-almacen" not in [x["nombre"] for x in req["rubros"]]
    obligatorios = [d for d in req["documentos"] if d["obligatorio"]]
    assert obligatorios, "La migración carga los papeles de suite-tarjeta"

    # Validaciones: calle fuera de la lista, falta un papel obligatorio, archivo que no es PDF/foto.
    r = c.post(f"{PUB}/solicitud", json=_formulario(obligatorios, calle="Otra"))
    assert r.status_code == 422, r.text
    r = c.post(f"{PUB}/solicitud", json=_formulario(obligatorios[1:]))
    assert r.status_code == 422, r.text
    malo = _formulario(obligatorios)
    malo["archivos"][0]["contenido_base64"] = _b64(b"MZ ejecutable")
    assert c.post(f"{PUB}/solicitud", json=malo).status_code == 422
    # Un robot que llena el campo oculto recibe la misma respuesta y no se guarda nada.
    r = c.post(f"{PUB}/solicitud", json=_formulario(obligatorios, apodo="bot"))
    assert r.status_code == 202
    assert not correo.enviados

    r = c.post(f"{PUB}/solicitud", json=_formulario(obligatorios))
    assert r.status_code == 202, r.text
    token = correo.ultimo_enlace("titular@prueba.test")
    seg = c.get(f"{PUB}/seguimiento/{token}").json()
    assert seg["estado"] == "RECIBIDA" and not seg["puede_completar"]
    assert seg["nombre"] == "PRUEBA-Almacén Don Pepe" and seg["habilitacion"] is None
    assert "dni" not in seg and "email" not in seg
    assert c.get(f"{PUB}/seguimiento/otro-token").status_code == 404

    # --- Bandeja de solicitudes ----------------------------------------------------------------
    sid = _id_solicitud(c, "PRUEBA-Almacén SRL")
    assert c.post(f"{API}/solicitudes/buscar", json={}, headers=_de("consultah")).status_code == 200
    ficha = c.get(f"{API}/solicitudes/{sid}", headers=_de("consultah")).json()
    assert ficha["requisitos_rubro"] == ["PRUEBA-Libreta sanitaria"]
    assert len(ficha["archivos"]) == len(obligatorios)
    arch = c.get(f"{API}/archivos/{ficha['archivos'][0]['id']}", headers=com)
    assert arch.status_code == 200 and arch.content == PDF
    assert c.get(
        f"{API}/archivos/{ficha['archivos'][0]['id']}", headers=_de("pide")
    ).status_code == (403)
    assert c.post(f"{API}/solicitudes/{sid}/tomar", headers=_de("consultah")).status_code == 403
    assert c.post(f"{API}/solicitudes/{sid}/tomar", headers=com).json()["tomada_por"]

    estado = f"{API}/solicitudes/{sid}/estado"
    # Recibida no salta a aprobada; «falta documentación» exige decir qué falta.
    assert c.post(estado, json={"estado": "APROBADA"}, headers=com).status_code == 422
    assert c.post(estado, json={"estado": "FALTA_DOCUMENTACION"}, headers=com).status_code == 422
    # Código que la persona anotó en el sitio de Comercio: sigue sirviendo aunque cambie el enlace.
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET codigo_hash = "
                "encode(sha256('SOL-PRUE-BA22'), 'hex'), codigo_vence_en = now() + '1 day' "
                "WHERE id = :id",
                {"id": sid},
            )
        ]
    )
    viejo = correo.ultimo_enlace("titular@prueba.test")
    r = c.post(
        estado,
        json={"estado": "FALTA_DOCUMENTACION", "motivo": "La boleta está ilegible."},
        headers=com,
    )
    assert r.status_code == 200, r.text
    token = correo.ultimo_enlace("titular@prueba.test")
    assert c.get(f"{PUB}/seguimiento/{viejo}").status_code == 404
    assert c.get(f"{PUB}/seguimiento/SOL-PRUE-BA22").json()["puede_completar"]
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET codigo_vence_en = now() WHERE id = :id",
                {"id": sid},
            )
        ]
    )
    assert c.get(f"{PUB}/seguimiento/SOL-PRUE-BA22").status_code == 404
    seg = c.get(f"{PUB}/seguimiento/{token}").json()
    assert seg["puede_completar"] and "ilegible" in seg["motivo"]
    r = c.post(
        f"{PUB}/seguimiento/{token}/archivos",
        json={
            "archivos": [
                {
                    "documento_id": obligatorios[0]["id"],
                    "nombre_archivo": "nueva.jpg",
                    "contenido_base64": _b64(JPG),
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    ficha = c.get(f"{API}/solicitudes/{sid}", headers=com).json()
    assert ficha["fila"]["estado"] == "EN_REVISION"
    # Reemplazó el papel: sigue habiendo uno vigente por documento.
    assert len(ficha["archivos"]) == len(obligatorios)
    # Ya no tiene papeles pendientes.
    assert c.post(f"{PUB}/seguimiento/{token}/archivos", json={"archivos": []}).status_code == 422

    # Provisoria solo sobre una aprobada.
    assert c.post(f"{API}/solicitudes/{sid}/provisoria", headers=com).status_code == 422
    assert c.post(estado, json={"estado": "APROBADA"}, headers=com).status_code == 200
    assert "aprobada" in correo.para("titular@prueba.test")[-1].texto
    assert c.post(
        estado, json={"estado": "RECHAZADA", "motivo": "x" * 10}, headers=com
    ).status_code == (422)

    # --- Provisoria ----------------------------------------------------------------------------
    assert (
        c.post(f"{API}/solicitudes/{sid}/provisoria", headers=_de("consultah")).status_code == 403
    )
    r = c.post(f"{API}/solicitudes/{sid}/provisoria", headers=com)
    assert r.status_code == 200, r.text
    h = r.json()
    hid = h["id"]
    assert h["estado"] == "PROVISORIA" and h["alerta"] == "INSPECCION_PENDIENTE"
    assert c.post(f"{API}/solicitudes/{sid}/provisoria", headers=com).status_code in (409, 422)
    assert h["codigo"] in correo.para("titular@prueba.test")[-1].texto
    bandeja = c.get(f"{API}", headers=com).json()
    assert hid in [x["id"] for x in bandeja]

    # Verificación pública: datos mínimos, acepta el código sin guiones.
    v = c.get(f"{PUB}/verificar/{h['codigo'].replace('-', '').lower()}").json()
    assert v["vigente"] and v["tipo"] == "Provisoria" and v["nombre"] == "PRUEBA-Almacén Don Pepe"
    assert c.get(f"{PUB}/verificar/HAB-ZZZZ-ZZZZ").status_code == 404

    # --- Prórroga (una sola, con motivo) ---------------------------------------------------------
    pro = f"{API}/{hid}/prorroga"
    assert c.post(pro, json={"motivo": ""}, headers=com).status_code == 422
    r = c.post(pro, json={"motivo": "PRUEBA espera de inspección"}, headers=com)
    assert r.status_code == 200, r.text
    assert c.post(pro, json={"motivo": "PRUEBA otra vez"}, headers=com).status_code == 422

    # --- Inspección -----------------------------------------------------------------------------
    insp = f"{API}/{hid}/inspecciones"
    base = {"fecha": HOY.isoformat(), "inspector": "PRUEBA Inspector"}
    assert c.post(f"{API}/{hid}/definitiva", headers=com).status_code == 422  # falta inspección
    r = c.post(
        insp,
        json={**base, "conforme": False, "observaciones": "PRUEBA falta matafuego"},
        headers=com,
    )
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "CON_OBSERVACIONES" and r.json()["subsanar_hasta"]
    esperan = c.get(f"{API}/inspecciones", headers=com).json()["esperan"]
    assert hid in {h["id"] for h in esperan}
    assert c.post(insp, json={**base, "conforme": False}, headers=com).status_code == 422
    r = c.post(
        insp,
        json={
            **base,
            "conforme": True,
            "acta_nombre": "acta.pdf",
            "acta_base64": _b64(PDF),
        },
        headers=com,
    )
    assert r.status_code == 200, r.text
    assert r.json()["alerta"] == "LISTA_DEFINITIVA"
    f = c.get(f"{API}/{hid}", headers=_de("consultah")).json()
    assert len(f["inspecciones"]) == 2 and f["definitiva"] is None
    acta = next(i for i in f["inspecciones"] if i["conforme"])
    assert c.get(f"{API}/inspecciones/{acta['id']}/acta", headers=com).content == PDF

    # En la lista de inspecciones están las dos y ya no espera otra.
    todas = c.get(f"{API}/inspecciones", headers=_de("consultah")).json()
    hechas = [i for i in todas["hechas"] if i["habilitacion_id"] == hid]
    assert [(i["conforme"], i["tiene_acta"]) for i in hechas] == [(True, True), (False, False)]
    assert hid not in {h["id"] for h in todas["esperan"]}
    assert c.get(f"{API}/inspecciones", headers=_de("ajeno")).status_code == 403

    # --- Definitiva y decreto -------------------------------------------------------------------
    r = c.post(f"{API}/{hid}/definitiva", headers=com)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "DEFINITIVA" and r.json()["vence_el"] is None
    numero = random.randint(900_000, 989_999)
    dec = {"numero": numero, "fecha": HOY.isoformat(), "firmante": "PRUEBA Intendente"}
    assert c.post(f"{API}/{hid}/decretos", json=dec, headers=_de("consultah")).status_code == 403
    r = c.post(f"{API}/{hid}/decretos", json=dec, headers=com)
    assert r.status_code == 201, r.text
    # Uno solo vigente; el número no se repite.
    assert c.post(
        f"{API}/{hid}/decretos", json={**dec, "numero": numero + 1}, headers=com
    ).status_code == (422)
    f = c.get(f"{API}/{hid}", headers=com).json()
    d1 = f["decretos"][0]
    assert d1["numero"] == f"{numero}/{HOY.year}"
    imprimible = c.get(f"{API}/decretos/{d1['id']}", headers=com).json()
    assert imprimible["texto"].startswith(f"DECRETO N.º {numero}/{HOY.year}")
    assert "PRUEBA-Almacén Don Pepe" in imprimible["texto"]
    # Corregir: uno nuevo que deja sin efecto al anterior (los dos quedan).
    r = c.post(
        f"{API}/{hid}/decretos",
        json={**dec, "numero": numero, "deja_sin_efecto_id": d1["id"]},
        headers=com,
    )
    assert r.status_code == 409, r.text
    r = c.post(
        f"{API}/{hid}/decretos",
        json={**dec, "numero": numero + 1, "deja_sin_efecto_id": d1["id"]},
        headers=com,
    )
    assert r.status_code == 201, r.text
    f = c.get(f"{API}/{hid}", headers=com).json()
    assert len(f["decretos"]) == 2 and sum(d["sin_efecto"] for d in f["decretos"]) == 1

    # Certificado con QR hacia la verificación pública.
    cert = c.get(f"{API}/{hid}/certificado", headers=com).json()
    assert cert["tipo"] == "Definitiva" and "<svg" in cert["qr_svg"]
    assert cert["url_verificacion"].endswith(f"codigo={h['codigo']}")
    assert c.get(f"{PUB}/verificar/{h['codigo']}").json()["tipo"] == "Definitiva"

    # --- Baja con decreto ------------------------------------------------------------------------
    baja = {
        "motivo": "PRUEBA cierre del local",
        "numero": numero + 2,
        "fecha": HOY.isoformat(),
        "firmante": "PRUEBA Intendente",
    }
    assert c.post(f"{API}/{hid}/baja", json={**baja, "motivo": ""}, headers=com).status_code == 422
    r = c.post(f"{API}/{hid}/baja", json=baja, headers=com)
    assert r.status_code == 201, r.text
    v = c.get(f"{PUB}/verificar/{h['codigo']}").json()
    assert not v["vigente"] and v["estado"] == "SIN_EFECTO"
    assert "dada de baja" in correo.para("titular@prueba.test")[-1].texto
    seg = c.get(f"{PUB}/seguimiento/{token}").json()
    assert seg["habilitacion"]["estado"] == "SIN_EFECTO"

    # Auditoría: cada paso quedó registrado.
    acciones = {
        fila[0]
        for fila in _sql(
            [
                (
                    "SELECT accion FROM auditoria.evento WHERE accion LIKE 'habilitaciones.%' "
                    "AND entidad_id = ANY(:ids)",
                    {"ids": [sid, hid]},
                )
            ]
        )[0]
    }
    assert {
        "habilitaciones.solicitud_presentada",
        "habilitaciones.solicitud_estado",
        "habilitaciones.solicitud_completada",
    } <= acciones


def test_carga_manual_sin_papeles(cliente: TestClient, correo: CorreoDePrueba) -> None:
    c = cliente
    _oficinas(c)
    assert _config(c, _admin(), oficina_comercio="PRBHC", oficinas_consulta=["PRBHQ"]) == 200
    com = _de("comercio")
    # Sin calles ni rubros cargados no se exige elegir de la lista... salvo que la lista tenga
    # alguno: cargamos uno y probamos con ese.
    c.post(f"{API}/callejero", json={"nombre": "PRUEBA-Calle Manual"}, headers=com)
    c.post(f"{API}/rubros", json={"nombre": "PRUEBA-Kiosco"}, headers=com)
    cuerpo = _formulario(
        [],
        razon_social="PRUEBA-Kiosco Manual",
        nombre_fantasia="",
        calle="PRUEBA-Calle Manual",
        rubro="PRUEBA-Kiosco",
        email="manual@prueba.test",
    )
    assert c.post(f"{API}/solicitudes", json=cuerpo, headers=_de("consultah")).status_code == 403
    r = c.post(f"{API}/solicitudes", json=cuerpo, headers=com)
    assert r.status_code == 201, r.text
    assert r.json()["origen"] == "MANUAL" and r.json()["estado"] == "RECIBIDA"
    assert correo.ultimo_enlace("manual@prueba.test")
    # El público, en cambio, sí debe adjuntar los obligatorios.
    assert c.post(f"{PUB}/solicitud", json=cuerpo).status_code == 422


def _unificar(c: TestClient, queda: str, *otras: str, quien: str = "comercio") -> Any:
    return c.post(
        f"{API}/solicitudes/{queda}/unificar",
        json={"repetidas": list(otras)},
        headers=_de(quien),
    )


def test_unificar_repetidas_y_separar(
    cliente: TestClient, correo: CorreoDePrueba, capsys: pytest.CaptureFixture[str]
) -> None:
    c = cliente
    _oficinas(c)
    assert _config(c, _admin(), oficina_comercio="PRBHC", oficinas_consulta=["PRBHQ"]) == 200
    com = _de("comercio")
    c.post(f"{API}/callejero", json={"nombre": "PRUEBA-Calle Repetida"}, headers=com)
    c.post(f"{API}/rubros", json={"nombre": "PRUEBA-Peluquería"}, headers=com)
    papeles = c.get(f"{API}/documentos", headers=com).json()[:2]

    def cargar(razon: str, documentos: list[dict[str, Any]], dni: str = "30999111") -> str:
        r = c.post(
            f"{API}/solicitudes",
            json=_formulario(
                documentos,
                razon_social=razon,
                nombre_fantasia="",
                calle="PRUEBA-Calle Repetida",
                rubro="PRUEBA-Peluquería",
                dni=dni,
                email=f"{razon.lower()}@prueba.test",
            ),
            headers=com,
        )
        assert r.status_code == 201, r.text
        return str(r.json()["id"])

    def ficha(id_: str) -> dict[str, Any]:
        r = c.get(f"{API}/solicitudes/{id_}", headers=com)
        assert r.status_code == 200, r.text
        return dict(r.json())

    def bandeja() -> dict[str, dict[str, Any]]:
        filas = c.post(f"{API}/solicitudes/buscar", json={}, headers=com).json()
        return {f["id"]: f for f in filas}

    def abiertas() -> int:
        return int(c.get(f"{API}/panel", headers=com).json()["solicitudes_abiertas"])

    uno, dos = cargar("PRUEBA-Rep1", papeles[:1]), cargar("PRUEBA-Rep2", papeles)
    tres, ajena = cargar("PRUEBA-Rep3", []), cargar("PRUEBA-Ajena", [], dni="30999222")
    codigos = {uno: "SOL-PRBA-2222", dos: "SOL-PRBA-3333", tres: "SOL-PRBA-4444"}
    for id_, codigo in codigos.items():
        _sql(
            [
                (
                    "UPDATE habilitaciones.solicitud SET codigo_hash = "
                    "encode(sha256(convert_to(:c, 'UTF8')), 'hex'), "
                    "codigo_vence_en = now() + interval '1 day' WHERE id = :i",
                    {"c": codigo, "i": id_},
                )
            ]
        )
    enlace = correo.ultimo_enlace("prueba-rep1@prueba.test")
    enviados, antes = len(correo.enviados), abiertas()
    assert {i for i, f in bandeja().items() if f["posible_repetida"]} >= {uno, dos, tres}
    assert not bandeja()[ajena]["posible_repetida"]
    assert {r["id"] for r in ficha(dos)["repetidas"]} == {uno, tres}

    # --- Lo que no se puede ---
    assert _unificar(c, dos, uno, quien="consultah").status_code == 403
    r = _unificar(c, dos, uno, ajena)
    assert r.status_code == 422 and "mismo titular" in r.text
    assert _unificar(c, dos, dos).status_code == 422
    assert _unificar(c, dos, "00000000-0000-4000-8000-000000000000").status_code == 404
    assert ficha(uno)["unificada_en"] is None, "un rechazo no deja nada a medias"

    # --- Desde el servidor: probar no guarda; con otro titular, corta ---
    assert unificar_codigos.main(["--por", "PRUEBA", *codigos.values()]) == 0
    salida = capsys.readouterr().out
    assert "Queda SOL-PRBA-3333 con 3 papeles" in salida and "no se guardó" in salida
    assert ficha(uno)["unificada_en"] is None
    _sql([("UPDATE habilitaciones.solicitud SET dni = '1' WHERE id = :i", {"i": tres})])
    assert unificar_codigos.main(["--por", "PRUEBA", "--aplicar", *codigos.values()]) == 1
    assert "mismo titular" in capsys.readouterr().err
    assert ficha(uno)["unificada_en"] is None
    _sql([("UPDATE habilitaciones.solicitud SET dni = '30999111' WHERE id = :i", {"i": tres})])
    assert unificar_codigos.main(["--por", "PRUEBA", "--aplicar", *codigos.values()]) == 0
    assert unificar_codigos.main(["--por", "PRUEBA", "--aplicar", *codigos.values()]) == 1

    # --- Queda una, con todo ---
    f = ficha(dos)
    assert [u["id"] for u in f["unificadas"]] == [uno, tres]
    assert len(f["archivos"]) == 3 and sum(bool(a["solicitud"]) for a in f["archivos"]) == 1
    assert sum("La cargó el municipio" in h["detalle"] for h in f["historial"]) == 3
    assert f["repetidas"] == []
    vistas = bandeja()
    assert dos in vistas and uno not in vistas and tres not in vistas
    assert abiertas() == antes - 2
    assert len(correo.enviados) == enviados, "no se avisa por correo"
    r = c.post(f"{API}/solicitudes/buscar", json={"q": "PRUEBA-Rep1"}, headers=com).json()
    assert [x["unificada"] for x in r] == [True], "buscándola, aparece"
    numero = f["fila"]["numero"]
    assert c.get(f"{PUB}/seguimiento/{enlace}").json()["numero"] == numero
    for codigo in codigos.values():
        s = c.get(f"/api/v1/sitio-comercio/solicitudes/seguimiento/{codigo}")
        assert s.status_code == 200 and s.json()["codigo"] == codigo
        assert len(s.json()["documentos"]) == 3

    # --- El trámite sigue solo en la que queda ---
    assert ficha(uno)["pasos"] == [] and ficha(uno)["unificada_en"]["id"] == dos
    for ruta, cuerpo in (("tomar", None), ("estado", {"estado": "EN_REVISION"})):
        r = c.post(f"{API}/solicitudes/{uno}/{ruta}", json=cuerpo, headers=com)
        assert r.status_code == 422, r.text
    assert _unificar(c, uno, tres).status_code == 422

    # --- Volver atrás ---
    assert c.post(f"{API}/solicitudes/{uno}/separar", headers=_de("consultah")).status_code == 403
    assert c.post(f"{API}/solicitudes/{uno}/separar", headers=com).status_code == 200
    assert c.post(f"{API}/solicitudes/{uno}/separar", headers=com).status_code == 422
    assert uno in bandeja() and len(ficha(uno)["archivos"]) == 1
    assert len(ficha(dos)["archivos"]) == 2 and abiertas() == antes - 1

    # --- Aprobada con los papeles de la otra: ya no se separa ---
    for estado in ("EN_REVISION", "APROBADA"):
        r = c.post(f"{API}/solicitudes/{dos}/estado", json={"estado": estado}, headers=com)
        assert r.status_code == 200, r.text
    assert c.post(f"{API}/solicitudes/{tres}/separar", headers=com).status_code == 422
    acciones = {
        f[0]
        for f in _sql([("SELECT accion FROM auditoria.evento WHERE entidad_id = :i", {"i": uno})])[
            0
        ]
    }
    assert {"habilitaciones.solicitud_unificada", "habilitaciones.solicitud_separada"} <= acciones
