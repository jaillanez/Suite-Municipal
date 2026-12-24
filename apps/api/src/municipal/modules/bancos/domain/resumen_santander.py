"""Lectura del resumen de cuenta corriente en PDF del Banco Santander.

Formato tomado de los resúmenes reales de marzo a noviembre de 2026 (que no están en el
repositorio). El texto plano del PDF (ver `pdf.py`, sin columnas) tiene:

(Los números de estos ejemplos son inventados.)

- «Desde: 01/04/26» y «Hasta: 30/04/26»: el período.
- En cada hoja, «Cuenta Corriente Nº 999-000001/2  CBU: …». El PDF puede traer más de una cuenta;
  la que no se movió dice «No tenés movimientos en pesos este período.».
- «01/04/26 Saldo Inicial $ 1.000,00» abre la cuenta.
- Cada movimiento empieza con la fecha y termina con el importe y el saldo; en el medio puede tener
  el comprobante y el detalle, en el mismo renglón o en los siguientes:
  «01/04/26 11034090 Credito transf online banking emp», «De empresa sa / - var / 30000000007»,
  «$ 100,00 $ 1.100,00». Un saldo deudor es «-$ 50,00».
- « Saldo total $ 1.100,00» cierra la cuenta.

El importe no dice si es débito o crédito: sale del saldo. Si un saldo no cierra, no se carga nada.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import (
    LARGO_COMPROBANTE,
    LARGO_CONCEPTO,
    BancoInvalido,
    RenglonLeido,
    leer_saldo,
)
from municipal.modules.bancos.domain.resumen_banco import Resumen, solo_digitos
from municipal.shared.domain.dinero import formatear_pesos

_MONTO = r"-?\$ ?-?[\d.]+,\d{2}"
_FECHA = r"\d{2}/\d{2}/\d{2}"
_DESDE = re.compile(rf"Desde:\s*({_FECHA})")
_HASTA = re.compile(rf"Hasta:\s*({_FECHA})")
_CUENTA = re.compile(r"^\s*Cuenta Corriente N\S?\s*(\d[\d\-/]*\d)\s+CBU:")
_INICIAL = re.compile(rf"^\s*{_FECHA}\s+Saldo Inicial\s+({_MONTO})\s*$")
_CIERRE = re.compile(rf"^\s*Saldo total\s+({_MONTO})\s*$")
_EMPIEZA = re.compile(rf"^\s*({_FECHA})\s+(\S.*)$")
_TERMINA = re.compile(rf"^(.*?)\s*({_MONTO})\s+({_MONTO})\s*$")
_COMPROBANTE = re.compile(r"^(\d+)\s+(\S.*)$")
_DE_LA_HOJA = re.compile(
    r"^\s*(\d+\s+-\s+\d+|Fecha Comprobante Movimiento .*|Total\s+-?\$.*|\* Salvo error.*)?\s*$"
)


def es_resumen_santander(texto: str) -> bool:
    return "Banco Santander" in texto and "Fecha Comprobante Movimiento" in texto


def _fecha(valor: str) -> date:
    d, m, a = (int(x) for x in valor.split("/"))
    try:
        return date(2000 + a, m, d)
    except ValueError as exc:
        raise BancoInvalido(f"La fecha «{valor}» del resumen no es válida.") from exc


def _monto(valor: str) -> Decimal:
    signo = "-" if "-" in valor else ""
    return leer_saldo(signo + re.sub(r"[-$ ]", "", valor), "un importe del resumen")


def _renglon(partes: list[str], saldo: Decimal, numero: int) -> tuple[RenglonLeido, Decimal]:
    """El movimiento armado con sus renglones (el último trae el importe y el saldo)."""
    inicio, fin = _EMPIEZA.match(partes[0]), _TERMINA.match(" ".join(partes))
    assert inicio is not None and fin is not None
    dia = inicio.group(1)
    texto = " ".join(fin.group(1).split())[len(dia) :].strip()
    comprobante = ""
    if (m := _COMPROBANTE.match(texto)) is not None:
        comprobante, texto = m.group(1)[:LARGO_COMPROBANTE], m.group(2)
    monto, nuevo = abs(_monto(fin.group(2))), _monto(fin.group(3))
    if monto != 0 and saldo - monto == nuevo:
        importe = -monto
    elif monto != 0 and saldo + monto == nuevo:
        importe = monto
    else:
        raise BancoInvalido(
            f"Renglón {numero} del resumen ({dia} {texto[:40]}): el saldo no cierra "
            f"({formatear_pesos(saldo)} y {formatear_pesos(monto)} no dan "
            f"{formatear_pesos(nuevo)}). No se cargó nada."
        )
    return (
        RenglonLeido(_fecha(dia), texto[:LARGO_CONCEPTO], comprobante, importe, numero),
        nuevo,
    )


def leer_resumenes_santander(texto: str, *, numero_cuenta: str = "") -> list[Resumen]:
    """El resumen de cada cuenta con movimientos. Si el PDF trae la cuenta de la conciliación
    (`numero_cuenta`), solo esa. Error si algo no cierra."""
    desde, hasta = _DESDE.search(texto), _HASTA.search(texto)
    if desde is None or hasta is None:
        raise BancoInvalido("El resumen no se puede leer: falta el período.")
    periodo = _fecha(desde.group(1)), _fecha(hasta.group(1))
    resumenes: list[Resumen] = []
    actual: Resumen | None = None
    cuenta = ""
    saldo = Decimal("0")
    partes: list[str] = []
    for linea in texto.splitlines():
        if (m := _CUENTA.match(linea)) is not None:
            if actual is not None and actual.cuenta != m.group(1):
                raise BancoInvalido("El resumen no se puede leer: falta el saldo al cierre.")
            cuenta = m.group(1)
            continue
        if (m := _INICIAL.match(linea)) is not None:
            if not cuenta or actual is not None:
                raise BancoInvalido("El resumen no se puede leer: no se sabe de qué cuenta es.")
            saldo = _monto(m.group(1))
            actual = Resumen(cuenta, *periodo, saldo)
            continue
        if actual is None:
            continue
        if linea.strip().startswith("No ten"):
            actual = None
            continue
        if (m := _CIERRE.match(linea)) is not None:
            final = _monto(m.group(1))
            if partes or final != saldo:
                raise BancoInvalido(
                    f"El resumen de la cuenta {actual.cuenta} cierra con "
                    f"{formatear_pesos(final)} pero sus movimientos dan {formatear_pesos(saldo)}: "
                    "no se cargó nada."
                )
            actual.saldo_final = final
            resumenes.append(actual)
            actual = None
            continue
        if _DE_LA_HOJA.match(linea):
            continue
        if not partes and _EMPIEZA.match(linea) is None:
            raise BancoInvalido(
                f"El resumen no se puede leer después del renglón {len(actual.renglones)}: "
                "no se cargó nada."
            )
        partes.append(linea.strip())
        if _TERMINA.match(linea) is not None:
            renglon, saldo = _renglon(partes, saldo, len(actual.renglones) + 1)
            actual.renglones.append(renglon)
            partes = []
    if actual is not None:
        raise BancoInvalido("El resumen no se puede leer: falta el saldo al cierre.")
    if not resumenes:
        raise BancoInvalido("El resumen del Santander no trae movimientos.")
    nuestra = solo_digitos(numero_cuenta)
    de_la_cuenta = [r for r in resumenes if nuestra and nuestra in solo_digitos(r.cuenta)]
    return de_la_cuenta or resumenes
