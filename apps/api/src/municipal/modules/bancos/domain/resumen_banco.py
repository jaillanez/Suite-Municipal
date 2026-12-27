"""Lectura del resumen de cuenta corriente en PDF del Banco San Juan.

Formato tomado de los resúmenes reales de octubre de 2026 (mensuales y quincenales). El texto
del PDF, sacado respetando las columnas (ver `pdf.py`), tiene:

(Los números de estos ejemplos son inventados.)

- En cada hoja: «Periodo del dd/mm/aa al dd/mm/aa» y «MOVIMIENTOS DE CUENTA CORRIENTE: 999/1-001».
- «SALDO DEL PERIODO ANTERIOR  1.000,00» abre un resumen.
- Un renglón por movimiento: «30/09/26  FV COM CONVENIO RECAUDAC NRO.1234567  10,00  990,00»:
  fecha, concepto, el importe (en la columna Débito o Crédito) y el saldo. Si el movimiento tiene
  detalle (quién transfirió, por ejemplo), va en la línea siguiente.
- «>>> SALDO AL CIERRE DE CUENTA CORRIENTE: 999/1-001  990,00» cierra el resumen.

Un PDF puede traer más de un resumen (por ejemplo, las dos quincenas del mes). El signo de cada
importe sale del saldo: si el saldo baja, es un débito; si sube, un crédito. Si un saldo no
cierra, no se carga nada.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import (
    LARGO_COMPROBANTE,
    LARGO_CONCEPTO,
    BancoInvalido,
    RenglonLeido,
    leer_saldo,
)
from municipal.shared.domain.dinero import formatear_pesos

# El banco escribe los importes menores a un peso sin el cero: «,99».
_MONTO = r"-?(?:\d[\d.]*)?,\d{2}-?"
_FECHA = r"\d{2}/\d{2}/\d{2}"
_PERIODO = re.compile(rf"Periodo del ({_FECHA}) al ({_FECHA})")
_CUENTA = re.compile(r"MOVIMIENTOS DE CUENTA CORRIENTE:\s*(\S+)")
_ANTERIOR = re.compile(rf"^\s*SALDO DEL PERIODO ANTERIOR\s+({_MONTO})\s*$")
_MOVIMIENTO = re.compile(rf"^\s*({_FECHA})\s+(\S.*?)\s{{2,}}({_MONTO})\s+({_MONTO})\s*$")
_CIERRE = re.compile(rf"^\s*>>>\s*SALDO AL CIERRE DE CUENTA CORRIENTE:\s*(\S+)\s+({_MONTO})\s*$")
_NRO = re.compile(r"\s*\bNRO\.?\s*([0-9A-Za-z]+)\b")
_SANGRIA = 5  # el detalle va debajo del concepto, con sangría


@dataclass(slots=True)
class Resumen:
    cuenta: str
    desde: date
    hasta: date
    saldo_inicial: Decimal
    saldo_final: Decimal | None = None
    renglones: list[RenglonLeido] = field(default_factory=list)


def _fecha(valor: str) -> date:
    d, m, a = (int(x) for x in valor.split("/"))
    try:
        return date(2000 + a, m, d)
    except ValueError as exc:
        raise BancoInvalido(f"La fecha «{valor}» del resumen no es válida.") from exc


def _monto(valor: str) -> Decimal:
    limpio = valor.strip()
    if limpio.endswith("-"):
        limpio = "-" + limpio[:-1]
    if limpio.lstrip("-").startswith(","):
        limpio = limpio.replace(",", "0,", 1)
    return leer_saldo(limpio, "un importe del resumen")


def _separar_comprobante(concepto: str) -> tuple[str, str]:
    m = _NRO.search(concepto)
    if m is None:
        return concepto, ""
    limpio = " ".join((concepto[: m.start()] + concepto[m.end() :]).split())
    return limpio, m.group(1)[:LARGO_COMPROBANTE]


def leer_resumenes(texto: str) -> list[Resumen]:
    """Los resúmenes del PDF, en el orden del período. Error si algo no cierra."""
    resumenes: list[Resumen] = []
    periodo: tuple[date, date] | None = None
    cuenta = ""
    actual: Resumen | None = None
    saldo = Decimal("0")
    ultimo: int | None = None  # índice del último renglón, para pegarle el detalle
    for linea in texto.splitlines():
        if (m := _PERIODO.search(linea)) is not None:
            periodo = (_fecha(m.group(1)), _fecha(m.group(2)))
        if (m := _CUENTA.search(linea)) is not None:
            cuenta = m.group(1)
            ultimo = None
            continue
        if (m := _ANTERIOR.match(linea)) is not None:
            if actual is not None:
                raise BancoInvalido("El resumen no se puede leer: falta el saldo al cierre.")
            if periodo is None or not cuenta:
                raise BancoInvalido("El resumen no se puede leer: falta el período o la cuenta.")
            saldo = _monto(m.group(1))
            actual = Resumen(cuenta, periodo[0], periodo[1], saldo)
            ultimo = None
            continue
        if (m := _CIERRE.match(linea)) is not None:
            if actual is None:
                raise BancoInvalido("El resumen no se puede leer: falta el saldo anterior.")
            final = _monto(m.group(2))
            if final != saldo:
                raise BancoInvalido(
                    f"El resumen de la cuenta {actual.cuenta} cierra con "
                    f"{formatear_pesos(final)} pero sus movimientos dan {formatear_pesos(saldo)}: "
                    "no se cargó nada."
                )
            actual.saldo_final = final
            resumenes.append(actual)
            actual, ultimo = None, None
            continue
        if (m := _MOVIMIENTO.match(linea)) is not None:
            if actual is None:
                raise BancoInvalido(
                    "El resumen no se puede leer: hay movimientos sin saldo anterior."
                )
            fecha, concepto = _fecha(m.group(1)), " ".join(m.group(2).split())
            monto, nuevo = abs(_monto(m.group(3))), _monto(m.group(4))
            numero = len(actual.renglones) + 1
            if saldo - monto == nuevo:
                importe = -monto
            elif saldo + monto == nuevo:
                importe = monto
            else:
                raise BancoInvalido(
                    f"Renglón {numero} del resumen ({m.group(1)} {concepto[:40]}): el saldo no "
                    f"cierra ({formatear_pesos(saldo)} y {formatear_pesos(monto)} no dan "
                    f"{formatear_pesos(nuevo)}). No se cargó nada."
                )
            if importe == 0:
                ultimo = None
                continue
            concepto, comprobante = _separar_comprobante(concepto)
            actual.renglones.append(
                RenglonLeido(fecha, concepto[:LARGO_CONCEPTO], comprobante, importe, numero)
            )
            saldo, ultimo = nuevo, len(actual.renglones) - 1
            continue
        detalle = " ".join(linea.split())
        sangria = len(linea) - len(linea.lstrip())
        if actual is not None and ultimo is not None and detalle and sangria >= _SANGRIA:
            r = actual.renglones[ultimo]
            actual.renglones[ultimo] = RenglonLeido(
                r.fecha,
                f"{r.concepto} · {detalle}"[:LARGO_CONCEPTO],
                r.comprobante,
                r.importe,
                r.fila,
            )
        ultimo = None  # solo la línea que sigue al movimiento es su detalle
    if actual is not None:
        raise BancoInvalido("El resumen no se puede leer: falta el saldo al cierre.")
    if not resumenes:
        raise BancoInvalido(
            "No se reconoce el resumen del banco en el PDF. Por ahora se leen los resúmenes de "
            "cuenta del Banco San Juan, del BBVA, del Santander y del Banco Nación; de otro banco, "
            "bajá el Excel o copiá sus filas y pegalas."
        )
    resumenes.sort(key=lambda r: r.desde)
    return resumenes


def solo_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor)


@dataclass(frozen=True, slots=True)
class Elegidos:
    cuenta: str
    desde: date
    hasta: date
    saldo_inicial: Decimal
    saldo_final: Decimal
    renglones: list[RenglonLeido]


def elegir(resumenes: list[Resumen], *, numero_cuenta: str, desde: date, hasta: date) -> Elegidos:
    """Los resúmenes del PDF que caen en el período de la conciliación, encadenados."""
    cuentas = {r.cuenta for r in resumenes}
    if len(cuentas) > 1:
        raise BancoInvalido("El PDF trae más de una cuenta: subí el resumen de una sola.")
    pdf = solo_digitos(resumenes[0].cuenta)
    nuestra = solo_digitos(numero_cuenta)
    if nuestra and pdf and nuestra not in pdf and pdf not in nuestra:
        raise BancoInvalido(
            f"El PDF es de la cuenta {resumenes[0].cuenta} y la conciliación es de la cuenta "
            f"n.º {numero_cuenta}."
        )
    dentro = [r for r in resumenes if desde <= r.desde and r.hasta <= hasta]
    if not dentro:
        periodos = ", ".join(
            f"{r.desde.strftime('%d/%m/%Y')} al {r.hasta.strftime('%d/%m/%Y')}" for r in resumenes
        )
        raise BancoInvalido(
            f"El PDF es del período {periodos}: no cae dentro del período de la conciliación "
            f"({desde.strftime('%d/%m/%Y')} al {hasta.strftime('%d/%m/%Y')})."
        )
    for a, b in zip(dentro, dentro[1:], strict=False):
        if a.saldo_final != b.saldo_inicial:
            cierre = formatear_pesos(a.saldo_final or Decimal(0))
            raise BancoInvalido(
                f"Los resúmenes del PDF no se encadenan: uno cierra el "
                f"{a.hasta.strftime('%d/%m/%Y')} con {cierre} y el "
                f"siguiente empieza con {formatear_pesos(b.saldo_inicial)}."
            )
    renglones: list[RenglonLeido] = []
    for r in dentro:
        renglones.extend(r.renglones)
    final = dentro[-1].saldo_final
    assert final is not None
    return Elegidos(
        dentro[0].cuenta,
        dentro[0].desde,
        dentro[-1].hasta,
        dentro[0].saldo_inicial,
        final,
        [
            RenglonLeido(x.fecha, x.concepto, x.comprobante, x.importe, i)
            for i, x in enumerate(renglones, start=1)
        ],
    )
