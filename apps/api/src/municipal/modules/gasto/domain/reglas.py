"""Reglas de la autorización del gasto (etapa 8 del circuito del expediente de compra).

Sale del expediente real 8192-D-2026, después de la adjudicación en Compras:

1. Contaduría hace la **imputación preventiva** (afectación presupuestaria): número correlativo
   por año, forma de contratación, y por cada partida el saldo disponible y el importe. El total
   es lo adjudicado en el cuadro comparativo.
2. La Secretaría de Hacienda da el visto bueno: **factibilidad financiera**.
3. Auditoría Municipal hace la **intervención preventiva**, con número propio y una
   caracterización (en el expediente: «favorable, con las salvedades indicadas»).
4. Asesoría Letrada emite el **dictamen** (en el expediente: conforme a la normativa de compra
   directa 3322/2022; corresponde hacer lugar a lo solicitado).
5. El Intendente firma el **decreto** que autoriza el gasto por proveedor y monto. El número de
   decreto lo da el registro de decretos del Departamento Ejecutivo: acá se registra.

El saldo de cada partida es el crédito vigente del año menos lo ya afectado: lo que Contaduría
afectó en su sistema anterior (se carga una vez por partida) y las preventivas emitidas acá.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from municipal.shared.domain.dinero import IMPORTE_MAXIMO, formatear_pesos, importe


class GastoInvalido(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class ResultadoIntervencion(StrEnum):
    FAVORABLE = "favorable"
    FAVORABLE_CON_SALVEDADES = "favorable_salvedades"
    OBSERVADA = "observada"  # no favorable: el trámite vuelve a corregirse


ETIQUETA_RESULTADO: dict[ResultadoIntervencion, str] = {
    ResultadoIntervencion.FAVORABLE: "Favorable",
    ResultadoIntervencion.FAVORABLE_CON_SALVEDADES: "Favorable, con salvedades",
    ResultadoIntervencion.OBSERVADA: "Observada",
}


class Paso(StrEnum):
    """Qué falta para que el gasto quede autorizado."""

    PREVENTIVA = "preventiva"
    FACTIBILIDAD = "factibilidad"
    INTERVENCION = "intervencion"
    DICTAMEN = "dictamen"
    DECRETO = "decreto"
    AUTORIZADO = "autorizado"


ETIQUETA_PASO: dict[Paso, str] = {
    Paso.PREVENTIVA: "Falta la imputación preventiva (Contaduría)",
    Paso.FACTIBILIDAD: "Falta la factibilidad financiera (Secretaría de Hacienda)",
    Paso.INTERVENCION: "Falta la intervención preventiva (Auditoría)",
    Paso.DICTAMEN: "Falta el dictamen (Asesoría Letrada)",
    Paso.DECRETO: "Falta registrar el decreto (Intendencia)",
    Paso.AUTORIZADO: "Gasto autorizado por decreto",
}

MAX_LINEAS = 20
LARGO_TEXTO = 4000
LARGO_FORMA = 120
MINIMO_MOTIVO = 10
LARGO_MOTIVO = 1000
NUMERO_MAXIMO = 999_999
_MILES = re.compile(r"^\d{1,3}(\.\d{3})+$")


def leer_importe(valor: str | Decimal | int, que: str = "el importe") -> Decimal:
    """Importe en pesos, mayor que cero. Acepta «1.123.303,74», «1123303,74» o «1123303.74»."""
    if isinstance(valor, (bool, float)):
        raise GastoInvalido(f"{que.capitalize()} no es un número válido.")
    if isinstance(valor, str):
        limpio = valor.strip().replace(" ", "").replace("$", "")
        if "," in limpio:
            limpio = limpio.replace(".", "").replace(",", ".")
        elif _MILES.match(limpio):
            limpio = limpio.replace(".", "")
        valor = limpio
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError) as exc:
        raise GastoInvalido(f"{que.capitalize()} no es un número válido.") from exc
    if not numero.is_finite():
        raise GastoInvalido(f"{que.capitalize()} no es un número válido.")
    if numero != numero.quantize(Decimal("0.01")):
        raise GastoInvalido(f"{que.capitalize()} va con hasta 2 decimales.")
    if numero <= 0:
        raise GastoInvalido(f"{que.capitalize()} tiene que ser mayor que cero.")
    if numero > IMPORTE_MAXIMO:
        raise GastoInvalido(f"{que.capitalize()} es demasiado grande.")
    return importe(numero)


def leer_afectado(valor: str | Decimal | int) -> Decimal:
    """Lo afectado fuera del sistema: puede ser cero."""
    if isinstance(valor, str) and valor.strip() in {"0", "0,00", "0.00"}:
        return Decimal("0.00")
    if isinstance(valor, (Decimal, int)) and not isinstance(valor, bool) and valor == 0:
        return Decimal("0.00")
    return leer_importe(valor, "lo afectado")


def validar_texto(valor: str | None, que: str, minimo: int = 3, maximo: int = LARGO_TEXTO) -> str:
    limpio = (valor or "").strip()
    if len(limpio) < minimo:
        raise GastoInvalido(f"Escribí {que} (al menos {minimo} caracteres).")
    if len(limpio) > maximo:
        raise GastoInvalido(f"{que.capitalize()} no puede superar {maximo} caracteres.")
    return limpio


def validar_motivo(valor: str | None) -> str:
    return validar_texto(valor, "el motivo", MINIMO_MOTIVO, LARGO_MOTIVO)


def validar_numero(valor: int, que: str) -> int:
    if isinstance(valor, bool) or not 1 <= valor <= NUMERO_MAXIMO:
        raise GastoInvalido(f"El número de {que} va de 1 a {NUMERO_MAXIMO}.")
    return valor


def validar_forma(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if not 3 <= len(limpio) <= LARGO_FORMA:
        raise GastoInvalido(f"La forma de contratación va de 3 a {LARGO_FORMA} caracteres.")
    return limpio


# --- Preventiva ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineaPreventiva:
    partida: str
    importe: Decimal


def validar_lineas(
    lineas: Iterable[tuple[str, str | Decimal]], total: Decimal
) -> list[LineaPreventiva]:
    """Una o más partidas, sin repetir; los importes suman exactamente lo adjudicado."""
    salida: list[LineaPreventiva] = []
    vistas: set[str] = set()
    for partida, valor in lineas:
        codigo = (partida or "").strip()
        if not codigo:
            raise GastoInvalido("Elegí la partida de cada renglón.")
        if codigo in vistas:
            raise GastoInvalido("Cada partida va una sola vez en la preventiva.")
        vistas.add(codigo)
        salida.append(
            LineaPreventiva(codigo, leer_importe(valor, f"el importe de la partida {codigo}"))
        )
    if not salida:
        raise GastoInvalido("La preventiva necesita al menos una partida.")
    if len(salida) > MAX_LINEAS:
        raise GastoInvalido(f"La preventiva lleva hasta {MAX_LINEAS} partidas.")
    suma = sum((linea.importe for linea in salida), Decimal("0.00"))
    if suma != total:
        raise GastoInvalido(
            f"Los importes suman {formatear_pesos(suma)} y lo adjudicado es "
            f"{formatear_pesos(total)}: tienen que coincidir."
        )
    return salida


def saldo_partida(
    credito_vigente: Decimal, afectado_previo: Decimal, preventivas: Decimal
) -> Decimal:
    """Saldo disponible = crédito vigente − lo afectado antes del sistema − preventivas emitidas."""
    return importe(credito_vigente - afectado_previo - preventivas)


def exigir_saldo(partida: str, monto: Decimal, saldo: Decimal) -> None:
    if monto > saldo:
        raise GastoInvalido(
            f"La partida {partida} no tiene saldo suficiente: el saldo es {formatear_pesos(saldo)} "
            f"y la preventiva pide {formatear_pesos(monto)}."
        )


# --- En qué paso está --------------------------------------------------------------------------


def paso_actual(
    *,
    hay_preventiva: bool,
    con_factibilidad: bool,
    ultima_intervencion: ResultadoIntervencion | None,
    dictamen_conforme_vigente: bool,
    hay_decreto: bool,
) -> Paso:
    """El paso que falta. Una intervención observada vuelve a pedir intervención; el dictamen
    cuenta solo si es conforme y posterior a la última intervención."""
    if not hay_preventiva:
        return Paso.PREVENTIVA
    if not con_factibilidad:
        return Paso.FACTIBILIDAD
    if ultima_intervencion is None or ultima_intervencion == ResultadoIntervencion.OBSERVADA:
        return Paso.INTERVENCION
    if not dictamen_conforme_vigente:
        return Paso.DICTAMEN
    if not hay_decreto:
        return Paso.DECRETO
    return Paso.AUTORIZADO


def exigir_paso(actual: Paso, esperado: Paso) -> None:
    if actual != esperado:
        raise GastoInvalido(f"Todavía no corresponde este paso: {ETIQUETA_PASO[actual].lower()}.")


def partida_con_puntos(codigo: str) -> str:
    """`20102010232` → `02/01/02/01/02/32`, como la imprime Contaduría (11 dígitos: el primero es
    el tipo y el resto va de a pares). Si no tiene 11 dígitos se devuelve igual."""
    if len(codigo) != 11 or not codigo.isdigit():
        return codigo
    resto = codigo[1:]
    return "0" + codigo[0] + "/" + "/".join(resto[i : i + 2] for i in range(0, 10, 2))
