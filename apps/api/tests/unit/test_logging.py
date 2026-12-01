import json
import logging

from municipal.shared.infrastructure.logging import FormatoJson, redactar


def test_redacta_secretos_y_documentos() -> None:
    texto = (
        'password="clave123" Authorization: Bearer abc.def token=xyz '
        "cuit 20-12345678-9 dni 12.345.678 cbu 0110599520000001234567"
    )
    resultado = redactar(texto)
    for secreto in (
        "clave123",
        "abc.def",
        "xyz",
        "12345678",
        "12.345.678",
        "0110599520000001234567",
    ):
        assert secreto not in resultado


def test_formato_json_incluye_id_de_pedido() -> None:
    registro = logging.LogRecord("x", logging.ERROR, __file__, 1, "falló", None, None)
    registro.id_pedido = "abc123"
    datos = json.loads(FormatoJson().format(registro))
    assert datos["mensaje"] == "falló"
    assert datos["id_pedido"] == "abc123"
