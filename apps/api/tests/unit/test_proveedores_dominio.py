import pytest

from municipal.modules.proveedores.domain.cuit import (
    CuitInvalido,
    TipoPersona,
    formatear_cuit,
    normalizar_cuit,
    tipo_persona,
)
from municipal.modules.proveedores.domain.documentos import DatosDocumento, DocumentoInvalido


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("20-12345678-6", "20123456786"),
        ("20123456786", "20123456786"),
        (" 30 71234567 1 ", "30712345671"),
        ("23.00000000.0", "23000000000"),
    ],
)
def test_normaliza_cuit_valido(texto: str, esperado: str) -> None:
    assert normalizar_cuit(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "20-12345678-5",  # dígito verificador incorrecto
        "2012345678",  # 10 dígitos
        "201234567861",  # 12 dígitos
        "20-1234567A-6",  # letra
        "99-12345678-6",  # prefijo inexistente
        "20-00000001-0",  # verificador daría 10: ARCA no lo asigna
        "",
    ],
)
def test_rechaza_cuit_invalido(texto: str) -> None:
    with pytest.raises(CuitInvalido):
        normalizar_cuit(texto)


def test_tipo_de_persona_por_prefijo() -> None:
    assert tipo_persona("20123456786") is TipoPersona.HUMANA
    assert tipo_persona("30712345671") is TipoPersona.JURIDICA


def test_formato_cuit() -> None:
    assert formatear_cuit("20123456786") == "20-12345678-6"


def test_documento_limpia_espacios() -> None:
    d = DatosDocumento.validar("  Constancia   de prueba ", "  detalle  ", True, False, True)
    assert d.nombre == "Constancia de prueba"
    assert d.descripcion == "detalle"


@pytest.mark.parametrize(
    ("nombre", "descripcion"),
    [("ab", ""), ("x" * 121, ""), ("Documento", "y" * 501)],
)
def test_documento_invalido(nombre: str, descripcion: str) -> None:
    with pytest.raises(DocumentoInvalido):
        DatosDocumento.validar(nombre, descripcion, True, False, True)
