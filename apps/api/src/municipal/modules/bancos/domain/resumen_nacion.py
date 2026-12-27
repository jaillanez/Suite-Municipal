"""Lectura de los dos PDF de cuenta corriente del Banco Nación.

Formatos tomados de los PDF reales de enero a noviembre de 2026 (que no están en el repositorio).
Los dos salen del texto plano (ver `pdf.py`, sin columnas).

(Los números de estos ejemplos son inventados.)

**Estado de cuenta** (mensual, o las dos quincenas del mes en un mismo PDF):

- «RESUMEN DE EMISION QUINCENAL PERIODO: 30/12/2025 AL 16/01/2026». La primera fecha es la del
  cierre del resumen anterior, y sus movimientos ya están en ese otro resumen.
- «NRO. CUENTA SUCURSAL …» y debajo «4749999999 SAN JUAN 0110…»: la cuenta y el CBU.
- «SALDO ANTERIOR 1.000,00», un renglón por movimiento («19/01/26 COMIS. PRUEBA 3257 10,00
  990,00»: fecha, concepto, comprobante, importe y saldo) y «SALDO FINAL 990,00».
- El importe no dice si es débito o crédito: sale del saldo.

**Últimos movimientos** (lo que se baja del home banking en cualquier momento):

- «30/04/2026 3281 I.V.A. BASE $ -10,00 $ 1.000,00», del más nuevo al más viejo. No dice la cuenta
  ni el período. El saldo de cada renglón es el de **antes** del movimiento, como en su Excel.
- Puede traer varios meses: se toman los movimientos del período de la conciliación.

Si un saldo no cierra, no se carga nada. Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import (
    LARGO_COMPROBANTE,
    LARGO_CONCEPTO,
    BancoInvalido,
    RenglonLeido,
    leer_fecha_celda,
    leer_importe_firmado,
    leer_saldo,
)
from municipal.modules.bancos.domain.resumen_banco import Elegidos, Resumen
from municipal.shared.domain.dinero import formatear_pesos

_MONTO = r"-?[\d.]+,\d{2}-?"
_PERIODO = re.compile(
    r"RESUMEN DE EMISION .*PERIODO:\s*(\d{2}/\d{2}/\d{4})\s+AL\s+(\d{2}/\d{2}/\d{4})"
)
_CUENTA = re.compile(r"^\s*(\d{6,})\s+\D.*\s\d{22}\s*$")
_ANTERIOR = re.compile(rf"^\s*SALDO ANTERIOR\s+({_MONTO})\s*$")
_FINAL = re.compile(rf"^\s*SALDO FINAL\s+({_MONTO})\s*$")
_EMPIEZA = re.compile(r"^\s*\d{2}/\d{2}/\d{2}(\d{2})?\s")
_MOVIMIENTO = re.compile(
    rf"^\s*(\d{{2}}/\d{{2}}/\d{{2}})\s+(\S.*?)(?:\s+(\d+))?\s+({_MONTO})\s+({_MONTO})\s*$"
)
_ULTIMO = re.compile(
    r"^\s*(\d{2}/\d{2}/\d{4})\s+(?:(\d+)\s+)?(\S.*?)\s+"
    r"\$ ?(-?[\d.]+,\d{2})\s+\$ ?(-?[\d.]+,\d{2})\s*$"
)
_TITULOS_ULTIMOS = re.compile(r"Fecha\s+Comprobante\s+Concepto\s+(Importe|Monto)\s+Saldo")


def es_resumen_nacion(texto: str) -> bool:
    return "NACION ARGENTINA" in texto and _PERIODO.search(texto) is not None


def es_ultimos_movimientos_nacion(texto: str) -> bool:
    return "ltimos movimientos" in texto and _TITULOS_ULTIMOS.search(texto) is not None


def _monto(valor: str) -> Decimal:
    signo = "-" if "-" in valor else ""
    return leer_saldo(signo + valor.replace("-", ""), "un importe del resumen")


def _no_cierra(numero: int, que: str, a: Decimal, importe: Decimal, b: Decimal) -> BancoInvalido:
    return BancoInvalido(
        f"Renglón {numero} del resumen ({que}): el saldo no cierra ({formatear_pesos(a)} y "
        f"{formatear_pesos(importe)} no dan {formatear_pesos(b)}). No se cargó nada."
    )


def _desde(cierre_anterior: date, hasta: date, renglones: list[RenglonLeido]) -> date:
    """El primer día del resumen. El banco cierra el último día hábil: el resumen de enero puede
    empezar el 31/12. Si en esos días del mes anterior no hubo movimientos, el resumen vale
    desde el día 1 (el saldo es el mismo) y entra en la conciliación del mes."""
    desde = cierre_anterior + timedelta(days=1)
    primero = hasta.replace(day=1)
    if desde < primero and all(r.fecha >= primero for r in renglones):
        return primero
    return desde


def leer_resumenes_nacion(texto: str) -> list[Resumen]:
    """Los estados de cuenta del PDF, en el orden del período. Error si algo no cierra."""
    resumenes: list[Resumen] = []
    periodo: tuple[date, date] | None = None
    cuenta = ""
    actual: Resumen | None = None
    saldo = Decimal("0")
    for linea in texto.splitlines():
        if (m := _PERIODO.search(linea)) is not None:
            nuevo = leer_fecha_celda(m.group(1)), leer_fecha_celda(m.group(2))
            if actual is not None and nuevo != periodo:
                raise BancoInvalido("El resumen no se puede leer: falta el saldo final.")
            periodo = nuevo
            continue
        if (m := _CUENTA.match(linea)) is not None:
            if actual is not None and m.group(1) != actual.cuenta:
                raise BancoInvalido("El resumen no se puede leer: falta el saldo final.")
            cuenta = m.group(1)
            continue
        if (m := _ANTERIOR.match(linea)) is not None:
            if actual is not None or periodo is None or not cuenta:
                raise BancoInvalido("El resumen no se puede leer: falta el período o la cuenta.")
            saldo = _monto(m.group(1))
            actual = Resumen(cuenta, *periodo, saldo)
            continue
        if (m := _FINAL.match(linea)) is not None:
            if actual is None:
                raise BancoInvalido("El resumen no se puede leer: falta el saldo anterior.")
            final = _monto(m.group(1))
            if final != saldo:
                raise BancoInvalido(
                    f"El resumen de la cuenta {actual.cuenta} cierra con "
                    f"{formatear_pesos(final)} pero sus movimientos dan {formatear_pesos(saldo)}: "
                    "no se cargó nada."
                )
            actual.saldo_final = final
            actual.desde = _desde(actual.desde, actual.hasta, actual.renglones)
            resumenes.append(actual)
            actual, periodo, cuenta = None, None, ""
            continue
        if _EMPIEZA.match(linea) is None:
            continue
        numero = len(actual.renglones) + 1 if actual is not None else 1
        m = _MOVIMIENTO.match(linea)
        if actual is None or m is None:
            raise BancoInvalido(
                f"El resumen no se puede leer en el renglón {numero}: no se cargó nada."
            )
        dia, concepto, comprobante = m.group(1), " ".join(m.group(2).split()), m.group(3) or ""
        monto, siguiente = abs(_monto(m.group(4))), _monto(m.group(5))
        if monto != 0 and saldo - monto == siguiente:
            importe = -monto
        elif monto != 0 and saldo + monto == siguiente:
            importe = monto
        else:
            raise _no_cierra(numero, f"{dia} {concepto[:40]}", saldo, monto, siguiente)
        saldo = siguiente
        actual.renglones.append(
            RenglonLeido(
                leer_fecha_celda(dia),
                concepto[:LARGO_CONCEPTO],
                comprobante[:LARGO_COMPROBANTE],
                importe,
                numero,
            )
        )
    if actual is not None:
        raise BancoInvalido("El resumen no se puede leer: falta el saldo final.")
    if not resumenes:
        raise BancoInvalido("El resumen del Banco Nación no trae el saldo anterior ni el final.")
    resumenes.sort(key=lambda r: r.hasta)
    return resumenes


def leer_ultimos_movimientos_nacion(texto: str, *, desde: date, hasta: date) -> Elegidos:
    """Los movimientos del período, del más viejo al más nuevo, con el saldo de antes del primero
    y el de después del último. El PDF no dice la cuenta: la controlan esos dos saldos, que tienen
    que ser los de la conciliación."""
    leidos: list[tuple[RenglonLeido, Decimal]] = []
    for linea in texto.splitlines():
        if _EMPIEZA.match(linea) is None:
            continue
        numero = len(leidos) + 1
        m = _ULTIMO.match(linea)
        if m is None:
            raise BancoInvalido(
                f"El PDF no se puede leer en el renglón {numero}: no se cargó nada."
            )
        r = RenglonLeido(
            leer_fecha_celda(m.group(1)),
            " ".join(m.group(3).split())[:LARGO_CONCEPTO],
            (m.group(2) or "")[:LARGO_COMPROBANTE],
            leer_importe_firmado(m.group(4)),
            numero,
        )
        leidos.append((r, leer_saldo(m.group(5), "un saldo del PDF")))
    leidos.reverse()
    for (a, saldo), (b, siguiente) in zip(leidos, leidos[1:], strict=False):
        if saldo + a.importe != siguiente or a.fecha > b.fecha:
            que = f"{a.fecha.strftime('%d/%m/%Y')} {a.concepto[:40]}"
            raise _no_cierra(a.fila, que, saldo, a.importe, siguiente)
    dentro = [(r, s) for r, s in leidos if desde <= r.fecha <= hasta]
    if not dentro:
        raise BancoInvalido(
            f"El PDF no trae movimientos del {desde.strftime('%d/%m/%Y')} al "
            f"{hasta.strftime('%d/%m/%Y')}."
        )
    ultimo, antes_del_ultimo = dentro[-1]
    return Elegidos(
        "",
        desde,
        hasta,
        dentro[0][1],
        antes_del_ultimo + ultimo.importe,
        [
            RenglonLeido(r.fecha, r.concepto, r.comprobante, r.importe, i)
            for i, (r, _) in enumerate(dentro, start=1)
        ],
    )
