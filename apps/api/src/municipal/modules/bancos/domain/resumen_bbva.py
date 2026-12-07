"""Lectura del resumen de cuenta en PDF del BBVA («Resumen Institucional»).

Formato tomado del resumen real de octubre de 2026 de una cuenta corriente (que no está en el
repositorio). El texto plano del PDF (ver `pdf.py`, sin columnas) tiene, en la parte «Movimientos
en cuentas», por cada cuenta:

(Los números de estos ejemplos son inventados.)

- «CC $ 999-000000/1 (Cta.Cte.Bancaria) - Iva-Exento»: el tipo y el número de la cuenta.
- «SALDO ANTERIOR 1.000,00».
- Un renglón por movimiento: «05/10 D 569 DEBITO POR PAGO DE HABERES OL -400,00 600,00»: fecha
  (día y mes, sin año), origen (D o C, por el impuesto a los débitos y créditos), concepto, el
  importe (los débitos con signo menos) y el saldo.
- «SALDO AL 30 DE OCTUBRE 600,00» cierra la cuenta.

El resumen no trae el año: sale del período de la conciliación. El signo de cada importe se
controla con el saldo; si un saldo no cierra, no se carga nada.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import (
    LARGO_CONCEPTO,
    BancoInvalido,
    RenglonLeido,
    leer_saldo,
)
from municipal.modules.bancos.domain.resumen_banco import Elegidos, solo_digitos
from municipal.shared.domain.dinero import formatear_pesos

_MONTO = r"-?[\d.]+,\d{2}"
_CUENTA = re.compile(r"^\s*(CC|CA)\s*(?:\$|U\$S|USD)?\s*(\d[\d\-/]*\d)\s*\(.*\)\s*-")
_ANTERIOR = re.compile(rf"^\s*SALDO ANTERIOR\s+({_MONTO})\s*$")
_MOVIMIENTO = re.compile(rf"^\s*(\d{{2}})/(\d{{2}})\s+(\S.*?)\s+({_MONTO})\s+({_MONTO})\s*$")
_CIERRE = re.compile(rf"^\s*SALDO AL (\d{{1,2}}) DE ([A-ZÁÉÍÓÚ]+)\s+({_MONTO})\s*$")
_ORIGEN = re.compile(r"^[DC]\s+")
_MESES = {
    m: i
    for i, m in enumerate(
        (
            "ENERO",
            "FEBRERO",
            "MARZO",
            "ABRIL",
            "MAYO",
            "JUNIO",
            "JULIO",
            "AGOSTO",
            "SEPTIEMBRE",
            "OCTUBRE",
            "NOVIEMBRE",
            "DICIEMBRE",
        ),
        start=1,
    )
}
_MESES["SETIEMBRE"] = 9


def es_resumen_bbva(texto: str) -> bool:
    return "BBVA" in texto and "Movimientos en cuentas" in texto


@dataclass(slots=True)
class _Cuenta:
    numero: str
    saldo_inicial: Decimal
    saldo: Decimal
    # (día, mes, concepto, importe, número de renglón)
    movimientos: list[tuple[int, int, str, Decimal, int]] = field(default_factory=list)
    cierre: tuple[int, int] | None = None


def _monto(valor: str) -> Decimal:
    return leer_saldo(valor, "un importe del resumen")


def _leer_cuentas(texto: str) -> list[_Cuenta]:
    cuentas: list[_Cuenta] = []
    numero = ""
    actual: _Cuenta | None = None
    en_movimientos = False
    for linea in texto.splitlines():
        if "Movimientos en cuentas" in linea:
            en_movimientos = True
            continue
        if not en_movimientos:
            continue
        if (m := _CUENTA.match(linea)) is not None and actual is None:
            numero = m.group(2)
            continue
        if (m := _ANTERIOR.match(linea)) is not None:
            if actual is not None:
                raise BancoInvalido("El resumen no se puede leer: falta el saldo al cierre.")
            if not numero:
                raise BancoInvalido("El resumen no se puede leer: falta el número de cuenta.")
            saldo = _monto(m.group(1))
            actual = _Cuenta(numero, saldo, saldo)
            continue
        if actual is None:
            continue
        if (m := _CIERRE.match(linea)) is not None:
            mes = _MESES.get(m.group(2).upper())
            if mes is None:
                raise BancoInvalido(f"El mes «{m.group(2)[:15]}» del resumen no es válido.")
            final = _monto(m.group(3))
            if final != actual.saldo:
                raise BancoInvalido(
                    f"El resumen de la cuenta {actual.numero} cierra con "
                    f"{formatear_pesos(final)} pero sus movimientos dan "
                    f"{formatear_pesos(actual.saldo)}: no se cargó nada."
                )
            actual.cierre = (int(m.group(1)), mes)
            cuentas.append(actual)
            actual, numero = None, ""
            continue
        if (m := _MOVIMIENTO.match(linea)) is not None:
            dia, mes = int(m.group(1)), int(m.group(2))
            concepto = " ".join(_ORIGEN.sub("", m.group(3)).split())
            importe, nuevo = _monto(m.group(4)), _monto(m.group(5))
            n = len(actual.movimientos) + 1
            if actual.saldo + importe != nuevo or importe == 0:
                raise BancoInvalido(
                    f"Renglón {n} del resumen ({m.group(1)}/{m.group(2)} {concepto[:40]}): el "
                    f"saldo no cierra ({formatear_pesos(actual.saldo)} y "
                    f"{formatear_pesos(importe)} no dan {formatear_pesos(nuevo)}). "
                    "No se cargó nada."
                )
            actual.movimientos.append((dia, mes, concepto[:LARGO_CONCEPTO], importe, n))
            actual.saldo = nuevo
    if actual is not None:
        raise BancoInvalido("El resumen no se puede leer: falta el saldo al cierre.")
    if not cuentas:
        raise BancoInvalido(
            "No se reconoce el resumen del BBVA en el PDF: no se encontraron los movimientos "
            "de la cuenta."
        )
    return cuentas


def _fecha(dia: int, mes: int, hasta: date) -> date:
    """El resumen no trae el año: el del final de la conciliación (o el anterior, si el mes es
    posterior; por ejemplo, un movimiento de diciembre en una conciliación de enero)."""
    anio = hasta.year if mes <= hasta.month else hasta.year - 1
    try:
        return date(anio, mes, dia)
    except ValueError as exc:
        raise BancoInvalido(f"La fecha «{dia:02d}/{mes:02d}» del resumen no es válida.") from exc


def leer_resumen_bbva(texto: str, *, numero_cuenta: str, desde: date, hasta: date) -> Elegidos:
    """Los movimientos de la cuenta de la conciliación. Error si algo no cierra o no corresponde."""
    cuentas = _leer_cuentas(texto)
    nuestra = solo_digitos(numero_cuenta)
    if len(cuentas) > 1:
        elegidas = [c for c in cuentas if nuestra and nuestra in solo_digitos(c.numero)]
        if len(elegidas) != 1:
            numeros = ", ".join(c.numero for c in cuentas)
            raise BancoInvalido(
                f"El PDF trae las cuentas {numeros} y no se sabe cuál es la de la conciliación "
                f"(n.º {numero_cuenta or 'sin cargar'})."
            )
        cuenta = elegidas[0]
    else:
        cuenta = cuentas[0]
        pdf = solo_digitos(cuenta.numero)
        if nuestra and pdf and nuestra not in pdf and pdf not in nuestra:
            raise BancoInvalido(
                f"El PDF es de la cuenta {cuenta.numero} y la conciliación es de la cuenta "
                f"n.º {numero_cuenta}."
            )
    assert cuenta.cierre is not None
    cierre = _fecha(*cuenta.cierre, hasta)
    if not desde <= cierre <= hasta:
        raise BancoInvalido(
            f"El resumen cierra el {cierre.strftime('%d/%m/%Y')}: no cae dentro del período de "
            f"la conciliación ({desde.strftime('%d/%m/%Y')} al {hasta.strftime('%d/%m/%Y')})."
        )
    renglones = [
        RenglonLeido(_fecha(d, m, cierre), concepto, "", importe, n)
        for d, m, concepto, importe, n in cuenta.movimientos
    ]
    inicio = min((r.fecha for r in renglones), default=cierre)
    return Elegidos(cuenta.numero, inicio, cierre, cuenta.saldo_inicial, cuenta.saldo, renglones)
