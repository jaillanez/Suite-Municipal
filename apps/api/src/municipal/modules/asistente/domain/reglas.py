"""Reglas del asistente de IA: tipos de pedido, gasto, tope mensual y resultado de cada sugerencia.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum


class AsistenteNoDisponible(RuntimeError):
    """No se puede usar ahora (apagado, sin clave, tope alcanzado). Mensaje al usuario."""


class AsistenteInvalido(ValueError):
    """Dato no válido. El mensaje es para el usuario."""


class Tipo(StrEnum):
    RESUMEN = "resumen"  # resumen del expediente y qué conviene revisar
    ACTUACION = "actuacion"  # borrador del texto de una actuación
    PASE = "pase"  # borrador de la providencia de pase
    PREGUNTA = "pregunta"  # pregunta libre de la persona sobre el expediente


class Resultado(StrEnum):
    SUGERIDA = "sugerida"
    ACEPTADA = "aceptada"  # se usó tal cual
    EDITADA = "editada"  # se usó con cambios
    DESCARTADA = "descartada"


LARGO_INSTRUCCION = 1000
TOPE_MAXIMO_USD = Decimal("10000")
PRECIO_MAXIMO_USD = Decimal("1000")
_MILLON = Decimal(1_000_000)


def costo(
    tokens_entrada: int, tokens_salida: int, precio_entrada: Decimal, precio_salida: Decimal
) -> Decimal:
    """Costo estimado en dólares; los precios son por millón de unidades de texto (tokens)."""
    bruto = (
        Decimal(tokens_entrada) * precio_entrada + Decimal(tokens_salida) * precio_salida
    ) / _MILLON
    return bruto.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def exigir_bajo_tope(gastado_mes: Decimal, tope: Decimal) -> None:
    if gastado_mes >= tope:
        raise AsistenteNoDisponible(
            "Se alcanzó el tope de gasto del asistente de este mes. Un administrador puede "
            "subirlo desde Configuración."
        )


def habilitado_para(oficinas_habilitadas: list[str], oficinas_usuario: frozenset[str]) -> bool:
    """Lista vacía = todas las oficinas. Mesa de Entradas y administradores sin oficina: solo si
    está habilitado para todas."""
    if not oficinas_habilitadas:
        return True
    return bool(set(oficinas_habilitadas) & oficinas_usuario)


def _normalizar(texto: str) -> str:
    return " ".join(texto.split())


def resultado_de(sugerido: str, final: str | None) -> Resultado:
    """Final None = la persona descartó el borrador."""
    if final is None or not final.strip():
        return Resultado.DESCARTADA
    return Resultado.ACEPTADA if _normalizar(sugerido) == _normalizar(final) else Resultado.EDITADA


def leer_instruccion(valor: str | None) -> str:
    limpio = (valor or "").strip()
    if len(limpio) > LARGO_INSTRUCCION:
        raise AsistenteInvalido(f"La indicación no puede superar {LARGO_INSTRUCCION} caracteres.")
    return limpio


def leer_dolares(valor: str | Decimal, que: str, maximo: Decimal) -> Decimal:
    try:
        numero = Decimal(str(valor).strip().replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise AsistenteInvalido(f"{que.capitalize()} no es un número válido.") from exc
    if not numero.is_finite() or numero < 0 or numero > maximo:
        raise AsistenteInvalido(f"{que.capitalize()} tiene que estar entre 0 y {maximo}.")
    return numero


def leer_dias(valor: int | None) -> int | None:
    if valor is None:
        return None
    if not 1 <= valor <= 365:
        raise AsistenteInvalido("Los días para avisar van de 1 a 365, o vacío para no avisar.")
    return valor


# --- Modelos de texto (sugerencia en gris del expediente) ---------------------------------------

LARGO_MODELO = 4000
# Variables que la pantalla completa con los datos del expediente. {motivo} se reemplaza por
# « para …» (lo que falta según el circuito) o por nada.
VARIABLES_MODELO: tuple[str, ...] = ("asunto", "expediente", "oficina", "oficina_destino", "motivo")
_VARIABLE = re.compile(r"\{([^{}]*)\}")


def leer_modelo(texto: str) -> str:
    """Valida el texto de un modelo: largo y solo variables conocidas."""
    limpio = texto.replace("\r\n", "\n").strip()
    if len(limpio) > LARGO_MODELO:
        raise AsistenteInvalido(f"El modelo puede tener hasta {LARGO_MODELO} caracteres.")
    desconocidas = sorted({v for v in _VARIABLE.findall(limpio) if v not in VARIABLES_MODELO})
    if desconocidas:
        permitidas = ", ".join(f"{{{v}}}" for v in VARIABLES_MODELO)
        raise AsistenteInvalido(
            f"No se reconoce {', '.join(f'{{{v}}}' for v in desconocidas)}. "
            f"Se pueden usar: {permitidas}."
        )
    return limpio
