"""La visita del inspector: ficha, lista de control y firma.

Una visita es un hecho con fecha, lugar, autor y firma: no se edita ni se borra. Si hubo un error,
se registra otra visita. La clave la genera el dispositivo, así un reintento no la duplica.

De la firma se guarda el texto exacto que la persona leyó y su versión. Si no quiso firmar o no
había nadie autorizado, la visita se guarda igual y dice por qué.
"""

from __future__ import annotations

import re
from enum import StrEnum

from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida

NOTA_MAX = 200
CLAVE = re.compile(r"^[A-Za-z0-9._-]{8,80}$")


class FirmaEstado(StrEnum):
    FIRMADA = "firmada"
    SE_NEGO = "se_nego"
    SIN_AUTORIZADO = "sin_autorizado"


class Respuesta(StrEnum):
    """«Sin responder» no es un valor: es la falta de respuesta. Ningún ítem es obligatorio."""

    CUMPLE = "cumple"
    NO_CUMPLE = "no_cumple"
    NO_CORRESPONDE = "no_corresponde"


class TipoFoto(StrEnum):
    FACHADA = "fachada"
    BOLETA = "boleta"
    FIRMA = "firma"


ETIQUETA_FIRMA = {
    FirmaEstado.FIRMADA: "Firmada",
    FirmaEstado.SE_NEGO: "Se negó a firmar",
    FirmaEstado.SIN_AUTORIZADO: "No había nadie autorizado",
}


def limpiar_nota(nota: str | None) -> str:
    return (nota or "").strip()[:NOTA_MAX]


def validar_clave(clave: str) -> str:
    if not CLAVE.match(clave or ""):
        raise HabilitacionInvalida("La visita llegó sin una clave válida.")
    return clave


def validar_firma(estado: FirmaEstado, texto: str, descargo_configurado: bool) -> None:
    if estado is not FirmaEstado.FIRMADA:
        return
    if not texto.strip():
        raise HabilitacionInvalida("Falta el texto que firmó el comerciante.")
    if not descargo_configurado:
        raise HabilitacionInvalida(
            "No se puede firmar hasta que Comercio cargue dónde se presenta un descargo."
        )
