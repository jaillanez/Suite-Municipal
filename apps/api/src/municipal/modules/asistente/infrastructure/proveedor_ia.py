"""Cliente del servicio de IA (API compatible con OpenAI; DeepSeek, como en suite-tarjeta).

La clave llega solo por configuración y no se registra. El cliente devuelve una PROPUESTA de
texto: no tiene acceso a la base ni a ninguna operación del expediente.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)


class ProveedorNoConfigurado(RuntimeError):
    """Falta la clave, la dirección o el modelo del servicio."""


class ProveedorFallo(RuntimeError):
    """El servicio no respondió o respondió algo que no es la propuesta esperada."""


@dataclass(frozen=True, slots=True)
class Propuesta:
    texto: str
    advertencias: tuple[str, ...]
    modelo: str
    tokens_entrada: int
    tokens_salida: int


class ProveedorIA(Protocol):
    @property
    def configurado(self) -> bool: ...

    async def proponer(self, sistema: str, pedido: str) -> Propuesta: ...


class ProveedorCompatibleOpenAI:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        modelo: str,
        timeout_segundos: float = 60.0,
        cliente: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._url = f"{base_url.strip().rstrip('/')}/chat/completions"
        self._modelo = modelo.strip()
        self._timeout = timeout_segundos
        self._cliente = cliente

    @property
    def configurado(self) -> bool:
        # https siempre; http solo hacia el propio equipo (servicio falso de las pruebas locales).
        seguro = self._url.startswith(("https://", "http://127.0.0.1:", "http://localhost:"))
        return bool(self._api_key and self._modelo and seguro)

    async def proponer(self, sistema: str, pedido: str) -> Propuesta:
        if not self.configurado:
            raise ProveedorNoConfigurado("Falta configurar el servicio de IA.")
        cuerpo: dict[str, Any] = {
            "model": self._modelo,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": pedido},
            ],
        }
        try:
            if self._cliente is not None:
                respuesta = await self._enviar(self._cliente, cuerpo)
            else:
                async with httpx.AsyncClient() as cliente:
                    respuesta = await self._enviar(cliente, cuerpo)
        except httpx.HTTPError as exc:
            # Sin la clave ni el contenido: solo el tipo de error y el código, si hay.
            codigo = getattr(getattr(exc, "response", None), "status_code", None)
            log.warning("Falló el servicio de IA: %s (código %s)", type(exc).__name__, codigo)
            raise ProveedorFallo("El servicio de IA no respondió.") from exc
        return self._leer(respuesta)

    async def _enviar(self, cliente: httpx.AsyncClient, cuerpo: dict[str, Any]) -> dict[str, Any]:
        r = await cliente.post(
            self._url,
            headers={"Authorization": f"Bearer {self._api_key}"},
            json=cuerpo,
            timeout=self._timeout,
        )
        r.raise_for_status()
        datos: dict[str, Any] = r.json()
        return datos

    def _leer(self, datos: dict[str, Any]) -> Propuesta:
        try:
            contenido = json.loads(datos["choices"][0]["message"]["content"])
            texto = str(contenido["texto"]).strip()
            crudas = contenido.get("advertencias", [])
            if not isinstance(crudas, list):
                raise TypeError
            uso = datos.get("usage") or {}
            propuesta = Propuesta(
                texto=texto,
                advertencias=tuple(str(a).strip() for a in crudas if str(a).strip())[:10],
                modelo=str(datos.get("model") or self._modelo)[:80],
                tokens_entrada=int(uso.get("prompt_tokens", 0)),
                tokens_salida=int(uso.get("completion_tokens", 0)),
            )
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
            log.warning("El servicio de IA devolvió una respuesta sin el formato esperado")
            raise ProveedorFallo(
                "El servicio de IA devolvió una respuesta que no se pudo leer."
            ) from exc
        if not propuesta.texto:
            raise ProveedorFallo("El servicio de IA no propuso ningún texto.")
        return propuesta
