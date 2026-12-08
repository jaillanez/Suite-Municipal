"""Cálculo de una retención según la regla de su versión (concepto × condición del proveedor).

Sale de la estructura de la RG 830 de ARCA (Ganancias), Anexo VIII: cada **concepto** (con su
código de régimen, por ejemplo 78 «enajenación de bienes muebles») tiene una alícuota distinta
para inscriptos y no inscriptos, un **monto no sujeto** mensual, en algunos casos una **escala**
(un importe fijo más un porcentaje sobre el excedente de cada tramo) y un **importe mínimo de
retención** (si la retención calculada no lo alcanza, no se retiene). El mismo esquema sirve para
Ingresos Brutos (alícuota según la condición del proveedor: local, Convenio Multilateral, no
inscripto…). Los valores no vienen en el código: los carga Tesorería en cada versión.

Pasos del cálculo de un pago, con lo pagado antes en el mes al mismo proveedor por el mismo
concepto (en la misma base: total, sin IVA o solo el IVA):

1. sujeto = acumulado del mes con este pago − monto no sujeto (nunca menos de cero);
2. impuesto del mes = sujeto × alícuota, o la escala aplicada al sujeto;
3. retención = impuesto del mes − lo ya retenido en el mes por esta retención y concepto;
4. si el proveedor tiene un certificado de exclusión vigente, se descuenta su porcentaje;
5. si hay tope, no supera el tope por pago;
6. si no llega al importe mínimo de retención, es cero;
7. nunca menos de cero ni más que la base del pago.

Algunas normas no acumulan el mes: Ingresos Brutos de San Juan (Res. 1460-DGR-2002) retiene sobre
cada pago, y solo si el pago llega a una **base mínima por pago**. Para esas, la regla dice «no
acumula»: el sujeto es la base de este pago (menos el no sujeto, si hubiera) y no se descuenta lo
retenido antes. Otras (SUSS, investigación y seguridad) retienen solo si lo pagado en el mes supera
un **umbral mensual**; superado, se retiene sobre todo el pago.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from municipal.modules.tesoreria.domain.reglas import (
    BaseCalculo,
    TesoreriaInvalida,
    _decimal,
    leer_alicuota,
    leer_monto,
)
from municipal.shared.domain.dinero import formatear_pesos, importe

_CIEN = Decimal("100")
_CERO = Decimal("0.00")
MAXIMO_TRAMOS = 30
LARGO_CODIGO = 20
LARGO_NOMBRE_ITEM = 160


class Modo(StrEnum):
    ALICUOTA = "alicuota"  # un porcentaje sobre el sujeto
    ESCALA = "escala"  # tramos: fijo + porcentaje sobre el excedente
    NO_RETIENE = "no_retiene"  # por ejemplo, exentos o monotributistas, si la norma lo dice


ETIQUETA_MODO: dict[Modo, str] = {
    Modo.ALICUOTA: "Alícuota",
    Modo.ESCALA: "Escala por tramos",
    Modo.NO_RETIENE: "No se retiene",
}


def leer_modo(valor: str | None) -> Modo:
    try:
        return Modo((valor or "").strip())
    except ValueError as exc:
        raise TesoreriaInvalida(
            "Elegí cómo se calcula: alícuota, escala por tramos o no se retiene."
        ) from exc


def _porcentaje_texto(valor: Decimal) -> str:
    texto = f"{valor.normalize():f}".replace(".", ",")
    return f"{texto} %"


@dataclass(frozen=True, slots=True)
class Tramo:
    """Desde un monto (incluido) hasta otro (excluido), o sin fin."""

    desde: Decimal
    hasta: Decimal | None
    fijo: Decimal
    porcentaje: Decimal


def leer_porcentaje(valor: str | Decimal | int, que: str) -> Decimal:
    """Porcentaje de 0 a 100 con hasta 4 decimales (tramos de la escala y exclusiones)."""
    if isinstance(valor, str) and not valor.strip():
        raise TesoreriaInvalida(f"Escribí {que}.")
    numero = _decimal(valor, que)
    if numero != numero.quantize(Decimal("0.0001")) or not 0 <= numero <= _CIEN:
        raise TesoreriaInvalida(f"{que.capitalize()} va de 0 a 100, con hasta 4 decimales.")
    return numero.quantize(Decimal("0.0001"))


def validar_tramos(tramos: list[Tramo]) -> list[Tramo]:
    """Empiezan en 0, siguen sin huecos (cada uno arranca donde termina el anterior) y el último
    no tiene fin."""
    if not tramos:
        raise TesoreriaInvalida("La escala necesita al menos un tramo.")
    if len(tramos) > MAXIMO_TRAMOS:
        raise TesoreriaInvalida(f"La escala no puede tener más de {MAXIMO_TRAMOS} tramos.")
    ordenados = sorted(tramos, key=lambda t: t.desde)
    if ordenados[0].desde != 0:
        raise TesoreriaInvalida("El primer tramo de la escala empieza en $ 0.")
    for n, t in enumerate(ordenados):
        ultimo = n == len(ordenados) - 1
        if ultimo and t.hasta is not None:
            raise TesoreriaInvalida(
                "El último tramo de la escala no lleva «hasta» (sigue sin fin)."
            )
        if not ultimo:
            siguiente = ordenados[n + 1]
            if t.hasta is None or t.hasta <= t.desde:
                raise TesoreriaInvalida(
                    f"El tramo que empieza en {formatear_pesos(t.desde)} necesita un «hasta» mayor."
                )
            if t.hasta != siguiente.desde:
                raise TesoreriaInvalida(
                    f"Los tramos van seguidos: después de {formatear_pesos(t.hasta)} el siguiente "
                    f"tiene que empezar en {formatear_pesos(t.hasta)}."
                )
    return ordenados


def impuesto_por_escala(tramos: list[Tramo], monto: Decimal) -> Decimal:
    """El importe fijo del tramo más su porcentaje sobre lo que excede el inicio del tramo."""
    if monto <= 0:
        return _CERO
    for t in sorted(tramos, key=lambda x: x.desde, reverse=True):
        if monto >= t.desde:
            return t.fijo + (monto - t.desde) * t.porcentaje / _CIEN
    return _CERO


@dataclass(frozen=True, slots=True)
class Regla:
    """Cómo se calcula una retención para un concepto y una condición del proveedor."""

    modo: Modo
    base: BaseCalculo
    alicuota: Decimal | None = None
    tramos: list[Tramo] = field(default_factory=list)
    minimo_no_sujeto: Decimal = _CERO  # mensual
    minimo_retencion: Decimal = _CERO  # si la retención no lo alcanza, no se retiene
    tope: Decimal | None = None  # retención máxima por pago
    acumula: bool = True  # False: se calcula pago por pago
    base_minima: Decimal = _CERO  # por pago: si la base no la alcanza, no se retiene
    umbral_mensual: Decimal = _CERO  # si lo pagado en el mes no lo supera, no se retiene


def armar_regla(
    *,
    modo: str,
    base: BaseCalculo,
    alicuota: str | None,
    tramos: list[tuple[str, str | None, str, str]],
    minimo_no_sujeto: str,
    minimo_retencion: str,
    tope: str | None,
    acumula: bool = True,
    base_minima: str | None = None,
    umbral_mensual: str | None = None,
) -> Regla:
    """Valida lo que carga Tesorería. Los tramos llegan como (desde, hasta, fijo, porcentaje)."""
    m = leer_modo(modo)
    if m == Modo.NO_RETIENE:
        return Regla(modo=m, base=base)
    regla_alicuota: Decimal | None = None
    regla_tramos: list[Tramo] = []
    if m == Modo.ALICUOTA:
        regla_alicuota = leer_alicuota(alicuota or "")
    else:
        regla_tramos = validar_tramos(
            [
                Tramo(
                    desde=leer_monto(d or "0", "el «desde» del tramo"),
                    hasta=leer_monto(h, "el «hasta» del tramo") if h and h.strip() else None,
                    fijo=leer_monto(f or "0", "el importe fijo del tramo"),
                    porcentaje=leer_porcentaje(p, "el porcentaje del tramo"),
                )
                for d, h, f, p in tramos
            ]
        )
    return Regla(
        modo=m,
        base=base,
        alicuota=regla_alicuota,
        tramos=regla_tramos,
        minimo_no_sujeto=leer_monto(minimo_no_sujeto or "0", "el monto no sujeto"),
        minimo_retencion=leer_monto(minimo_retencion or "0", "el importe mínimo de retención"),
        tope=leer_monto(tope, "el tope", cero=False) if tope and tope.strip() else None,
        acumula=acumula,
        base_minima=leer_monto(base_minima or "0", "la base mínima por pago"),
        umbral_mensual=leer_monto(umbral_mensual or "0", "el umbral mensual"),
    )


@dataclass(frozen=True, slots=True)
class Resultado:
    base: Decimal  # de este pago
    acumulado_previo: Decimal  # mismo proveedor, retención y concepto, en el mes
    retenido_previo: Decimal
    sujeto: Decimal  # acumulado con este pago − monto no sujeto
    impuesto_mes: Decimal
    exclusion: Decimal  # porcentaje
    importe: Decimal
    detalle: str  # la cuenta, en palabras, para el pago y el certificado


def calcular(
    regla: Regla,
    *,
    base: Decimal,
    acumulado_previo: Decimal,
    retenido_previo: Decimal,
    exclusion: Decimal = Decimal("0"),
) -> Resultado:
    pasos: list[str] = []
    if regla.modo == Modo.NO_RETIENE:
        return Resultado(
            base,
            acumulado_previo,
            retenido_previo,
            _CERO,
            _CERO,
            exclusion,
            _CERO,
            "No se retiene para este concepto y condición.",
        )
    acumulado = acumulado_previo + base
    if regla.base_minima and base < regla.base_minima:
        return _sin_retencion(
            base,
            acumulado_previo,
            retenido_previo,
            exclusion,
            f"El pago de {formatear_pesos(base)} no llega a la base mínima de "
            f"{formatear_pesos(regla.base_minima)}: no se retiene.",
        )
    if regla.umbral_mensual and acumulado <= regla.umbral_mensual:
        return _sin_retencion(
            base,
            acumulado_previo,
            retenido_previo,
            exclusion,
            f"Lo pagado en el mes ({formatear_pesos(acumulado)}) no supera el umbral de "
            f"{formatear_pesos(regla.umbral_mensual)}: no se retiene.",
        )
    if not regla.acumula:
        acumulado = base
        retenido_previo_usado = _CERO
    else:
        retenido_previo_usado = retenido_previo
    sujeto = max(_CERO, acumulado - regla.minimo_no_sujeto)
    pasos.append(
        ("Acumulado del mes " if regla.acumula else "Base del pago ")
        + formatear_pesos(acumulado)
        + (
            f" − no sujeto {formatear_pesos(regla.minimo_no_sujeto)} = {formatear_pesos(sujeto)}"
            if regla.minimo_no_sujeto
            else ""
        )
    )
    if regla.modo == Modo.ALICUOTA:
        assert regla.alicuota is not None
        impuesto_mes = sujeto * regla.alicuota / _CIEN
        pasos.append(
            f"× {_porcentaje_texto(regla.alicuota)} = {formatear_pesos(_redondear(impuesto_mes))}"
        )
    else:
        impuesto_mes = impuesto_por_escala(regla.tramos, sujeto)
        pasos.append(f"según la escala = {formatear_pesos(_redondear(impuesto_mes))}")
    monto = _redondear(impuesto_mes) - retenido_previo_usado
    if retenido_previo_usado:
        pasos.append(f"− ya retenido en el mes {formatear_pesos(retenido_previo_usado)}")
    if exclusion > 0 and monto > 0:
        monto = _redondear(monto * (_CIEN - exclusion) / _CIEN)
        pasos.append(f"con certificado de exclusión del {_porcentaje_texto(exclusion)}")
    if regla.tope is not None and monto > regla.tope:
        monto = regla.tope
        pasos.append(f"tope por pago {formatear_pesos(regla.tope)}")
    if 0 < monto < regla.minimo_retencion:
        pasos.append(
            f"no llega al mínimo de retención de {formatear_pesos(regla.minimo_retencion)}: "
            "no se retiene"
        )
        monto = _CERO
    monto = max(_CERO, min(monto, base))
    pasos.append(f"retención {formatear_pesos(monto)}")
    return Resultado(
        base,
        acumulado_previo,
        retenido_previo,
        importe(sujeto),
        _redondear(impuesto_mes),
        exclusion,
        importe(monto),
        "; ".join(pasos) + ".",
    )


def _sin_retencion(
    base: Decimal,
    acumulado_previo: Decimal,
    retenido_previo: Decimal,
    exclusion: Decimal,
    detalle: str,
) -> Resultado:
    return Resultado(
        base, acumulado_previo, retenido_previo, _CERO, _CERO, exclusion, _CERO, detalle
    )


def _redondear(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validar_codigo(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > LARGO_CODIGO:
        raise TesoreriaInvalida(f"El código no puede superar {LARGO_CODIGO} caracteres.")
    return limpio


def validar_nombre_item(valor: str | None, que: str) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < 2:
        raise TesoreriaInvalida(f"Escribí {que}.")
    if len(limpio) > LARGO_NOMBRE_ITEM:
        raise TesoreriaInvalida(
            f"{que.capitalize()} no puede superar {LARGO_NOMBRE_ITEM} caracteres."
        )
    return limpio


def validar_numero_certificado(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if not limpio:
        raise TesoreriaInvalida("Escribí el número del certificado.")
    if len(limpio) > 60:
        raise TesoreriaInvalida("El número del certificado no puede superar 60 caracteres.")
    return limpio
