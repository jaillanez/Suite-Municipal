"""Asientos del libro diario, libro mayor y balance de sumas y saldos.

Reglas de partida doble (no dependen del municipio):

- Un asiento tiene al menos dos líneas; cada línea va al Debe o al Haber (no a los dos) con un
  importe mayor que cero.
- El total del Debe es igual al del Haber.
- Una misma cuenta no se repite en el mismo lado del asiento (se suman en una sola línea).
- La fecha no puede ser futura. El ejercicio es el año calendario de la fecha.
- Un asiento registrado no se modifica: se anula con un contraasiento, que repite las líneas con
  Debe y Haber invertidos.

Las cuentas se identifican con ``cuenta:<uuid>`` (patrimonial) o ``partida:<código>`` (partida
presupuestaria), igual que los vínculos contables de Tesorería.

Saldo de una cuenta = Debe − Haber: positivo es saldo deudor, negativo acreedor.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from municipal.shared.domain.dinero import ImporteInvalido, formatear_pesos, importe

CERO = Decimal("0.00")
LARGO_CONCEPTO = 300
LARGO_DETALLE = 200
MAXIMO_LINEAS = 200


class AsientoInvalido(ValueError):
    """El asiento no cumple las reglas. El mensaje es para el usuario."""


@dataclass(frozen=True, slots=True)
class LineaNueva:
    cuenta: str  # cuenta:<uuid> | partida:<código>
    debe: Decimal
    haber: Decimal
    detalle: str = ""


def validar_concepto(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < 3:
        raise AsientoInvalido("Escribí el concepto del asiento (al menos 3 caracteres).")
    if len(limpio) > LARGO_CONCEPTO:
        raise AsientoInvalido(f"El concepto no puede superar {LARGO_CONCEPTO} caracteres.")
    return limpio


def validar_fecha(fecha: date, hoy: date) -> date:
    if fecha > hoy:
        raise AsientoInvalido("La fecha del asiento no puede ser posterior a hoy.")
    return fecha


def _monto(valor: Decimal | str | int, n: int, lado: str) -> Decimal:
    try:
        monto = importe(valor)
    except ImporteInvalido as exc:
        raise AsientoInvalido(f"Línea {n}: el {lado} no es un importe válido.") from exc
    if monto < CERO:
        raise AsientoInvalido(f"Línea {n}: el {lado} no puede ser negativo.")
    return monto


def validar_lineas(lineas: list[LineaNueva]) -> list[LineaNueva]:
    """Normaliza los importes y controla la partida doble. Devuelve las líneas listas."""
    if len(lineas) < 2:
        raise AsientoInvalido(
            "El asiento necesita al menos dos líneas: una al Debe y otra al Haber."
        )
    if len(lineas) > MAXIMO_LINEAS:
        raise AsientoInvalido(f"El asiento no puede tener más de {MAXIMO_LINEAS} líneas.")
    salida: list[LineaNueva] = []
    vistos: set[tuple[str, str]] = set()
    for n, li in enumerate(lineas, start=1):
        if not li.cuenta:
            raise AsientoInvalido(f"Línea {n}: elegí la cuenta.")
        debe = _monto(li.debe, n, "Debe")
        haber = _monto(li.haber, n, "Haber")
        if (debe > CERO) == (haber > CERO):
            raise AsientoInvalido(
                f"Línea {n}: cargá el importe en el Debe o en el Haber (uno solo, mayor que cero)."
            )
        lado = "debe" if debe > CERO else "haber"
        if (li.cuenta, lado) in vistos:
            raise AsientoInvalido(
                f"Línea {n}: la cuenta ya está en el {lado.capitalize()} de este asiento; "
                "sumá los importes en una sola línea."
            )
        vistos.add((li.cuenta, lado))
        detalle = " ".join((li.detalle or "").split())
        if len(detalle) > LARGO_DETALLE:
            raise AsientoInvalido(
                f"Línea {n}: el detalle no puede superar {LARGO_DETALLE} caracteres."
            )
        salida.append(LineaNueva(li.cuenta, debe, haber, detalle))
    debe_total = sum((x.debe for x in salida), CERO)
    haber_total = sum((x.haber for x in salida), CERO)
    if not any(x.debe > CERO for x in salida) or not any(x.haber > CERO for x in salida):
        raise AsientoInvalido("El asiento necesita al menos una línea al Debe y otra al Haber.")
    if debe_total != haber_total:
        dif = abs(debe_total - haber_total)
        raise AsientoInvalido(
            f"El asiento no balancea: el Debe suma {formatear_pesos(debe_total)} y el Haber "
            f"{formatear_pesos(haber_total)} (diferencia {formatear_pesos(dif)})."
        )
    return salida


def contraasiento(lineas: list[LineaNueva]) -> list[LineaNueva]:
    """Las mismas líneas con el Debe y el Haber invertidos."""
    return [LineaNueva(x.cuenta, x.haber, x.debe, x.detalle) for x in lineas]


# --- Libro mayor y balance -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MovimientoMayor:
    fecha: date
    numero: int
    debe: Decimal
    haber: Decimal


@dataclass(frozen=True, slots=True)
class RenglonMayor:
    movimiento: MovimientoMayor
    saldo: Decimal


def mayor(saldo_anterior: Decimal, movimientos: list[MovimientoMayor]) -> list[RenglonMayor]:
    """Saldo acumulado renglón por renglón, en el orden recibido (fecha y número)."""
    saldo = saldo_anterior
    salida: list[RenglonMayor] = []
    for m in movimientos:
        saldo = saldo + m.debe - m.haber
        salida.append(RenglonMayor(m, saldo))
    return salida


@dataclass(frozen=True, slots=True)
class RenglonBalance:
    cuenta: str
    debe: Decimal
    haber: Decimal

    @property
    def saldo_deudor(self) -> Decimal:
        return max(self.debe - self.haber, CERO)

    @property
    def saldo_acreedor(self) -> Decimal:
        return max(self.haber - self.debe, CERO)


@dataclass(frozen=True, slots=True)
class TotalesBalance:
    debe: Decimal
    haber: Decimal
    saldo_deudor: Decimal
    saldo_acreedor: Decimal

    @property
    def cuadra(self) -> bool:
        return self.debe == self.haber and self.saldo_deudor == self.saldo_acreedor


def totales(renglones: list[RenglonBalance]) -> TotalesBalance:
    return TotalesBalance(
        debe=sum((r.debe for r in renglones), CERO),
        haber=sum((r.haber for r in renglones), CERO),
        saldo_deudor=sum((r.saldo_deudor for r in renglones), CERO),
        saldo_acreedor=sum((r.saldo_acreedor for r in renglones), CERO),
    )
