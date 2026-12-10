"""Asistente de IA: datos ocultos, gasto y tope, resultado del borrador y cliente del servicio.

El cliente se prueba con un transporte falso de httpx: no sale nada a internet.
"""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from typing import Any

import httpx
import pytest

from municipal.modules.asistente.domain.privacidad import ocultar_datos
from municipal.modules.asistente.domain.reglas import (
    AsistenteInvalido,
    AsistenteNoDisponible,
    Resultado,
    costo,
    exigir_bajo_tope,
    habilitado_para,
    leer_dias,
    leer_dolares,
    leer_instruccion,
    resultado_de,
)
from municipal.modules.asistente.infrastructure.proveedor_ia import (
    ProveedorCompatibleOpenAI,
    ProveedorFallo,
    ProveedorNoConfigurado,
)

# --- Datos personales ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("texto", "marca"),
    [
        ("CUIL 20-30123456-7 del agente", "[CUIL OCULTO]"),
        ("cuil 27301234567", "[CUIL OCULTO]"),
        ("DNI 30.123.456", "[DNI OCULTO]"),
        ("D.N.I. N° 8123456", "[DNI OCULTO]"),
        ("documento: 30123456", "[DNI OCULTO]"),
        ("escribir a vecino.prueba@correo.test", "[CORREO OCULTO]"),
        ("tel. (0264) 421-1234", "[TELÉFONO OCULTO]"),
        ("celular 264 5123456", "[TELÉFONO OCULTO]"),
        ("CBU 0450012300000001234567", "[CBU OCULTO]"),
    ],
)
def test_oculta_datos_personales(texto: str, marca: str) -> None:
    limpio, n = ocultar_datos(texto)
    assert marca in limpio and n == 1


def test_deja_cuit_de_empresas_importes_y_numeros_de_expediente() -> None:
    texto = (
        "Proveedor CUIT 30-71234567-8, importe $ 1.234.567,89, expediente 8192-D-2026, "
        "decreto n.º 999462/2026, partida 20102010232."
    )
    assert ocultar_datos(texto) == (texto, 0)


# --- Reglas -------------------------------------------------------------------------------------


def test_costo_por_millon() -> None:
    assert costo(1_000_000, 100_000, Decimal("1.32"), Decimal("3.96")) == Decimal("1.716000")
    assert costo(0, 0, Decimal("1"), Decimal("1")) == Decimal("0")


def test_tope_mensual() -> None:
    exigir_bajo_tope(Decimal("9.99"), Decimal("10"))
    with pytest.raises(AsistenteNoDisponible):
        exigir_bajo_tope(Decimal("10"), Decimal("10"))
    with pytest.raises(AsistenteNoDisponible):
        exigir_bajo_tope(Decimal("0"), Decimal("0"))


def test_oficinas_habilitadas() -> None:
    assert habilitado_para([], frozenset())
    assert habilitado_para(["CONT"], frozenset({"CONT", "TES"}))
    assert not habilitado_para(["CONT"], frozenset({"TES"}))
    assert not habilitado_para(["CONT"], frozenset())


def test_resultado_del_borrador() -> None:
    assert resultado_de("Pasen a  Hacienda.", "Pasen a Hacienda.\n") is Resultado.ACEPTADA
    assert resultado_de("Pasen a Hacienda.", "Pasen a Contaduría.") is Resultado.EDITADA
    assert resultado_de("Pasen a Hacienda.", None) is Resultado.DESCARTADA
    assert resultado_de("Pasen a Hacienda.", "  ") is Resultado.DESCARTADA


def test_validaciones() -> None:
    assert leer_instruccion("  para factibilidad ") == "para factibilidad"
    with pytest.raises(AsistenteInvalido):
        leer_instruccion("x" * 1001)
    assert leer_dolares("12,50", "el tope", Decimal("100")) == Decimal("12.50")
    for malo in ("-1", "abc", "101", "NaN"):
        with pytest.raises(AsistenteInvalido):
            leer_dolares(malo, "el tope", Decimal("100"))
    assert leer_dias(None) is None and leer_dias(5) == 5
    for malo_dias in (0, 366):
        with pytest.raises(AsistenteInvalido):
            leer_dias(malo_dias)


# --- Cliente del servicio -----------------------------------------------------------------------


def _proveedor(manejador: Any, clave: str = "clave-de-prueba") -> ProveedorCompatibleOpenAI:
    cliente = httpx.AsyncClient(transport=httpx.MockTransport(manejador))
    return ProveedorCompatibleOpenAI(
        api_key=clave, base_url="https://ia.prueba.test", modelo="modelo-x", cliente=cliente
    )


def _respuesta(contenido: str) -> dict[str, Any]:
    return {
        "model": "modelo-x",
        "choices": [{"message": {"content": contenido}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30},
    }


def test_cliente_manda_y_lee_la_propuesta() -> None:
    vistos: list[httpx.Request] = []

    def manejador(req: httpx.Request) -> httpx.Response:
        vistos.append(req)
        cuerpo = {"texto": "Pasen a Hacienda.", "advertencias": ["Falta el importe"]}
        return httpx.Response(200, json=_respuesta(json.dumps(cuerpo)))

    p = asyncio.run(_proveedor(manejador).proponer("sistema", "pedido"))
    assert p.texto == "Pasen a Hacienda." and p.advertencias == ("Falta el importe",)
    assert (p.tokens_entrada, p.tokens_salida, p.modelo) == (120, 30, "modelo-x")
    req = vistos[0]
    assert str(req.url) == "https://ia.prueba.test/chat/completions"
    assert req.headers["authorization"] == "Bearer clave-de-prueba"
    enviado = json.loads(req.content)
    assert enviado["model"] == "modelo-x"
    assert enviado["response_format"] == {"type": "json_object"}


def test_cliente_sin_clave_no_manda_nada() -> None:
    def manejador(req: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("no debía llamar")

    p = _proveedor(manejador, clave="")
    assert not p.configurado
    with pytest.raises(ProveedorNoConfigurado):
        asyncio.run(p.proponer("s", "p"))
    sin_https = ProveedorCompatibleOpenAI(api_key="k", base_url="http://ia.test", modelo="m")
    assert not sin_https.configurado


@pytest.mark.parametrize(
    "respuesta",
    [
        httpx.Response(500, json={}),
        httpx.Response(401, json={"error": "clave"}),
        httpx.Response(200, json=_respuesta("no es json")),
        httpx.Response(200, json=_respuesta(json.dumps({"texto": ""}))),
        httpx.Response(200, json=_respuesta(json.dumps({"otro": "x"}))),
        httpx.Response(200, json={"choices": []}),
    ],
)
def test_cliente_falla_con_mensaje_claro(
    respuesta: httpx.Response, caplog: pytest.LogCaptureFixture
) -> None:
    p = _proveedor(lambda req: respuesta)
    with pytest.raises(ProveedorFallo):
        asyncio.run(p.proponer("s", "p"))
    assert "clave-de-prueba" not in caplog.text  # la clave nunca va al log


def test_once_digitos_sueltos_son_partida_no_cuil() -> None:
    assert ocultar_datos("partida 20102010232")[1] == 0
    assert ocultar_datos("CUIT 20102010232")[1] == 1


def test_leer_modelo_valida_variables_y_largo() -> None:
    from municipal.modules.asistente.domain.reglas import LARGO_MODELO, leer_modelo

    assert leer_modelo(" {oficina} solicita: {asunto}.\r\n ") == "{oficina} solicita: {asunto}."
    assert leer_modelo("") == ""
    with pytest.raises(AsistenteInvalido, match=r"\{fecha\}"):
        leer_modelo("Hoy {fecha}")
    with pytest.raises(AsistenteInvalido):
        leer_modelo("x" * (LARGO_MODELO + 1))
