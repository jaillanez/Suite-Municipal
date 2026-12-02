"""Registro de proveedores de punta a punta contra PostgreSQL real.

Recorre: requisitos públicos, presentación con papeles, correo con enlace, seguimiento, revisión
(observar, corregir, inscribir, suspender, rechazar), permisos y la regla "solo un inscripto puede
venderle al municipio". Datos de prueba identificables: nombres "PRUEBA-", correos @prueba.test y
CUIT generados al azar con dígito verificador válido. El correo no sale: se captura en memoria.
"""

from __future__ import annotations

import base64
import random
import re
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from municipal.modules.proveedores.domain.cuit import digito_verificador
from municipal.shared.domain.tiempo import hoy_local
from municipal.shared.infrastructure.correo import Mensaje, get_correo
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
PUBLICO = "/api/v1/publico/proveedores"
INTERNO = "/api/v1/proveedores"
PDF = b"%PDF-1.4\n% documento de prueba\n%%EOF\n"


class CorreoDePrueba:
    def __init__(self) -> None:
        self.enviados: list[Mensaje] = []

    def enviar(self, mensaje: Mensaje) -> bool:
        self.enviados.append(mensaje)
        return True

    def ultimo_enlace(self, destinatario: str) -> str:
        for m in reversed(self.enviados):
            if m.destinatario == destinatario:
                encontrado = re.search(r"/proveedores/seguimiento/(\S+)", m.texto)
                assert encontrado, m.texto
                return encontrado.group(1)
        raise AssertionError(f"No llegó correo a {destinatario}")


@pytest.fixture
def correo() -> CorreoDePrueba:
    return CorreoDePrueba()


@pytest.fixture
def cliente(correo: CorreoDePrueba) -> Iterator[TestClient]:
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    app.dependency_overrides[get_correo] = lambda: correo
    with TestClient(app) as c:
        yield c


def _auth(roles: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {emitir(CFG, roles)}"}


ADMIN = ["administrador", "usuario"]
REVISOR = ["registro_proveedores"]


def _cuit() -> str:
    while True:
        base = random.choice(["20", "27", "30"]) + f"{random.randrange(10**8):08d}"
        dv = digito_verificador(base)
        if dv >= 0:
            return f"{base}{dv}"


@pytest.fixture
def config_prueba(cliente: TestClient) -> Iterator[dict[str, str]]:
    """Crea un papel obligatorio con vencimiento y un rubro, de prueba, y al final los desactiva
    (la app no borra): así no quedan pedidos en el formulario de la base de desarrollo."""
    sufijo = uuid.uuid4().hex[:8]
    doc = cliente.post(
        f"{INTERNO}/documentos-requeridos",
        json={
            "nombre": f"PRUEBA-{sufijo} constancia",
            "descripcion": "",
            "obligatorio": True,
            "exige_vencimiento": True,
        },
        headers=_auth(ADMIN),
    )
    assert doc.status_code == 201, doc.text
    rubro = cliente.post(
        f"{INTERNO}/rubros", json={"nombre": f"PRUEBA-{sufijo} rubro"}, headers=_auth(ADMIN)
    )
    assert rubro.status_code == 201, rubro.text
    yield {"documento": doc.json()["id"], "rubro": rubro.json()["id"]}
    d = doc.json()
    cliente.put(
        f"{INTERNO}/documentos-requeridos/{d['id']}",
        json={
            **{k: d[k] for k in ("nombre", "descripcion", "obligatorio")},
            "exige_vencimiento": True,
            "activo": False,
        },
        headers=_auth(ADMIN),
    )
    cliente.put(
        f"{INTERNO}/rubros/{rubro.json()['id']}",
        json={"nombre": rubro.json()["nombre"], "activo": False},
        headers=_auth(ADMIN),
    )


def _archivos(cliente: TestClient, contenido: bytes = PDF) -> list[dict[str, Any]]:
    """Un archivo por cada papel obligatorio activo (puede haber otros de pruebas anteriores)."""
    req = cliente.get(f"{PUBLICO}/requisitos").json()
    vence = (date.today() + timedelta(days=200)).isoformat()
    return [
        {
            "documento_id": d["id"],
            "nombre_archivo": "constancia.pdf",
            "contenido_base64": base64.b64encode(contenido).decode(),
            "vencimiento": vence if d["exige_vencimiento"] else None,
        }
        for d in req["documentos"]
        if d["obligatorio"]
    ]


def _formulario(
    cliente: TestClient, rubro: str, cuit: str, email: str, **cambios: Any
) -> dict[str, Any]:
    datos: dict[str, Any] = {
        "cuit": cuit,
        "razon_social": "PRUEBA Proveedor SRL",
        "nombre_fantasia": "PRUEBA Ferretería",
        "domicilio_fiscal": "Calle Ficticia 123",
        "localidad": "Rivadavia",
        "provincia": "San Juan",
        "codigo_postal": "5400",
        "telefono": "264-000-0000",
        "email": email,
        "condicion_iva": "responsable_inscripto",
        "ingresos_brutos": "000-000000-0",
        "rubros": [rubro],
        "archivos": _archivos(cliente),
    }
    datos.update(cambios)
    return datos


def _email() -> str:
    return f"prueba-{uuid.uuid4().hex[:8]}@prueba.test"


def test_requisitos_publicos_muestran_lo_configurado(
    cliente: TestClient, config_prueba: dict[str, str]
) -> None:
    r = cliente.get(f"{PUBLICO}/requisitos")
    assert r.status_code == 200
    cuerpo = r.json()
    assert config_prueba["documento"] in {d["id"] for d in cuerpo["documentos"]}
    assert config_prueba["rubro"] in {x["id"] for x in cuerpo["rubros"]}
    assert {c["valor"] for c in cuerpo["condiciones_iva"]} >= {"monotributo"}


def test_validaciones_del_formulario(cliente: TestClient, config_prueba: dict[str, str]) -> None:
    rubro, email = config_prueba["rubro"], _email()
    casos: list[tuple[dict[str, Any], str]] = [
        ({"cuit": "20-12345678-5"}, "CUIT"),
        ({"email": "sin-arroba"}, "correo"),
        ({"rubros": []}, "rubro"),
        ({"archivos": []}, "adjuntá"),
        ({"condicion_iva": "otra"}, "IVA"),
    ]
    for cambio, texto in casos:
        formulario = _formulario(cliente, rubro, _cuit(), email)
        formulario.update(cambio)
        r = cliente.post(f"{PUBLICO}/inscripcion", json=formulario)
        assert r.status_code == 422, (cambio, r.text)
        assert texto in r.json()["mensaje"], (cambio, r.json())

    no_pdf = _formulario(cliente, rubro, _cuit(), email)
    no_pdf["archivos"][0]["contenido_base64"] = base64.b64encode(b"MZ ejecutable").decode()
    r = cliente.post(f"{PUBLICO}/inscripcion", json=no_pdf)
    assert r.status_code == 422 and "PDF, JPG o PNG" in r.json()["mensaje"]

    vencido = _formulario(cliente, rubro, _cuit(), email)
    for a in vencido["archivos"]:
        if a["vencimiento"]:
            a["vencimiento"] = (hoy_local(CFG.municipio_timezone) - timedelta(days=1)).isoformat()
    r = cliente.post(f"{PUBLICO}/inscripcion", json=vencido)
    assert r.status_code == 422 and "vencido" in r.json()["mensaje"]


def test_recorrido_completo(
    cliente: TestClient, correo: CorreoDePrueba, config_prueba: dict[str, str]
) -> None:
    rubro, cuit, email = config_prueba["rubro"], _cuit(), _email()

    # 1. Presenta: recibe un correo con el enlace de seguimiento.
    r = cliente.post(f"{PUBLICO}/inscripcion", json=_formulario(cliente, rubro, cuit, email))
    assert r.status_code == 202, r.text
    mensaje_recibida = r.json()["mensaje"]
    token = correo.ultimo_enlace(email)
    seg = cliente.get(f"{PUBLICO}/seguimiento/{token}").json()
    assert seg["estado"] == "presentada"
    assert seg["puede_corregir"] is False
    assert seg["datos"]["cuit"] == cuit
    assert [x["id"] for x in seg["rubros"]] == [rubro]

    # 2. Mismo CUIT otra vez: misma respuesta, no cambia nada, el aviso va al correo registrado.
    otro_email = _email()
    r = cliente.post(
        f"{PUBLICO}/inscripcion",
        json=_formulario(cliente, rubro, cuit, otro_email, razon_social="PRUEBA Intruso SA"),
    )
    assert r.status_code == 202 and r.json()["mensaje"] == mensaje_recibida
    assert not [m for m in correo.enviados if m.destinatario == otro_email]
    assert cliente.get(f"{PUBLICO}/seguimiento/{token}").status_code == 404  # enlace reemplazado
    token = correo.ultimo_enlace(email)
    assert cliente.get(f"{PUBLICO}/seguimiento/{token}").json()["datos"]["razon_social"] == (
        "PRUEBA Proveedor SRL"
    )

    # 3. Permisos: un usuario común no ve la bandeja; el revisor sí.
    assert cliente.get(INTERNO, headers=_auth(["usuario"])).status_code == 403
    assert cliente.get(INTERNO).status_code == 401
    lista = cliente.get(INTERNO, params={"q": cuit}, headers=_auth(REVISOR)).json()
    assert len(lista["proveedores"]) == 1
    pid = lista["proveedores"][0]["id"]
    det = cliente.get(f"{INTERNO}/{pid}", headers=_auth(REVISOR)).json()
    assert {p["estado"] for p in det["pasos"]} == {"observada", "inscripto", "rechazada"}
    archivo = det["archivos"][0]
    descarga = cliente.get(f"{INTERNO}/{pid}/archivos/{archivo['id']}", headers=_auth(REVISOR))
    assert descarga.status_code == 200 and descarga.content == PDF
    assert descarga.headers["content-type"] == "application/pdf"
    sin_permiso = cliente.get(
        f"{INTERNO}/{pid}/archivos/{archivo['id']}", headers=_auth(["usuario"])
    )
    assert sin_permiso.status_code == 403

    # 4. Observar exige motivo; con motivo, el proveedor recibe el pedido y puede corregir.
    r = cliente.post(
        f"{INTERNO}/{pid}/estado", json={"estado": "observada"}, headers=_auth(REVISOR)
    )
    assert r.status_code == 422
    r = cliente.post(
        f"{INTERNO}/{pid}/estado",
        json={"estado": "observada", "motivo": "La constancia está ilegible."},
        headers=_auth(REVISOR),
    )
    assert r.status_code == 200, r.text
    assert "ilegible" in correo.enviados[-1].texto
    token = correo.ultimo_enlace(email)
    seg = cliente.get(f"{PUBLICO}/seguimiento/{token}").json()
    assert seg["estado"] == "observada" and seg["puede_corregir"] is True
    assert seg["motivo"] == "La constancia está ilegible."

    # 5. Corrige: cambia un dato y reemplaza el papel; vuelve a "presentada".
    nuevo_pdf = b"%PDF-1.4\n% corregido\n%%EOF\n"
    corregido = _formulario(cliente, rubro, cuit, email, telefono="264-111-1111")
    corregido["archivos"] = [
        {**a, "contenido_base64": base64.b64encode(nuevo_pdf).decode()}
        for a in corregido["archivos"]
        if a["documento_id"] == config_prueba["documento"]
    ]
    r = cliente.put(f"{PUBLICO}/seguimiento/{token}", json=corregido)
    assert r.status_code == 200, r.text
    token = correo.ultimo_enlace(email)
    seg = cliente.get(f"{PUBLICO}/seguimiento/{token}").json()
    assert seg["estado"] == "presentada" and seg["datos"]["telefono"] == "264-111-1111"
    vigente = next(a for a in seg["archivos"] if a["documento_id"] == config_prueba["documento"])
    assert vigente["id"] != archivo["id"] or archivo["documento_id"] != config_prueba["documento"]
    # Ya no está observada: no puede corregir otra vez.
    assert cliente.put(f"{PUBLICO}/seguimiento/{token}", json=corregido).status_code == 409

    # 6. Antes de inscribirlo no puede vender; después sí.
    habil = f"{INTERNO}/habilitado/{cuit}"
    assert cliente.get(habil, headers=_auth(REVISOR)).json() == {"habilitado": False}
    r = cliente.post(
        f"{INTERNO}/{pid}/estado", json={"estado": "inscripto"}, headers=_auth(REVISOR)
    )
    assert r.status_code == 200
    assert cliente.get(habil, headers=_auth(REVISOR)).json() == {"habilitado": True}
    assert "aprobada" in correo.enviados[-1].texto

    # 7. Pasos inválidos y suspensión.
    r = cliente.post(
        f"{INTERNO}/{pid}/estado",
        json={"estado": "observada", "motivo": "No corresponde"},
        headers=_auth(REVISOR),
    )
    assert r.status_code == 409
    r = cliente.post(
        f"{INTERNO}/{pid}/estado",
        json={"estado": "suspendido", "motivo": "Prueba de suspensión"},
        headers=_auth(REVISOR),
    )
    assert r.status_code == 200
    assert cliente.get(habil, headers=_auth(REVISOR)).json() == {"habilitado": False}


def test_rechazada_puede_presentarse_de_nuevo(
    cliente: TestClient, correo: CorreoDePrueba, config_prueba: dict[str, str]
) -> None:
    rubro, cuit, email = config_prueba["rubro"], _cuit(), _email()
    assert (
        cliente.post(
            f"{PUBLICO}/inscripcion", json=_formulario(cliente, rubro, cuit, email)
        ).status_code
        == 202
    )
    pid = cliente.get(INTERNO, params={"q": cuit}, headers=_auth(REVISOR)).json()["proveedores"][0][
        "id"
    ]
    r = cliente.post(
        f"{INTERNO}/{pid}/estado",
        json={"estado": "rechazada", "motivo": "Datos inconsistentes"},
        headers=_auth(REVISOR),
    )
    assert r.status_code == 200
    nuevo_email = _email()
    r = cliente.post(f"{PUBLICO}/inscripcion", json=_formulario(cliente, rubro, cuit, nuevo_email))
    assert r.status_code == 202
    token = correo.ultimo_enlace(nuevo_email)
    seg = cliente.get(f"{PUBLICO}/seguimiento/{token}").json()
    assert seg["estado"] == "presentada" and seg["motivo"] == ""


def test_enlace_inventado(cliente: TestClient) -> None:
    r = cliente.get(f"{PUBLICO}/seguimiento/inventado-{uuid.uuid4().hex}")
    assert r.status_code == 404
    assert "no es válido" in r.json()["mensaje"]


def test_rubros_solo_los_administra_un_administrador(cliente: TestClient) -> None:
    r = cliente.post(
        f"{INTERNO}/rubros", json={"nombre": "PRUEBA rubro"}, headers=_auth(["usuario"])
    )
    assert r.status_code == 403
    nombre = f"PRUEBA-{uuid.uuid4().hex[:8]} rubro"
    r = cliente.post(f"{INTERNO}/rubros", json={"nombre": nombre}, headers=_auth(ADMIN))
    assert r.status_code == 201
    rid = r.json()["id"]
    r = cliente.post(f"{INTERNO}/rubros", json={"nombre": nombre.upper()}, headers=_auth(ADMIN))
    assert r.status_code == 409
    r = cliente.put(
        f"{INTERNO}/rubros/{rid}", json={"nombre": nombre, "activo": False}, headers=_auth(ADMIN)
    )
    assert r.status_code == 200 and r.json()["activo"] is False
    publicos = cliente.get(f"{PUBLICO}/requisitos").json()["rubros"]
    assert rid not in {x["id"] for x in publicos}
