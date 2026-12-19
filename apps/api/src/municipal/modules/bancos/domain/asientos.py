"""Asientos contables propuestos a partir del libro banco.

Cada movimiento del libro tiene su asiento. Las cuentas contables **no están en el código**: salen
de los vínculos que Contaduría carga en la configuración de Tesorería, con estas claves:

- ``banco:<id de la cuenta bancaria>``: la cuenta contable de esa cuenta bancaria.
- ``tipo:<tipo de movimiento>``: la contrapartida de ese tipo (por ejemplo, el débito del banco).
- ``retencion:<id del tipo de retención>``: a dónde van las retenciones practicadas al pagar.

Reglas:

- Ingreso: Debe la cuenta del banco, Haber la del tipo.
- Egreso: Debe la del tipo, Haber la del banco.
- Pago a proveedor: Debe la del tipo «pago» por el bruto, Haber el banco por el neto y cada
  retención por su importe.
- Recaudación por canal: Debe el banco por lo acreditado y la comisión del canal por lo que el
  banco descontó; Haber el canal por el **bruto** (nunca por el neto). Si el canal acredita el neto
  y falta el bruto de la liquidación, el asiento queda incompleto y lo dice.
- Acreditación de tarjetas con liquidaciones vinculadas: igual, pero el Haber va a la cuenta
  puente de cada clase (crédito o débito) por el bruto de sus liquidaciones (ver `tarjetas.py`).
- Comisión de recaudación (y su IVA): Debe la comisión del canal, Haber el banco.
- Transferencia entre cuentas del municipio: Debe el banco que recibe, Haber el que manda. El
  asiento sale una sola vez, del lado que manda.

Si falta un vínculo, la línea queda sin cuenta y dice cuál falta: el asiento no se inventa.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from municipal.modules.bancos.domain.reglas import SENTIDO, Sentido, Tipo

CERO = Decimal("0.00")

# Tipos con contrapartida propia, configurable. Las transferencias entre cuentas usan la cuenta
# contable del otro banco.
TIPOS_CON_CUENTA = (
    Tipo.TRANSFERENCIA_RECIBIDA,
    Tipo.DEPOSITO,
    Tipo.CREDITO_BANCARIO,
    Tipo.PAGO,
    Tipo.DEBITO_BANCARIO,
    Tipo.CHEQUE_ANTERIOR,
    Tipo.INGRESO_ANTERIOR,
    Tipo.EGRESO_ANTERIOR,
    Tipo.AJUSTE_INGRESO,
    Tipo.AJUSTE_EGRESO,
)


def clave_banco(id_cuenta: object) -> str:
    return f"banco:{id_cuenta}"


def clave_tipo(tipo: Tipo) -> str:
    return f"tipo:{tipo.value}"


def clave_retencion(id_tipo: object) -> str:
    return f"retencion:{id_tipo}"


def clave_canal(id_canal: object) -> str:
    """El recurso (o la cuenta) donde se imputa lo cobrado por ese canal."""
    return f"canal:{id_canal}"


def clave_comision(id_canal: object) -> str:
    """El gasto donde se imputan las comisiones (e IVA) que cobra ese canal."""
    return f"comision:{id_canal}"


@dataclass(frozen=True, slots=True)
class CuentaContable:
    codigo: str
    nombre: str
    id: str = ""  # ``cuenta:<uuid>`` o ``partida:<código>``: con esto pasa al libro diario


@dataclass(frozen=True, slots=True)
class Linea:
    clave: str
    que: str  # qué representa: «Banco San Juan n.º 123», «Débito del banco», «Retención IIBB»
    cuenta: CuentaContable | None
    debe: Decimal
    haber: Decimal


@dataclass(frozen=True, slots=True)
class Asiento:
    lineas: list[Linea] = field(default_factory=list)
    aviso: str = ""  # lo que falta además de las cuentas (por ejemplo, el bruto)

    @property
    def debe(self) -> Decimal:
        return sum((x.debe for x in self.lineas), CERO)

    @property
    def haber(self) -> Decimal:
        return sum((x.haber for x in self.lineas), CERO)

    @property
    def balanceado(self) -> bool:
        return self.debe == self.haber and self.debe > CERO

    @property
    def faltan(self) -> list[str]:
        return [x.que for x in self.lineas if x.cuenta is None]

    @property
    def completo(self) -> bool:
        return self.balanceado and not self.faltan and not self.aviso


@dataclass(frozen=True, slots=True)
class Retencion:
    id_tipo: object
    nombre: str
    importe: Decimal


def _linea(
    vinculos: dict[str, CuentaContable], clave: str, que: str, debe: Decimal, haber: Decimal
) -> Linea:
    return Linea(clave=clave, que=que, cuenta=vinculos.get(clave), debe=debe, haber=haber)


def asiento_movimiento(
    vinculos: dict[str, CuentaContable],
    *,
    tipo: Tipo,
    importe: Decimal,
    banco: tuple[object, str],
    etiqueta_tipo: str,
    otro_banco: tuple[object, str] | None = None,
    bruto: Decimal | None = None,
    retenciones: list[Retencion] | None = None,
) -> Asiento | None:
    """El asiento de un movimiento del libro, o None si sale del otro lado (transferencia).

    ``banco`` y ``otro_banco`` son (id, nombre) de la cuenta bancaria. ``bruto`` y
    ``retenciones`` solo para los pagos: ``importe`` es el neto que salió del banco.
    """
    id_banco, nombre_banco = banco
    b = clave_banco(id_banco)
    if tipo == Tipo.TRANSFERENCIA_ENTRADA:
        return None
    if tipo == Tipo.TRANSFERENCIA_SALIDA:
        if otro_banco is None:
            return None
        id_otro, nombre_otro = otro_banco
        return Asiento(
            [
                _linea(vinculos, clave_banco(id_otro), nombre_otro, importe, CERO),
                _linea(vinculos, b, nombre_banco, CERO, importe),
            ]
        )
    t = clave_tipo(tipo)
    if tipo == Tipo.PAGO and bruto is not None:
        lineas = [_linea(vinculos, t, etiqueta_tipo, bruto, CERO)]
        lineas.append(_linea(vinculos, b, nombre_banco, CERO, importe))
        for r in retenciones or []:
            if r.importe > CERO:
                lineas.append(
                    _linea(
                        vinculos,
                        clave_retencion(r.id_tipo),
                        f"Retención {r.nombre}",
                        CERO,
                        r.importe,
                    )
                )
        return Asiento(lineas)
    if SENTIDO[tipo] == Sentido.INGRESO:
        return Asiento(
            [
                _linea(vinculos, b, nombre_banco, importe, CERO),
                _linea(vinculos, t, etiqueta_tipo, CERO, importe),
            ]
        )
    return Asiento(
        [
            _linea(vinculos, t, etiqueta_tipo, importe, CERO),
            _linea(vinculos, b, nombre_banco, CERO, importe),
        ]
    )


def asiento_recaudacion(
    vinculos: dict[str, CuentaContable],
    *,
    tipo: Tipo,
    importe: Decimal,
    banco: tuple[object, str],
    canal: tuple[object, str] | None,
    bruto: Decimal | None,
    acredita_neto: bool,
    puentes: list[tuple[str, str, Decimal]] | None = None,
    aviso_puentes: str = "",
) -> Asiento:
    """Asiento de una recaudación o de una comisión de un canal. ``importe``: lo que movió el
    banco. ``canal``: (id, nombre), o None si el movimiento quedó sin canal.

    ``puentes``: si la acreditación tiene liquidaciones de tarjeta vinculadas, (clave, nombre,
    bruto) de cada cuenta puente: el Haber va a esas cuentas en vez de al canal, y el bruto es su
    suma (ver `tarjetas.py`). ``aviso_puentes``: si el neto de esas liquidaciones no cierra."""
    id_banco, nombre_banco = banco
    b = clave_banco(id_banco)
    if canal is None:
        return Asiento(
            [_linea(vinculos, b, nombre_banco, importe, CERO)]
            if tipo == Tipo.RECAUDACION
            else [_linea(vinculos, b, nombre_banco, CERO, importe)],
            aviso="El movimiento no tiene canal de recaudación.",
        )
    id_canal, nombre_canal = canal
    if tipo == Tipo.COMISION_RECAUDACION:
        return Asiento(
            [
                _linea(
                    vinculos, clave_comision(id_canal), f"Comisión {nombre_canal}", importe, CERO
                ),
                _linea(vinculos, b, nombre_banco, CERO, importe),
            ]
        )
    if puentes:
        total = sum((x[2] for x in puentes), CERO)
    else:
        total = bruto if bruto is not None else importe
    lineas = [_linea(vinculos, b, nombre_banco, importe, CERO)]
    if total > importe:
        lineas.append(
            _linea(
                vinculos,
                clave_comision(id_canal),
                f"Comisión {nombre_canal}",
                total - importe,
                CERO,
            )
        )
    if puentes:
        lineas.extend(_linea(vinculos, clave, que, CERO, imp) for clave, que, imp in puentes)
        return Asiento(lineas, aviso=aviso_puentes)
    lineas.append(
        _linea(vinculos, clave_canal(id_canal), f"Recaudación {nombre_canal}", CERO, total)
    )
    aviso = ""
    if acredita_neto and bruto is None:
        aviso = (
            f"Falta el bruto de la liquidación de {nombre_canal}: el banco acreditó el neto y "
            "el asiento va por el bruto."
        )
    return Asiento(lineas, aviso=aviso)
