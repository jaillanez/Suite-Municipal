"""Lectura del texto de los PDF adjuntos para el asistente."""

from __future__ import annotations

from fpdf import FPDF

from municipal.modules.asistente.domain.lectura import CARACTERES_POR_ARCHIVO, leer_pdf


def _pdf(textos: list[str]) -> bytes:
    p = FPDF()
    for t in textos:
        p.add_page()
        p.set_font("Helvetica")
        if t:
            p.multi_cell(0, 5, t)
    return bytes(p.output())


def test_lee_el_texto() -> None:
    r = leer_pdf("a.pdf", _pdf(["Hoja uno PRUEBA", "Hoja dos"]))
    assert "Hoja uno PRUEBA" in r.texto and "Hoja dos" in r.texto and r.aviso == ""


def test_escaneado_o_danado() -> None:
    assert leer_pdf("b.pdf", _pdf([""])).aviso == "no tiene texto (parece escaneado)"
    assert leer_pdf("c.pdf", b"no es un pdf").aviso == "no se pudo leer (está dañado)"


def test_recorta_textos_largos() -> None:
    r = leer_pdf("d.pdf", _pdf(["palabra " * 2000]))
    assert len(r.texto) == CARACTERES_POR_ARCHIVO
