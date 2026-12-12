"""Armado del expediente completo en PDF (sin base de datos)."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime

from pypdf import PdfReader

from municipal.modules.expedientes.domain.pdf_expediente import (
    ActuacionPdf,
    AdjuntoPdf,
    ExpedientePdf,
    armar_pdf,
)

AHORA = datetime(2026, 12, 12, 2, 30, tzinfo=UTC)  # 11/12/2026 23:30 en San Juan


def _datos(adjuntos: tuple[AdjuntoPdf, ...] = (), problemas: tuple[str, ...] = ()) -> ExpedientePdf:
    act = ActuacionPdf(
        orden=1,
        creada_en=AHORA,
        tipo="Actuación",
        oficina="Intendencia",
        autor="PRUEBA Ana",
        texto="Texto con “comillas” — guiones y emoji 🙂 " + "palabralarguísima" * 20,
        fojas=1,
        folio_desde=1,
        folio_hasta=1,
        firmada=True,
        huella="a" * 64,
        adjuntos=adjuntos,
    )
    return ExpedientePdf(
        caratula="1-INT-2026",
        asunto="PRUEBA asunto",
        fecha_caratula=date(2026, 12, 11),
        tipo_tramite=None,
        oficina_iniciadora="Intendencia",
        oficina_actual="Intendencia",
        estado="En oficina",
        fojas_iniciales=0,
        ultimo_folio=1,
        ultima_huella="a" * 64,
        problemas_integridad=problemas,
        generado_en=AHORA,
        generado_por="PRUEBA Ana",
        zona="America/Argentina/San_Juan",
        actuaciones=(act,),
        pases=(),
    )


def _textos(b: bytes) -> list[str]:
    return [" ".join(p.extract_text().split()) for p in PdfReader(io.BytesIO(b)).pages]


def test_caratula_hora_local_y_caracteres_fuera_de_latin1() -> None:
    textos = _textos(armar_pdf(_datos()))
    assert "Expediente 1-INT-2026" in textos[0]
    assert "11/12/2026 23:30" in textos[-1]  # hora de San Juan, no UTC
    assert "Firmada electrónicamente por PRUEBA Ana" in " ".join(textos)
    assert '"comillas" - guiones' in " ".join(textos)


def test_avisa_problemas_de_integridad() -> None:
    textos = _textos(armar_pdf(_datos(problemas=("La actuación 1 fue modificada.",))))
    assert "ATENCIÓN" in textos[0] and "La actuación 1 fue modificada." in textos[0]


def test_archivos_danados_no_impiden_el_pdf() -> None:
    adjuntos = (
        AdjuntoPdf("roto.pdf", "application/pdf", None, b"no es un pdf"),
        AdjuntoPdf("roto.png", "image/png", None, b"no es una imagen"),
    )
    todo = " ".join(_textos(armar_pdf(_datos(adjuntos))))
    assert "No se pudo incluir este PDF" in todo
    assert "No se pudo incluir esta imagen" in todo
