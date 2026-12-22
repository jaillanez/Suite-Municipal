"""Correo de liquidaciones: reglas puras (frases, hora, lectura de un correo) y cifrado.

Correos armados en la prueba, con direcciones `@prueba.test` y contenido ficticio.
"""

from __future__ import annotations

from datetime import date, datetime, time
from email.message import EmailMessage

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from municipal.config import get_settings
from municipal.modules.bancos.domain import correo as c
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.shared.infrastructure import cifrado


def _correo(asunto: str = "Liquidación Pago Fácil 26/11", adjuntos: int = 1) -> bytes:
    m = EmailMessage()
    m["From"] = "Servicio Electrónico de Pago <liquidaciones@prueba.test>"
    m["To"] = "rentas@prueba.test"
    m["Subject"] = asunto
    m["Date"] = "Thu, 26 Nov 2026 08:15:00 -0300"
    m["Message-ID"] = "<abc123@prueba.test>"
    m.set_content("Adjuntamos la liquidación del día.\nImporte ficticio 1.234,56")
    for i in range(adjuntos):
        m.add_attachment(
            b"%PDF-1.4 prueba",
            maintype="application",
            subtype="pdf",
            filename=f"liquidacion-{i}.pdf",
        )
    m.add_attachment(b"MZ", maintype="application", subtype="octet-stream", filename="virus.exe")
    return m.as_bytes()


def test_frases_una_por_renglon_sin_repetir() -> None:
    assert c.leer_frases("Pago Fácil\n\n  pago   fácil \nServicio Electrónico") == [
        "Pago Fácil",
        "Servicio Electrónico",
    ]
    assert c.leer_frases("  \n ") == []  # sin frases: todos los correos de las carpetas


def test_carpetas_una_por_renglon() -> None:
    assert c.leer_carpetas("INBOX.PAGO FACIL\n\nINBOX.RAPIPAGO\nINBOX.PAGO FACIL") == [
        "INBOX.PAGO FACIL",
        "INBOX.RAPIPAGO",
    ]
    assert c.leer_carpetas("") == ["INBOX"]
    with pytest.raises(BancoInvalido):
        c.leer_carpetas('INBOX"x')


def test_coincide_sin_acentos_ni_mayusculas() -> None:
    assert c.coincide("liquidaciones@prueba.test", "LIQUIDACION PAGO FACIL", ["Pago Fácil"])
    assert c.coincide("Servicio Electrónico <x@prueba.test>", "Aviso", ["servicio electronico"])
    assert not c.coincide("ofertas@prueba.test", "Promoción", ["Pago Fácil"])
    assert c.coincide("ofertas@prueba.test", "Promoción", [])


def test_validaciones_de_la_configuracion() -> None:
    assert c.validar_servidor(" Mail.Prueba.Test ") == "mail.prueba.test"
    with pytest.raises(BancoInvalido):
        c.validar_servidor("mail prueba")
    assert c.validar_puerto("993") == 993
    with pytest.raises(BancoInvalido):
        c.validar_puerto(70000)
    assert c.validar_carpeta("") == "INBOX"
    with pytest.raises(BancoInvalido):
        c.validar_carpeta('INBOX" x')
    assert c.leer_hora("7:05") == time(7, 5)
    with pytest.raises(BancoInvalido):
        c.leer_hora("25:00")


def test_toca_leer_una_vez_por_dia_pasada_la_hora() -> None:
    siete = time(7, 0)
    assert not c.toca_leer(datetime(2026, 12, 18, 6, 59), siete, None)
    assert c.toca_leer(datetime(2026, 12, 18, 7, 0), siete, None)
    assert c.toca_leer(datetime(2026, 12, 18, 9, 0), siete, date(2026, 12, 17))
    assert not c.toca_leer(datetime(2026, 12, 18, 9, 0), siete, date(2026, 12, 18))


def test_leer_mensaje_guarda_adjuntos_admitidos() -> None:
    m = c.leer_mensaje(_correo(), uid=7)
    assert m.message_id == "<abc123@prueba.test>"
    assert "Servicio Electrónico de Pago" in m.remitente
    assert m.asunto == "Liquidación Pago Fácil 26/11"
    assert m.fecha is not None and m.fecha.day == 26
    assert "liquidación del día" in m.texto
    assert [a.nombre for a in m.adjuntos] == ["liquidacion-0.pdf"]
    assert m.omitidos == ["virus.exe (tipo de archivo no admitido)"]
    remitente, asunto = c.leer_encabezado(_correo())
    assert asunto == m.asunto and remitente == m.remitente


def test_leer_mensaje_limita_la_cantidad_de_adjuntos() -> None:
    m = c.leer_mensaje(_correo(adjuntos=c.MAXIMO_ADJUNTOS + 1), uid=1)
    assert len(m.adjuntos) == c.MAXIMO_ADJUNTOS
    assert any("demasiados" in o for o in m.omitidos)


def test_resumen_de_la_lectura() -> None:
    assert c.resumen_lectura(0, 0, 0, False) == "No había correos nuevos."
    assert c.resumen_lectura(5, 2, 1, True).startswith("Se revisaron 5 correos nuevos: 2 a")
    assert "Quedan más" in c.resumen_lectura(5, 2, 1, True)


def test_cifrado_ida_y_vuelta(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = get_settings()
    monkeypatch.setattr(cfg, "cifrado_clave", SecretStr(""))
    assert not cifrado.hay_clave()
    with pytest.raises(cifrado.SinClaveDeCifrado, match="MUNICIPAL_CIFRADO_CLAVE"):
        cifrado.cifrar("x")
    monkeypatch.setattr(cfg, "cifrado_clave", SecretStr(Fernet.generate_key().decode()))
    guardado = cifrado.cifrar("contraseña-de-prueba")
    assert "contraseña" not in guardado
    assert cifrado.descifrar(guardado) == "contraseña-de-prueba"
    monkeypatch.setattr(cfg, "cifrado_clave", SecretStr(Fernet.generate_key().decode()))
    with pytest.raises(cifrado.SinClaveDeCifrado, match="volvé a cargarla"):
        cifrado.descifrar(guardado)


def test_subida_a_mano_valida_canal_y_archivos() -> None:
    assert c.validar_origen("  Pago   Fácil ") == "Pago Fácil"
    with pytest.raises(BancoInvalido, match="canal"):
        c.validar_origen("")
    with pytest.raises(BancoInvalido, match="60"):
        c.validar_origen("x" * 61)
    adj = c.validar_archivos([("Liq/18-12.PDF", b"%PDF"), ("detalle.xlsx", b"PK")])
    assert [(a.nombre, a.tipo) for a in adj] == [
        ("Liq_18-12.PDF", "application/pdf"),
        ("detalle.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ]
    with pytest.raises(BancoInvalido, match="Elegí"):
        c.validar_archivos([])
    with pytest.raises(BancoInvalido, match="no se admite"):
        c.validar_archivos([("programa.exe", b"MZ")])
    with pytest.raises(BancoInvalido, match="no se admite"):
        c.validar_archivos([("sin-extension", b"x")])
    with pytest.raises(BancoInvalido, match="vacío"):
        c.validar_archivos([("a.pdf", b"")])
    with pytest.raises(BancoInvalido, match="10 MB"):
        c.validar_archivos([("a.pdf", b"x" * (c.MAXIMO_ADJUNTO + 1))])
    with pytest.raises(BancoInvalido, match="hasta 5"):
        c.validar_archivos([(f"{i}.pdf", b"x") for i in range(6)])


def test_tipo_real_segun_el_contenido() -> None:
    generico = "application/octet-stream"
    assert c.tipo_real(generico, b"%PDF-1.4\n...") == "application/pdf"
    assert c.tipo_real(generico, b"\r\n%PDF-1.7") == "application/pdf"  # algo antes del inicio
    assert c.tipo_real(generico, b"\x89PNG\r\n\x1a\n....") == "image/png"
    assert c.tipo_real(generico, b"\xff\xd8\xff\xe0") == "image/jpeg"
    # Lo que no se reconoce queda como lo declaró el correo.
    assert c.tipo_real(generico, b"PK\x03\x04") == generico
    assert c.tipo_real("text/csv", b"") == "text/csv"
