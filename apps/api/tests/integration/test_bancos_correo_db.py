"""Correo de liquidaciones contra PostgreSQL real, con un buzón SIMULADO (no se conecta a ningún
correo): configuración con la contraseña cifrada, lectura que filtra por frases y no repite,
bandeja de revisión, adjuntos, permisos y lectura programada.

Datos de prueba identificables: correos `@prueba.test`, servidor `mail.prueba.test`. La
configuración del correo se restaura al terminar; los correos se borran (limpieza de
`test_gasto_db`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import datetime, time
from email.message import EmailMessage
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker

from municipal.config import get_settings
from municipal.modules.bancos.application import correo
from municipal.modules.bancos.infrastructure import imap
from municipal.shared.infrastructure.database import crear_engine
from tests.integration.test_diario_db import _integrantes
from tests.integration.test_gasto_db import (
    _admin,
    _de,
    _sql,
    cliente,  # noqa: F401 (fixture)
)

URL = "/api/v1/bancos/correo"
CLAVE = "clave-ficticia-de-prueba"
COLUMNAS = (
    "servidor, puerto, usuario, clave_cifrada, carpeta, frases, hora, activo, uidvalidity, "
    "ultimo_uid, ultima_lectura_en, ultimo_dia_programado, ultimo_resultado, ultimo_ok, "
    "actualizado_en, actualizado_por"
)


def _correo(n: int, asunto: str, remitente: str = "liquidaciones@prueba.test") -> bytes:
    m = EmailMessage()
    m["From"] = remitente
    m["Subject"] = asunto
    m["Date"] = "Thu, 26 Nov 2026 08:15:00 -0300"
    m["Message-ID"] = f"<prueba-{n}@prueba.test>"
    m.set_content(f"Correo ficticio {n}")
    m.add_attachment(
        b"%PDF-1.4 ficticio", maintype="application", subtype="pdf", filename=f"liq-{n}.pdf"
    )
    return m.as_bytes()


class BuzonFalso:
    """Simula el servidor IMAP con carpetas. Registra con qué datos se lo abrió (para ver la
    contraseña)."""

    carpetas: dict[str, dict[int, bytes]] = {}
    uidvalidity = 1
    abierto_con: list[imap.DatosBuzon] = []
    falla: str | None = None

    def __init__(self, datos: imap.DatosBuzon) -> None:
        if BuzonFalso.falla:
            raise imap.ErrorDeCorreo(BuzonFalso.falla)
        BuzonFalso.abierto_con.append(datos)
        self.actual: dict[int, bytes] = {}

    def elegir(self, carpeta: str) -> int:
        if carpeta not in self.carpetas:
            raise imap.ErrorDeCorreo(f"No existe la carpeta «{carpeta}» en el correo.")
        self.actual = self.carpetas[carpeta]
        return self.uidvalidity

    def uids_desde(self, desde_uid: int | None, dias_atras: int) -> list[int]:
        return sorted(u for u in self.actual if desde_uid is None or u > desde_uid)

    def encabezado(self, uid: int) -> bytes:
        return self.actual[uid].split(b"\n\n", 1)[0]

    def traer(self, uid: int) -> bytes:
        return self.actual[uid]

    def cerrar(self) -> None:
        pass


@pytest.fixture
def buzon(monkeypatch: pytest.MonkeyPatch) -> Iterator[type[BuzonFalso]]:
    monkeypatch.setattr(get_settings(), "cifrado_clave", SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(imap, "abrir_buzon", BuzonFalso)
    BuzonFalso.carpetas = {}
    BuzonFalso.uidvalidity = 1
    BuzonFalso.abierto_con = []
    BuzonFalso.falla = None
    guardada = _sql([(f"SELECT {COLUMNAS} FROM bancos.correo_config WHERE id = 1", {})])[0][0]
    carpetas = _sql([("SELECT nombre, uidvalidity, ultimo_uid FROM bancos.correo_carpeta", {})])[0]
    try:
        yield BuzonFalso
    finally:
        valores = dict(zip([c.strip() for c in COLUMNAS.split(",")], guardada, strict=True))
        sets = ", ".join(f"{k} = :{k}" for k in valores)
        _sql(
            [
                (f"UPDATE bancos.correo_config SET {sets} WHERE id = 1", valores),
                ("DELETE FROM bancos.correo_carpeta", {}),
                *[
                    (
                        "INSERT INTO bancos.correo_carpeta (nombre, uidvalidity, ultimo_uid) "
                        "VALUES (:n, :v, :u)",
                        {"n": n, "v": v, "u": u},
                    )
                    for n, v, u in carpetas
                ],
                ("DELETE FROM bancos.correo_mensaje WHERE remitente LIKE '%prueba.test%'", {}),
            ]
        )


def _config(**cambios: Any) -> dict[str, Any]:
    return {
        "servidor": "mail.prueba.test",
        "puerto": 993,
        "usuario": "rentas@prueba.test",
        "clave": CLAVE,
        "carpetas": "INBOX.PAGO FACIL\nINBOX.RED LINK",
        "frases": "Pago Fácil\nServicio Electrónico de Pago",
        "hora": "07:00",
        "activo": True,
        **cambios,
    }


def test_configuracion_lectura_y_bandeja(
    cliente: TestClient,  # noqa: F811
    buzon: type[BuzonFalso],
) -> None:
    c = cliente
    _integrantes()

    # Configuración: solo Tesorería o un administrador; la contraseña nunca vuelve.
    assert c.put(f"{URL}/config", json=_config(), headers=_de("conta")).status_code == 403
    r = c.put(f"{URL}/config", json=_config(clave=""), headers=_de("tesoreria"))
    if r.status_code == 422:  # la base de prueba todavía no tenía contraseña
        assert "contraseña" in r.json()["mensaje"]
    r = c.put(f"{URL}/config", json=_config(), headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["tiene_clave"] is True and "clave" not in cuerpo
    assert CLAVE not in r.text
    cifrada = _sql([("SELECT clave_cifrada FROM bancos.correo_config WHERE id = 1", {})])[0][0][0]
    assert cifrada and CLAVE not in cifrada
    eventos = _sql(
        [
            (
                "SELECT datos::text FROM auditoria.evento WHERE accion = 'bancos.correo.config' "
                "ORDER BY ocurrido_en DESC LIMIT 1",
                {},
            )
        ]
    )[0]
    assert eventos and CLAVE not in eventos[0][0] and cifrada not in eventos[0][0]
    # Guardar sin contraseña conserva la anterior.
    r = c.put(f"{URL}/config", json=_config(clave=None), headers=_admin())
    assert r.status_code == 200 and r.json()["tiene_clave"] is True
    r = c.get(f"{URL}/config", headers=_de("auditor"))
    assert r.status_code == 200 and r.json()["opera"] is False

    # Probar conexión: entra con la contraseña descifrada.
    buzon.carpetas = {"INBOX.PAGO FACIL": {1: _correo(1, "Liquidación Pago Fácil 26/11")}}
    r = c.post(f"{URL}/probar", headers=_de("tesoreria"))
    assert r.status_code == 200 and "Conexión correcta" in r.json()["mensaje"]
    assert "«INBOX.PAGO FACIL»: 1" in r.json()["mensaje"]
    assert "«INBOX.RED LINK»: no existe" in r.json()["mensaje"]
    assert buzon.abierto_con[-1].clave == CLAVE

    # Leer ahora: solo la oficina de Tesorería; guarda solo lo que coincide con las frases.
    buzon.carpetas = {
        "INBOX.PAGO FACIL": {
            1: _correo(1, "Liquidación Pago Fácil 26/11"),
            2: _correo(2, "Promoción de fin de año", "ofertas@prueba.test"),
        },
        "INBOX.RED LINK": {
            # Otra carpeta con sus propios números de correo.
            1: _correo(3, "Aviso", "Servicio Electrónico de Pago <se@prueba.test>"),
        },
    }
    assert c.post(f"{URL}/leer", headers=_de("conta")).status_code == 403
    r = c.post(f"{URL}/leer", headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    assert (r.json()["revisados"], r.json()["guardados"]) == (3, 2)

    # La segunda lectura sigue desde el último correo; un reenvío del mismo no se repite.
    buzon.carpetas["INBOX.PAGO FACIL"][4] = _correo(1, "RE: Liquidación Pago Fácil 26/11")
    r = c.post(f"{URL}/leer", headers=_de("tesoreria"))
    assert r.status_code == 200
    assert (r.json()["revisados"], r.json()["guardados"], r.json()["repetidos"]) == (1, 0, 1)

    # Bandeja: consultan Contaduría y Auditoría; dos pendientes con su adjunto.
    r = c.get(f"{URL}/mensajes", params={"estado": "pendiente"}, headers=_de("auditor"))
    assert r.status_code == 200, r.text
    propios = [m for m in r.json()["mensajes"] if "prueba.test" in m["remitente"]]
    assert len(propios) == 2
    m = next(x for x in propios if "Pago Fácil" in x["asunto"])
    assert m["carpeta"] == "INBOX.PAGO FACIL"
    assert {x["carpeta"] for x in propios} == {"INBOX.PAGO FACIL", "INBOX.RED LINK"}
    assert [a["nombre"] for a in m["adjuntos"]] == ["liq-1.pdf"]
    adj = m["adjuntos"][0]["id"]
    r = c.get(f"{URL}/mensajes/{m['id']}/adjuntos/{adj}", headers=_de("conta"))
    assert r.status_code == 200 and r.content == b"%PDF-1.4 ficticio"
    assert "attachment" in r.headers["content-disposition"]
    otro = next(x for x in propios if x["id"] != m["id"])
    r = c.get(f"{URL}/mensajes/{otro['id']}/adjuntos/{adj}", headers=_de("conta"))
    assert r.status_code == 404
    r = c.get(f"{URL}/mensajes/{m['id']}", headers=_de("conta"))
    assert r.status_code == 200 and "Correo ficticio 1" in r.json()["texto"]

    # Revisar: solo Tesorería; descartar pide el motivo.
    rev = f"{URL}/mensajes/{otro['id']}"
    assert c.put(rev, json={"estado": "revisado"}, headers=_de("auditor")).status_code == 403
    r = c.put(rev, json={"estado": "descartado", "nota": ""}, headers=_de("tesoreria"))
    assert r.status_code == 422 and "por qué" in r.json()["mensaje"]
    r = c.put(rev, json={"estado": "descartado", "nota": "Es un aviso"}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["revisado_por"]
    r = c.put(f"{URL}/mensajes/{m['id']}", json={"estado": "revisado"}, headers=_de("tesoreria"))
    assert r.status_code == 200 and r.json()["estado_etiqueta"] == "Revisada"

    # Si el correo rechaza la contraseña, se avisa y queda registrado en la configuración.
    buzon.falla = "El correo rechazó el usuario o la contraseña."
    r = c.post(f"{URL}/leer", headers=_de("tesoreria"))
    assert r.status_code == 422 and "rechazó" in r.json()["mensaje"]
    r = c.get(f"{URL}/config", headers=_de("tesoreria"))
    assert r.json()["ultimo_ok"] is False and "rechazó" in r.json()["ultimo_resultado"]


def test_lectura_programada_una_vez_por_dia(
    cliente: TestClient,  # noqa: F811
    buzon: type[BuzonFalso],
) -> None:
    c = cliente
    _integrantes()
    r = c.put(f"{URL}/config", json=_config(hora="07:00"), headers=_de("tesoreria"))
    assert r.status_code == 200, r.text
    _sql(
        [
            ("UPDATE bancos.correo_config SET ultimo_dia_programado = NULL", {}),
            ("DELETE FROM bancos.correo_carpeta", {}),
        ]
    )
    buzon.carpetas = {
        "INBOX.PAGO FACIL": {10: _correo(10, "Liquidación Pago Fácil 27/11")},
        "INBOX.RED LINK": {},
    }
    tz = ZoneInfo("America/Argentina/San_Juan")

    async def todo() -> tuple[bool, ...]:
        # Motor propio: el de la aplicación vive en el hilo del cliente de prueba.
        engine = crear_engine()
        sesiones = async_sessionmaker(engine, expire_on_commit=False)
        salida = []
        try:
            for hora, minuto in ((6, 59), (7, 1), (9, 0)):
                async with sesiones() as s:
                    cuando = datetime(2026, 12, 18, hora, minuto, tzinfo=tz)
                    salida.append(await correo.lectura_programada(s, cuando))
        finally:
            await engine.dispose()
        return tuple(salida)

    assert asyncio.run(todo()) == (False, True, False)
    r = c.get(f"{URL}/mensajes", headers=_de("tesoreria"))
    assert any("27/11" in m["asunto"] for m in r.json()["mensajes"])
    cfg = c.get(f"{URL}/config", headers=_de("tesoreria")).json()
    assert cfg["ultimo_ok"] is True and cfg["hora"] == time(7, 0).strftime("%H:%M")


def test_subir_liquidacion_a_mano(cliente: TestClient) -> None:  # noqa: F811
    """Las liquidaciones bajadas de una página (Pago Fácil, Plus Pago) se suben a la bandeja."""
    import base64

    c = cliente
    _integrantes()
    pdf = base64.b64encode(b"%PDF-1.4 liquidacion ficticia").decode()
    cuerpo = {
        "origen": "Pago Fácil",
        "detalle": "Liquidación ficticia de prueba del 18/12",
        "archivos": [{"nombre": "liquidacion-prueba.pdf", "contenido": pdf}],
    }
    creados: list[str] = []
    try:
        # Solo la oficina de Tesorería sube.
        assert c.post(f"{URL}/mensajes", json=cuerpo, headers=_de("auditor")).status_code == 403
        # Validaciones: canal, archivo, tipo, base64.
        r = c.post(f"{URL}/mensajes", json={**cuerpo, "origen": " "}, headers=_de("tesoreria"))
        assert r.status_code == 422 and "canal" in r.json()["mensaje"]
        r = c.post(f"{URL}/mensajes", json={**cuerpo, "archivos": []}, headers=_de("tesoreria"))
        assert r.status_code == 422 and "archivo" in r.json()["mensaje"]
        malo = {**cuerpo, "archivos": [{"nombre": "virus.exe", "contenido": pdf}]}
        r = c.post(f"{URL}/mensajes", json=malo, headers=_de("tesoreria"))
        assert r.status_code == 422 and "no se admite" in r.json()["mensaje"]
        roto = {**cuerpo, "archivos": [{"nombre": "a.pdf", "contenido": "no-es-base64!"}]}
        r = c.post(f"{URL}/mensajes", json=roto, headers=_de("tesoreria"))
        assert r.status_code == 422 and "No se pudo leer" in r.json()["mensaje"]

        r = c.post(f"{URL}/mensajes", json=cuerpo, headers=_de("tesoreria"))
        assert r.status_code == 201, r.text
        m = r.json()
        creados.append(m["id"])
        assert m["carpeta"] == "Subida a mano" and m["estado"] == "pendiente"
        assert m["asunto"] == "Liquidación Pago Fácil: liquidacion-prueba.pdf"
        assert m["remitente"].startswith("Subida por ")
        assert m["texto"] == cuerpo["detalle"]
        assert [(a["nombre"], a["tipo"]) for a in m["adjuntos"]] == [
            ("liquidacion-prueba.pdf", "application/pdf")
        ]

        # Queda en la bandeja como pendiente y el archivo se baja igual que un adjunto.
        r = c.get(f"{URL}/mensajes", params={"estado": "pendiente"}, headers=_de("conta"))
        assert any(x["id"] == m["id"] for x in r.json()["mensajes"])
        r = c.get(
            f"{URL}/mensajes/{m['id']}/adjuntos/{m['adjuntos'][0]['id']}", headers=_de("conta")
        )
        assert r.status_code == 200 and r.content == b"%PDF-1.4 liquidacion ficticia"

        # Se revisa como cualquier otro.
        r = c.put(
            f"{URL}/mensajes/{m['id']}", json={"estado": "revisado"}, headers=_de("tesoreria")
        )
        assert r.status_code == 200 and r.json()["estado"] == "revisado"

        evento = _sql(
            [
                (
                    "SELECT datos::text FROM auditoria.evento WHERE accion = 'bancos.correo.subir' "
                    "AND entidad_id = :c",
                    {"c": m["id"]},
                )
            ]
        )[0]
        assert evento and "liquidacion-prueba.pdf" in evento[0][0]
    finally:
        for i in creados:
            _sql([("DELETE FROM bancos.correo_mensaje WHERE id = CAST(:i AS uuid)", {"i": i})])
