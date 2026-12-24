"""Informes en Excel que exporta el sistema actual de Rentas: padrón de inmuebles, cuenta corriente
de un inmueble y planes de pago.

Se reconocen por los títulos de las columnas, no por el nombre del archivo. En los de cuenta
corriente y de planes, algunos títulos quedan una columna antes que sus datos. Lo que no se entiende
no se completa: el renglón queda afuera y se informa cuántos fueron.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from municipal.modules.rentas.domain.catalogo import RentasInvalida

Filas = Sequence[Sequence[str]]
_FECHA = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_NOMENCLATURA = re.compile(r"^(?:\d{12}|\d{15})$")
_PERIODO = re.compile(r"^(\d{4})(\d{2})$")
_DOCUMENTO = re.compile(r"^\d{7,11}$")
_ORIGEN_EXCEL = date(1899, 12, 30)
_SERIE_MINIMA, _SERIE_MAXIMA = 36526, 73050  # del 01/01/2000 al 31/12/2099


class TipoInforme(StrEnum):
    PADRON = "padron"
    CUENTA = "cuenta"
    PLANES = "planes"


TITULOS = {
    TipoInforme.PADRON: ("nomenclatura", "nombre_razon_social", "calle", "nro", "barrio"),
    TipoInforme.CUENTA: ("año cuota", "importe", "fecha vto", "fecha pago", "plan pago"),
    TipoInforme.PLANES: ("nomenclatura", "titular", "nº plan pago", "cuotas", "dni"),
}


@dataclass(frozen=True, slots=True)
class Inmueble:
    nomenclatura: str
    titular: str
    domicilio: str
    barrio: str = ""
    parcela: str = ""  # «EDIFICADO», como viene
    alta: date | None = None
    baja: date | None = None


@dataclass(frozen=True, slots=True)
class Cuota:
    anio: int
    cuota: int
    importe: Decimal
    bonificacion: Decimal
    vence_el: date | None
    pagada_el: date | None
    plan: str  # el plan en que se incluyó; vacío si no


@dataclass(frozen=True, slots=True)
class Plan:
    numero: int
    nomenclatura: str
    titular: str
    domicilio: str
    emitido_el: date | None
    cuotas: int
    impagas: int
    suscriptor: str
    documento: str  # vacío si no es un DNI o CUIT (el sistema actual pone «1»)
    telefono: str
    correo: str


@dataclass(slots=True)
class Informe:
    tipo: TipoInforme
    fecha: date | None  # la que trae el archivo; la cuenta corriente no trae ninguna
    detalle: str
    inmuebles: list[Inmueble] = field(default_factory=list)
    cuotas: list[Cuota] = field(default_factory=list)
    planes: list[Plan] = field(default_factory=list)
    sin_leer: int = 0

    @property
    def cantidad(self) -> int:
        por_tipo: dict[TipoInforme, Sequence[object]] = {
            TipoInforme.PADRON: self.inmuebles,
            TipoInforme.CUENTA: self.cuotas,
            TipoInforme.PLANES: self.planes,
        }
        return len(por_tipo[self.tipo])


def leer_informe(filas: Filas) -> Informe:
    for n, fila in enumerate(filas):
        titulos = [_texto(c).lower() for c in fila]
        for tipo, necesarios in TITULOS.items():
            if set(necesarios) <= set(titulos):
                lector = {
                    TipoInforme.PADRON: _padron,
                    TipoInforme.CUENTA: _cuenta,
                    TipoInforme.PLANES: _planes,
                }[tipo]
                informe = lector(filas[:n], titulos, filas[n + 1 :])
                if not informe.cantidad:
                    raise RentasInvalida("El informe no tiene ningún renglón para cargar.")
                return informe
    raise RentasInvalida(
        "No es un informe conocido. Se pueden subir el padrón de contribuyentes, la vista completa "
        "de la cuenta corriente y el estado de planes de pago, como los exporta el sistema actual."
    )


def _texto(valor: str) -> str:
    return " ".join(valor.split())


def _celda(fila: Sequence[str], i: int) -> str:
    return _texto(fila[i]) if 0 <= i < len(fila) else ""


def _dato(valor: str) -> str:
    """El sistema actual completa con «0» lo que no tiene."""
    return "" if valor in ("0", "0.0") else valor


def _numero(valor: str) -> Decimal:
    try:
        n = Decimal(valor)
    except InvalidOperation as exc:
        raise ValueError("no es un número") from exc
    if not n.is_finite() or n < 0:
        raise ValueError("no es un número")
    return n


def _entero(valor: str) -> int:
    n = _numero(valor)
    if n != n.to_integral_value():
        raise ValueError("no es un número entero")
    return int(n)


def _fecha(valor: str) -> date | None:
    """«d/m/aaaa» o el número de serie de Excel. None si no hay; ValueError si no se entiende."""
    if not _dato(valor):
        return None
    if m := _FECHA.match(valor):
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return _ORIGEN_EXCEL + timedelta(days=int(_numero(valor)))


def _nomenclatura(valor: str) -> str:
    if not _NOMENCLATURA.match(valor):
        raise ValueError("no es una nomenclatura")
    return valor


def _fecha_del_informe(encabezado: Filas) -> date | None:
    for fila in encabezado:
        for celda in fila:
            try:
                serie = _numero(_texto(celda))
            except ValueError:
                continue
            if _SERIE_MINIMA <= serie <= _SERIE_MAXIMA:
                return _ORIGEN_EXCEL + timedelta(days=int(serie))
    return None


def _renglon_con(encabezado: Filas, comienzo: str) -> str:
    for fila in encabezado:
        for celda in fila:
            if _texto(celda).lower().startswith(comienzo):
                return _texto(celda)
    return ""


def _al_lado(encabezado: Filas, etiqueta: str) -> str:
    """El primer dato a la derecha de una etiqueta («Nombre:»)."""
    for fila in encabezado:
        celdas = [_texto(c) for c in fila]
        for i, celda in enumerate(celdas):
            if celda.lower().rstrip(": ") == etiqueta:
                return next((c for c in celdas[i + 1 :] if c), "")
    return ""


def _leer_renglones[T](
    filas: Filas, leer: Callable[[Sequence[str]], T], clave: Callable[[T], object]
) -> tuple[list[T], int]:
    """Los renglones con algo en la primera columna. Los que no se entienden o repiten la clave
    quedan afuera, contados."""
    salida: dict[object, T] = {}
    afuera = 0
    for fila in filas:
        if not _celda(fila, 0):
            continue
        try:
            x = leer(fila)
        except ValueError, OverflowError:
            afuera += 1
            continue
        if clave(x) in salida:
            afuera += 1
        else:
            salida[clave(x)] = x
    return list(salida.values()), afuera


def _padron(encabezado: Filas, titulos: list[str], filas: Filas) -> Informe:
    def leer(fila: Sequence[str]) -> Inmueble:
        def v(titulo: str) -> str:
            return _celda(fila, titulos.index(titulo)) if titulo in titulos else ""

        partes = [
            f"{etiqueta} {v(titulo)}"
            for titulo, etiqueta in (
                ("piso", "piso"),
                ("dpto", "dpto."),
                ("mblk", "monoblock"),
                ("mzna", "mza."),
                ("casa", "casa"),
                ("lote", "lote"),
            )
            if v(titulo)
        ]
        return Inmueble(
            nomenclatura=_nomenclatura(v("nomenclatura")),
            titular=v("nombre_razon_social"),
            domicilio=", ".join([_texto(f"{v('calle')} {v('nro')} {v('orien')}"), *partes]),
            barrio=v("barrio"),
            parcela=v("tipo parcela"),
            alta=_fecha(v("fechaalta")),
            baja=_fecha(v("fechabaja")),
        )

    inmuebles, afuera = _leer_renglones(filas, leer, lambda x: x.nomenclatura)
    return Informe(
        TipoInforme.PADRON,
        _fecha_del_informe(encabezado),
        _renglon_con(encabezado, "barrio:"),
        inmuebles=inmuebles,
        sin_leer=afuera,
    )


def _cuenta(encabezado: Filas, titulos: list[str], filas: Filas) -> Informe:
    try:
        nomenclatura = _nomenclatura(_al_lado(encabezado, "nomenclatura"))
    except ValueError as exc:
        raise RentasInvalida("El informe no dice la nomenclatura de la cuenta.") from exc
    vto = titulos.index("fecha vto")
    primera = next((f for f in filas if _PERIODO.match(_celda(f, 0))), [])
    corrido = 0 if _FECHA.match(_celda(primera, vto)) else 1

    def leer(fila: Sequence[str]) -> Cuota:
        def v(titulo: str) -> str:
            return _celda(fila, titulos.index(titulo) + corrido)

        periodo = _PERIODO.match(_celda(fila, 0))
        if periodo is None:
            raise ValueError("no es un período")
        return Cuota(
            anio=int(periodo.group(1)),
            cuota=int(periodo.group(2)),
            importe=_numero(_celda(fila, titulos.index("importe"))),
            bonificacion=_numero(_celda(fila, vto + corrido - 1) or "0"),
            vence_el=_fecha(v("fecha vto")),
            pagada_el=_fecha(v("fecha pago")),
            plan=_dato(v("plan pago")),
        )

    cuotas, afuera = _leer_renglones(filas, leer, lambda x: (x.anio, x.cuota))
    return Informe(
        TipoInforme.CUENTA,
        _fecha_del_informe(encabezado),
        f"Nomenclatura {nomenclatura}",
        inmuebles=[
            Inmueble(
                nomenclatura, _al_lado(encabezado, "nombre"), _al_lado(encabezado, "domicilio")
            )
        ],
        cuotas=cuotas,
        sin_leer=afuera,
    )


def _planes(encabezado: Filas, titulos: list[str], filas: Filas) -> Informe:
    def leer(fila: Sequence[str]) -> Plan:
        def v(titulo: str, corrido: int = 0) -> str:
            return _celda(fila, titulos.index(titulo) + corrido) if titulo in titulos else ""

        documento = re.sub(r"[\s.\-]", "", v("dni"))
        cuotas, impagas = _entero(v("cuotas")), _entero(v("cuotas", 1))
        if impagas > cuotas:
            raise ValueError("más cuotas impagas que cuotas")
        return Plan(
            numero=_entero(v("nº plan pago")),
            nomenclatura=_nomenclatura(v("nomenclatura")),
            titular=v("titular"),
            domicilio=v("domicilio"),
            emitido_el=_fecha(v("fecha emision")),
            cuotas=cuotas,
            impagas=impagas,
            suscriptor=v("dni", -1),
            documento=documento if _DOCUMENTO.match(documento) else "",
            telefono=v("telefono"),
            correo=v("mail"),
        )

    planes, afuera = _leer_renglones(filas, leer, lambda x: x.numero)
    return Informe(
        TipoInforme.PLANES,
        _fecha_del_informe(encabezado),
        _renglon_con(encabezado, "planes de pagos emitidos"),
        planes=planes,
        sin_leer=afuera,
    )
