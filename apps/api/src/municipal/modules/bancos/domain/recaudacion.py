"""Canales de recaudación: reconocer en el extracto del banco por dónde entró cada cobro.

Cada canal (Plus Pago, Red Link, Pago Fácil, tarjetas, transferencias…) tiene las frases con que
el banco escribe sus **créditos** y, si cobra comisión aparte, las de sus **débitos de comisión**.
Las frases se cargan en Tesorería → Configuración: no están fijas en el código (las de fábrica son
las que aparecen en el resumen del Banco San Juan, cuenta 640, de 2026).

Reglas:

- Un crédito del extracto es del canal cuya frase de crédito aparece en el concepto; un débito, del
  canal cuya frase de comisión aparece. Se compara sin mayúsculas, tildes ni signos, por palabras
  enteras. Gana el primer canal según su orden.
- El renglón «I.V.A.» que viene justo después de un renglón de un canal (mismo día) es el IVA de
  su comisión: va a ese canal, como comisión. Si antes hay otro renglón, queda sin canal.
- Una transferencia entre cuentas del propio municipio no es recaudación (ver
  `reglas.transferencia_propia`).
- El asiento de la recaudación va siempre por el **bruto** (ver `asientos.asiento_recaudacion`).
  Si el canal acredita el neto (ya descontada la comisión), el bruto sale de la liquidación y se
  carga en el movimiento; mientras falte, el asiento queda incompleto.
- Un canal que acredita el neto puede tener el **porcentaje** que descuenta la empresa (con IVA).
  Sirve para reconocer que la diferencia entre lo cobrado y lo acreditado es su comisión. Si varía
  o no se sabe, queda vacío.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

from municipal.modules.bancos.domain.reglas import BancoInvalido, _normalizar, leer_importe

LARGO_NOMBRE = 80
LARGO_FRASES = 500
MAXIMO_FRASES = 20
CENTAVO = Decimal("0.01")
# Cuánto se puede apartar la comisión de su porcentaje: la empresa redondea cobro por cobro.
MARGEN_COMISION = Decimal("1.00")
MARGEN_RELATIVO = Decimal("0.00005")  # de lo cobrado
# Días entre el cobro en el libro y la acreditación, para aparearlos por el porcentaje.
DIAS_PORCENTAJE = 10


class Acredita(StrEnum):
    BRUTO = "bruto"  # el banco acredita el total cobrado; la comisión, si hay, la debita aparte
    NETO = "neto"  # el banco acredita lo cobrado menos la comisión


ETIQUETA_ACREDITA = {
    Acredita.BRUTO: "El total cobrado (la comisión se debita aparte)",
    Acredita.NETO: "El neto (ya descontada la comisión)",
}


@dataclass(frozen=True, slots=True)
class Canal:
    id: object
    nombre: str
    frases_credito: tuple[str, ...]
    frases_comision: tuple[str, ...] = ()
    acredita: Acredita = Acredita.BRUTO
    # Cómo figuran sus cobros en el libro banco (por ejemplo, «PLUS PAGO» o «RECAUD.RED LINK» en
    # el libro del sistema anterior), para conciliar el canal por el total del mes.
    frases_libro: tuple[str, ...] = ()
    porcentaje: Decimal | None = None
    # Porcentajes de la comisión que el banco debita aparte, sin IVA (ver `comision_lotes.py`).
    tasas_comision: tuple[Decimal, ...] = ()


class Clase(StrEnum):
    RECAUDACION = "recaudacion"
    COMISION = "comision"


@dataclass(frozen=True, slots=True)
class Clasificado:
    canal: Canal
    clase: Clase


def validar_nombre(valor: str | None) -> str:
    nombre = " ".join((valor or "").split())
    if not nombre:
        raise BancoInvalido("Escribí el nombre del canal. Ejemplo: «Plus Pago».")
    if len(nombre) > LARGO_NOMBRE:
        raise BancoInvalido(f"El nombre puede tener hasta {LARGO_NOMBRE} caracteres.")
    return nombre


def leer_frases(valor: str | None, *, obligatorio: bool) -> tuple[str, ...]:
    """Frases separadas por punto y coma o por renglón. Devuelve el texto tal cual (sin repetir)."""
    texto = valor or ""
    if len(texto) > LARGO_FRASES:
        raise BancoInvalido(f"Las frases pueden ocupar hasta {LARGO_FRASES} caracteres.")
    salida: list[str] = []
    vistas: set[str] = set()
    for parte in re.split(r"[;\n]", texto):
        frase = " ".join(parte.split())
        clave = _normalizar(frase)
        if not clave or clave in vistas:
            continue
        if len(clave) < 3:
            raise BancoInvalido(
                f"«{frase}» es muy corta: escribí al menos 3 letras, como figura en el extracto."
            )
        vistas.add(clave)
        salida.append(frase)
    if len(salida) > MAXIMO_FRASES:
        raise BancoInvalido(f"Cargá hasta {MAXIMO_FRASES} frases por campo.")
    if obligatorio and not salida:
        raise BancoInvalido(
            "Escribí al menos una frase de cómo figura el crédito en el extracto. "
            "Ejemplo: «CR BOTON PAGO»."
        )
    return tuple(salida)


def unir_frases(frases: tuple[str, ...] | list[str]) -> str:
    return "; ".join(frases)


def leer_acredita(valor: str | None) -> Acredita:
    try:
        return Acredita((valor or "").strip())
    except ValueError as exc:
        raise BancoInvalido("Elegí si el banco acredita el total cobrado o el neto.") from exc


def leer_porcentaje(valor: str | None, acredita: Acredita) -> Decimal | None:
    """El porcentaje que descuenta la empresa, «4,84». Vacío = no se sabe o varía."""
    texto = (valor or "").replace("%", "").strip()
    if not texto:
        return None
    if acredita != Acredita.NETO:
        raise BancoInvalido(
            "El porcentaje va solo si el banco acredita el neto: si acredita el total, la "
            "comisión se debita aparte."
        )
    if not re.fullmatch(r"\d{1,2}([.,]\d{1,4})?", texto):
        raise BancoInvalido("Escribí el porcentaje con hasta 4 decimales. Ejemplo: 4,84.")
    try:
        numero = Decimal(texto.replace(",", "."))
    except InvalidOperation as exc:  # pragma: no cover - lo filtra la expresión de arriba
        raise BancoInvalido("El porcentaje no es válido. Ejemplo: 4,84.") from exc
    if numero <= 0:
        raise BancoInvalido(
            "El porcentaje tiene que ser mayor a cero. Si no se sabe, dejalo vacío."
        )
    return numero.quantize(Decimal("0.0001"))


def comision_esperada(bruto: Decimal, porcentaje: Decimal) -> Decimal:
    return (bruto * porcentaje / 100).quantize(CENTAVO, ROUND_HALF_UP)


def coincide_comision(bruto: Decimal, comision: Decimal, porcentaje: Decimal | None) -> bool:
    """Si la diferencia entre lo cobrado y lo acreditado es la comisión de la empresa."""
    if porcentaje is None or bruto <= 0 or comision <= 0:
        return False
    margen = max(MARGEN_COMISION, bruto * MARGEN_RELATIVO)
    return abs(comision_esperada(bruto, porcentaje) - comision) <= margen


def aparear_por_porcentaje(
    banco: list[tuple[object, date, Decimal]],
    libro: list[tuple[object, date, Decimal]],
    porcentaje: Decimal,
    dias: int = DIAS_PORCENTAJE,
) -> list[tuple[object, object]]:
    """Cada acreditación (el neto) con el cobro del libro (el bruto) del que se descontó justo el
    porcentaje, a no más de ``dias``. Solo sin dudas: uno con uno, sin otro candidato."""
    del_banco: dict[object, list[object]] = {}
    del_libro: dict[object, list[object]] = {}
    for clave_b, fecha_b, neto in banco:
        for clave_l, fecha_l, bruto in libro:
            if abs((fecha_b - fecha_l).days) <= dias and coincide_comision(
                bruto, bruto - neto, porcentaje
            ):
                del_banco.setdefault(clave_b, []).append(clave_l)
                del_libro.setdefault(clave_l, []).append(clave_b)
    return [
        (b, ls[0]) for b, ls in del_banco.items() if len(ls) == 1 and len(del_libro[ls[0]]) == 1
    ]


def _contiene(texto: str, frase: str) -> bool:
    clave = _normalizar(frase)
    return bool(clave) and f" {clave} " in f" {texto} "


def _es_iva(texto: str) -> bool:
    return texto.startswith("i v a") or texto.startswith("iva ") or texto == "iva"


def es_iva(concepto: str) -> bool:
    return _es_iva(_normalizar(concepto))


def canal_del_concepto(concepto: str, importe: Decimal, canales: list[Canal]) -> Clasificado | None:
    """El canal de un renglón suelto, sin mirar los vecinos (para el IVA, ver `clasificar`)."""
    texto = _normalizar(concepto)
    for c in canales:
        frases = c.frases_credito if importe > 0 else c.frases_comision
        if any(_contiene(texto, f) for f in frases):
            return Clasificado(c, Clase.RECAUDACION if importe > 0 else Clase.COMISION)
    return None


def canal_del_libro(concepto: str, canales: list[Canal]) -> Canal | None:
    """El canal de un cobro del libro banco, según las frases del libro de cada canal."""
    texto = _normalizar(concepto)
    for c in canales:
        if any(_contiene(texto, f) for f in c.frases_libro):
            return c
    return None


@dataclass(frozen=True, slots=True)
class RenglonBanco:
    clave: object
    fecha: date
    concepto: str
    importe: Decimal  # con signo
    comprobante: str = ""


def clasificar(
    renglones: list[RenglonBanco],
    canales: list[Canal],
    es_propia: Callable[[str], bool] | None = None,
) -> dict[object, Clasificado]:
    """Canal de cada renglón del extracto que lo tenga, en el orden del extracto.

    ``es_propia``: función ``(concepto) -> bool`` que reconoce las transferencias entre cuentas
    del municipio (no son recaudación).
    """
    salida: dict[object, Clasificado] = {}
    # Comisiones reconocidas por su texto, por día y comprobante: el IVA de una comisión lleva el
    # mismo número de comprobante (por ejemplo, «DB COMICION BOTON DE PAGO» e «I.V.A.», ambos
    # comprobante 2400970026), aunque en el extracto no quede justo debajo.
    por_comprobante: dict[tuple[date, str], Canal] = {}
    for r in renglones:
        comprobante = r.comprobante.strip()
        if r.importe < 0 and comprobante:
            h = canal_del_concepto(r.concepto, r.importe, canales)
            if h is not None and h.clase == Clase.COMISION:
                por_comprobante.setdefault((r.fecha, comprobante), h.canal)
    # Canal y comprobante del renglón anterior, para el IVA que viene justo debajo de su comisión.
    anterior: tuple[date, Canal, str] | None = None
    for r in renglones:
        hallado = None
        if not (r.importe > 0 and es_propia is not None and es_propia(r.concepto)):
            hallado = canal_del_concepto(r.concepto, r.importe, canales)
        if hallado is None and r.importe < 0 and _es_iva(_normalizar(r.concepto)):
            del_comprobante = por_comprobante.get((r.fecha, r.comprobante.strip()))
            if del_comprobante is not None:
                hallado = Clasificado(del_comprobante, Clase.COMISION)
            elif (
                anterior is not None
                and anterior[0] == r.fecha
                # Si los dos traen comprobante, tienen que coincidir.
                and (
                    not r.comprobante.strip()
                    or not anterior[2]
                    or anterior[2] == r.comprobante.strip()
                )
            ):
                hallado = Clasificado(anterior[1], Clase.COMISION)
        if hallado is None:
            anterior = None
            continue
        salida[r.clave] = hallado
        anterior = (r.fecha, hallado.canal, r.comprobante.strip())
    return salida


def leer_bruto(valor: str | Decimal | None, neto: Decimal) -> Decimal | None:
    """El bruto de la liquidación: vacío = no se sabe todavía; si se carga, no menor al neto."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    bruto = leer_importe(valor, "el bruto")
    if bruto < neto:
        raise BancoInvalido(
            "El bruto es lo cobrado antes de la comisión: no puede ser menor a lo que acreditó "
            "el banco."
        )
    return bruto
