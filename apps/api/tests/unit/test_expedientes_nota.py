"""Notas con formato: lectura segura del HTML del editor, texto plano y salidas en PDF y Word."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from pypdf import PdfReader

from municipal.modules.expedientes.domain.documento import (
    a_html,
    a_texto,
    bloques_de,
    desde_texto,
    leer_html,
    para_guardar,
    tiene_formato,
)
from municipal.modules.expedientes.domain.integridad import DatosActuacion, huella_actuacion
from municipal.modules.expedientes.domain.nota import (
    LogoInvalido,
    NotaDoc,
    fecha_en_letras,
    nota_docx,
    nota_pdf,
    preparar_logo,
)
from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

EDITOR = (
    '<p style="text-align: center"><strong>INFORME</strong></p>'
    '<p data-sangria="1" style="text-indent: 2.5em; text-align: justify">Se informa que '
    "<em>PRUEBA</em> &amp; <u>otra</u> cosa.<br>Segunda línea.</p>"
    "<ol><li><p>Primero</p></li><li><p>Segundo</p></li></ol>"
    "<p>Saludo atentamente.</p>"
)


def test_lee_el_formato_permitido() -> None:
    b = leer_html(EDITOR)
    assert [x.alineacion for x in b] == [
        "centro",
        "justificado",
        "izquierda",
        "izquierda",
        "izquierda",
    ]
    assert b[0].tramos[0].negrita and b[1].sangria
    assert [x.numero for x in b[2:4]] == [1, 2] and b[2].lista == "numerada"
    assert a_texto(b) == (
        "INFORME\n\nSe informa que PRUEBA & otra cosa.\nSegunda línea.\n\n1. Primero\n2. Segundo"
        "\n\nSaludo atentamente."
    )
    # Ida y vuelta: el HTML que arma el sistema se vuelve a leer igual.
    assert leer_html(a_html(b)) == b


@pytest.mark.parametrize(
    "peligroso",
    [
        "<script>alert(1)</script><p>hola</p>",
        '<p onclick="alert(1)">hola</p>',
        '<img src=x onerror="alert(1)"><p>hola</p>',
        '<a href="javascript:alert(1)">hola</a>',
        "<style>p{color:red}</style><p>hola</p>",
        '<iframe src="https://ejemplo.test"></iframe><p>hola</p>',
        '<p style="background:url(javascript:alert(1))">hola</p>',
    ],
)
def test_descarta_lo_no_permitido(peligroso: str) -> None:
    texto, formato = para_guardar(peligroso)
    assert texto == "hola" and formato is None


def test_el_html_guardado_escapa_el_texto() -> None:
    _, formato = para_guardar("<p><b>&lt;script&gt;alert(1)&lt;/script&gt;</b></p>")
    assert formato == "<p><strong>&lt;script&gt;alert(1)&lt;/script&gt;</strong></p>"


def test_sin_formato_queda_como_texto_plano() -> None:
    assert para_guardar("<p>Uno</p><p>Dos</p>") == ("Uno\n\nDos", None)
    assert not tiene_formato(desde_texto("Uno\n\nDos"))
    assert bloques_de("Uno\n\nDos", None) == desde_texto("Uno\n\nDos")


def test_html_demasiado_largo() -> None:
    with pytest.raises(ExpedienteInvalido):
        leer_html("<p>" + "x" * 200_001 + "</p>")


def test_la_huella_de_lo_anterior_no_cambia() -> None:
    d = DatosActuacion(
        "e",
        1,
        "nota",
        "PRBA",
        "hola",
        1,
        1,
        1,
        "a",
        "Ana",
        datetime(2026, 1, 1, tzinfo=UTC),
        (),
        False,
    )
    # Sin formato, la huella se calcula igual que antes de existir el campo (no se agrega la clave).
    assert huella_actuacion(None, d) == huella_actuacion(None, replace(d, formato=None))
    assert huella_actuacion(None, d) != huella_actuacion(None, replace(d, formato="<p>x</p>"))


def _nota(firmada: bool = True) -> NotaDoc:
    return NotaDoc(
        organismo="Municipalidad de Rivadavia",
        provincia="San Juan",
        lugar="Rivadavia",
        caratula="99991-ZZZ-2026",
        asunto="PRUEBA",
        orden=3,
        tipo="Actuación",
        oficina="PRUEBA-Oficina A",
        autor="PRUEBA Ana",
        creada_en=datetime(2026, 12, 14, 15, 30, tzinfo=UTC),
        zona="America/Argentina/San_Juan",
        folio_desde=3,
        folio_hasta=3,
        firmada=firmada,
        huella="a" * 64,
        bloques=leer_html(EDITOR),
    )


def test_fecha_en_letras() -> None:
    assert _nota().lugar_y_fecha == "Rivadavia, San Juan, 14 de diciembre de 2026"
    assert fecha_en_letras(datetime(2027, 1, 1).date()) == "1 de enero de 2027"


def test_pdf_de_la_nota() -> None:
    contenido = nota_pdf(_nota())
    texto = PdfReader(io.BytesIO(contenido)).pages[0].extract_text()
    for esperado in (
        "MUNICIPALIDAD DE RIVADAVIA",
        "Expediente N.º 99991-ZZZ-2026",
        "Foja 3",
        "14 de diciembre de 2026",
        "INFORME",
        "Segundo",
        "PRUEBA Ana",
        "Firmado electrónicamente con clave de firma",
        "12:30",  # hora de San Juan
    ):
        assert esperado in texto, esperado
    sin_firma = PdfReader(io.BytesIO(nota_pdf(_nota(False)))).pages[0].extract_text()
    assert "sin firma electrónica" in sin_firma


def test_word_de_la_nota() -> None:
    contenido = nota_docx(_nota())
    with zipfile.ZipFile(io.BytesIO(contenido)) as z:
        assert set(z.namelist()) >= {"[Content_Types].xml", "word/document.xml", "word/styles.xml"}
        doc = z.read("word/document.xml").decode()
    assert " &amp; " in doc and "<w:b/>" in doc and '<w:jc w:val="both"/>' in doc
    assert 'w:firstLine="1134"' in doc and "Copia para editar" in doc
    assert _nota().nombre_archivo("docx") == "99991-ZZZ-2026-actuacion-3.docx"


def _png(ancho: int = 300, alto: int = 100, formato: str = "PNG") -> bytes:
    from PIL import Image

    salida = io.BytesIO()
    Image.new("RGB", (ancho, alto), (20, 90, 160)).save(salida, format=formato)
    return salida.getvalue()


def test_preparar_logo() -> None:
    from PIL import Image

    limpio = preparar_logo(_png(3000, 1000, "JPEG"))
    with Image.open(io.BytesIO(limpio)) as img:
        assert img.format == "PNG" and max(img.size) == 1200
    for malo in (b"", b"no es una imagen", _png(formato="GIF")):
        with pytest.raises(LogoInvalido):
            preparar_logo(malo)


def test_decreto_lleva_el_escudo_y_la_nota_el_logo() -> None:
    decreto = replace(
        _nota(),
        bloques=leer_html("<p>DECRETO N° [número] -D.E.-</p><p>VISTO: …</p>"),
        logo=preparar_logo(_png()),
    )
    assert decreto.es_decreto and not _nota().es_decreto
    texto = PdfReader(io.BytesIO(nota_pdf(decreto))).pages[0].extract_text()
    assert "Municipalidad de Rivadavia" in texto and "SAN JUAN" in texto
    assert "MUNICIPALIDAD DE RIVADAVIA" not in texto  # el membrete de texto no se repite
    con_logo = replace(_nota(), logo=preparar_logo(_png()))
    lector = PdfReader(io.BytesIO(nota_pdf(con_logo)))
    assert len(lector.pages[0].images) == 1
    assert "MUNICIPALIDAD DE RIVADAVIA" not in lector.pages[0].extract_text()
    with zipfile.ZipFile(io.BytesIO(nota_docx(con_logo))) as z:
        assert "word/media/logo.png" in z.namelist()
        assert 'r:embed="rIdLogo"' in z.read("word/document.xml").decode()
        assert "rIdLogo" in z.read("word/_rels/document.xml.rels").decode()
    with zipfile.ZipFile(io.BytesIO(nota_docx(_nota()))) as z:
        assert "word/media/logo.png" not in z.namelist()
        assert "rIdLogo" not in z.read("word/_rels/document.xml.rels").decode()
