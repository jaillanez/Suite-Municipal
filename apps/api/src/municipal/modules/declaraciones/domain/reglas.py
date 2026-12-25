"""Declaración jurada anual de categorización de los comercios (OTA 2027, art. 19 b.2 a b.5).

Qué se declara, qué papeles lleva y cómo pasa de un estado a otro. No importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from municipal.modules.habilitaciones.domain.reglas import solo_digitos
from municipal.modules.rentas.domain.calculo import (
    ETIQUETA_REGIMEN,
    Regimen,
    Tarifa,
    categoria_general,
)
from municipal.modules.rentas.domain.registro import cuit_valido
from municipal.shared.domain.dinero import IMPORTE_MAXIMO, formatear_pesos, importe


class DeclaracionInvalida(ValueError):
    """Un dato o un paso que no corresponde. El mensaje es para la persona."""


class Estado(StrEnum):
    BORRADOR = "BORRADOR"  # todavía no la presentó: la oficina no la ve
    PRESENTADA = "PRESENTADA"
    OBSERVADA = "OBSERVADA"  # el comercio tiene que corregir algo
    ACEPTADA = "ACEPTADA"
    RECHAZADA = "RECHAZADA"
    REEMPLAZADA = "REEMPLAZADA"  # el comercio presentó una rectificativa


ETIQUETA_ESTADO: dict[Estado, str] = {
    Estado.BORRADOR: "Sin presentar",
    Estado.PRESENTADA: "Presentada",
    Estado.OBSERVADA: "Para corregir",
    Estado.ACEPTADA: "Aceptada",
    Estado.RECHAZADA: "Rechazada",
    Estado.REEMPLAZADA: "Reemplazada",
}
CORRIGE_EL_COMERCIO = frozenset({Estado.BORRADOR, Estado.OBSERVADA})
SE_RECTIFICA = frozenset({Estado.PRESENTADA, Estado.ACEPTADA})

_PASOS: dict[Estado, frozenset[Estado]] = {
    Estado.BORRADOR: frozenset({Estado.PRESENTADA}),
    Estado.PRESENTADA: frozenset(
        {Estado.OBSERVADA, Estado.ACEPTADA, Estado.RECHAZADA, Estado.REEMPLAZADA}
    ),
    Estado.OBSERVADA: frozenset({Estado.PRESENTADA, Estado.RECHAZADA, Estado.REEMPLAZADA}),
    # La oficina puede volver a abrir lo que resolvió, con motivo.
    Estado.ACEPTADA: frozenset({Estado.PRESENTADA, Estado.REEMPLAZADA}),
    Estado.RECHAZADA: frozenset({Estado.PRESENTADA, Estado.REEMPLAZADA}),
    Estado.REEMPLAZADA: frozenset(),
}


def exigir_paso(desde: Estado, hacia: Estado) -> None:
    if hacia not in _PASOS[desde]:
        raise DeclaracionInvalida(
            f"Una declaración «{ETIQUETA_ESTADO[desde].lower()}» no puede pasar a "
            f"«{ETIQUETA_ESTADO[hacia].lower()}»."
        )


class Papel(StrEnum):
    CONSTANCIA = "constancia"
    FIRMADA = "firmada"
    IVA = "iva"
    PODER = "poder"
    OTRO = "otro"


ETIQUETA_PAPEL: dict[Papel, str] = {
    Papel.CONSTANCIA: "Constancia de inscripción en ARCA",
    Papel.FIRMADA: "Declaración jurada firmada",
    Papel.IVA: "Declaración jurada de IVA de diciembre",
    Papel.PODER: "Poder o acta que acredita al firmante",
    Papel.OTRO: "Otro papel",
}


def papeles_que_faltan(cargados: set[str], *, iva_obligatoria: bool, caracter: str) -> list[Papel]:
    """La constancia y la firma las exige la ordenanza (b.2 y b.3)."""
    pedidos = [Papel.CONSTANCIA, Papel.FIRMADA]
    if iva_obligatoria:
        pedidos.append(Papel.IVA)
    if caracter == Caracter.APODERADO:
        pedidos.append(Papel.PODER)
    return [p for p in pedidos if p.value not in cargados]


class Caracter(StrEnum):
    TITULAR = "titular"
    REPRESENTANTE = "representante"
    APODERADO = "apoderado"


ETIQUETA_CARACTER: dict[Caracter, str] = {
    Caracter.TITULAR: "Titular",
    Caracter.REPRESENTANTE: "Representante legal",
    Caracter.APODERADO: "Apoderado",
}


class Situacion(StrEnum):
    DICIEMBRE = "diciembre"
    ESTACIONAL = "estacional"  # promedio de ventas del ejercicio anterior (b.2)
    PRIMER_MES = "primer_mes"  # solo combustibles que recién abren (art. 21 f)


# El monotributista paga según su categoría de ARCA: no presenta esta declaración.
ACTIVIDADES: dict[Regimen, str] = {
    r: ("Régimen General" if r is Regimen.GENERAL else e)
    for r, e in ETIQUETA_REGIMEN.items()
    if r is not Regimen.MONOTRIBUTO
}


@dataclass(frozen=True, slots=True)
class Datos:
    cuit: str
    nombre: str  # persona o razón social, como figura en ARCA
    comercio: str
    domicilio: str
    numero_comercio: str
    actividad: str
    situacion: str
    importe: Decimal | None  # en combustibles lo calcula el sistema: ventas menos compras
    ventas: Decimal | None
    compras: Decimal | None
    alumnos: int | None
    aclaracion: str
    firmante: str
    dni: str
    caracter: str
    correo: str
    telefono: str


def _texto(valor: str, maximo: int, que: str, *, obligatorio: bool = True) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) > maximo:
        raise DeclaracionInvalida(f"{que}: hasta {maximo} letras.")
    if obligatorio and len(limpio) < 2:
        raise DeclaracionInvalida(f"Falta completar: {que.lower()}.")
    return limpio


def _importe(valor: Decimal | None, que: str) -> Decimal:
    if valor is None:
        raise DeclaracionInvalida(f"Falta completar: {que}.")
    if not valor.is_finite() or not 0 <= valor <= IMPORTE_MAXIMO:
        raise DeclaracionInvalida("El importe no es válido.")
    return importe(valor)


class Parte(StrEnum):
    """Los pasos en que el comercio carga los datos: cada uno se guarda por separado."""

    COMERCIO = "comercio"
    DECLARADO = "declarado"
    FIRMANTE = "firmante"


CAMPOS: dict[Parte, tuple[str, ...]] = {
    Parte.COMERCIO: ("cuit", "nombre", "comercio", "numero_comercio", "domicilio"),
    Parte.DECLARADO: (
        "actividad",
        "situacion",
        "importe",
        "ventas",
        "compras",
        "alumnos",
        "aclaracion",
    ),
    Parte.FIRMANTE: ("firmante", "dni", "caracter", "correo", "telefono"),
}
SIN_DATOS = Datos(
    cuit="",
    nombre="",
    comercio="",
    domicilio="",
    numero_comercio="",
    actividad="",
    situacion="",
    importe=None,
    ventas=None,
    compras=None,
    alumnos=None,
    aclaracion="",
    firmante="",
    dni="",
    caracter="",
    correo="",
    telefono="",
)


def _validar_comercio(d: Datos) -> Datos:
    cuit = solo_digitos(d.cuit)
    if len(cuit) != 11 or not cuit_valido(cuit):
        raise DeclaracionInvalida("El CUIT no es válido: revisá los 11 números.")
    return replace(
        d,
        cuit=cuit,
        nombre=_texto(d.nombre, 200, "Nombre o razón social"),
        comercio=_texto(d.comercio, 200, "Nombre del comercio"),
        domicilio=_texto(d.domicilio, 300, "Domicilio del local"),
        numero_comercio=_texto(d.numero_comercio, 20, "Número de comercio", obligatorio=False),
    )


def _validar_declarado(d: Datos) -> Datos:
    if d.actividad not in {a.value for a in ACTIVIDADES}:
        raise DeclaracionInvalida("Elegí la actividad.")
    if d.situacion not in {s.value for s in Situacion}:
        raise DeclaracionInvalida("Elegí qué período declarás.")
    combustibles = d.actividad == Regimen.COMBUSTIBLES
    if d.situacion == Situacion.PRIMER_MES and not combustibles:
        raise DeclaracionInvalida("El primer mes de actividad es solo para combustibles.")
    ventas = compras = None
    if combustibles:
        ventas = _importe(d.ventas, "las ventas de combustible")
        compras = _importe(d.compras, "las compras de combustible")
        if compras > ventas:
            raise DeclaracionInvalida("Las compras no pueden ser mayores que las ventas.")
        monto = importe(ventas - compras)
    else:
        monto = _importe(d.importe, "la facturación")
    alumnos = d.alumnos if d.actividad == Regimen.EDUCATIVO else None
    if d.actividad == Regimen.EDUCATIVO and (alumnos is None or not 1 <= alumnos <= 100_000):
        raise DeclaracionInvalida("Escribí la cantidad de alumnos.")
    return replace(
        d,
        importe=monto,
        ventas=ventas,
        compras=compras,
        alumnos=alumnos,
        aclaracion=_texto(
            d.aclaracion,
            1000,
            "Explicación de tu situación",
            obligatorio=d.situacion != Situacion.DICIEMBRE,
        ),
    )


def _validar_firmante(d: Datos, *, exigir_correo: bool) -> Datos:
    if d.caracter not in {c.value for c in Caracter}:
        raise DeclaracionInvalida("Elegí en qué carácter firma.")
    dni = solo_digitos(d.dni)
    if not 7 <= len(dni) <= 8:
        raise DeclaracionInvalida("El DNI de quien firma tiene 7 u 8 números.")
    correo = (d.correo or "").strip().lower()
    if (correo or exigir_correo) and (
        len(correo) > 255 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", correo)
    ):
        raise DeclaracionInvalida("El correo no está bien escrito.")
    telefono = _texto(d.telefono, 40, "Teléfono", obligatorio=exigir_correo)
    if telefono and not 10 <= len(solo_digitos(telefono)) <= 15:
        raise DeclaracionInvalida(
            "Escribí el teléfono con la característica, por ejemplo 264 4000000."
        )
    return replace(
        d,
        firmante=_texto(d.firmante, 200, "Nombre de quien firma"),
        dni=dni,
        correo=correo,
        telefono=telefono,
    )


def validar_parte(d: Datos, parte: Parte, *, exigir_correo: bool = True) -> Datos:
    if parte is Parte.COMERCIO:
        return _validar_comercio(d)
    if parte is Parte.DECLARADO:
        return _validar_declarado(d)
    return _validar_firmante(d, exigir_correo=exigir_correo)


def validar(d: Datos, *, exigir_correo: bool = True) -> Datos:
    for parte in Parte:
        d = validar_parte(d, parte, exigir_correo=exigir_correo)
    return d


def partes_que_faltan(d: Datos) -> list[Parte]:
    """Los pasos que el comercio todavía no completó."""
    faltan = []
    for parte in Parte:
        try:
            validar_parte(d, parte)
        except DeclaracionInvalida:
            faltan.append(parte)
    return faltan


def codigo_control(d: Datos, ejercicio: int) -> str:
    """Va impreso en la hoja que se firma: si los datos cambian, cambia, y hay que firmar otra."""
    contacto = {"correo", "telefono"}
    partes = [f"{k}={v}" for k, v in sorted(asdict(d).items()) if k not in contacto]
    return hashlib.sha256("|".join([str(ejercicio), *partes]).encode()).hexdigest()[:8].upper()


def periodo(d: Datos, ejercicio: int) -> str:
    return {
        Situacion.DICIEMBRE: f"diciembre de {ejercicio - 1}",
        Situacion.ESTACIONAL: f"promedio mensual de {ejercicio - 1}",
        Situacion.PRIMER_MES: "primer mes completo de actividad",
    }[Situacion(d.situacion)]


def renglones_importe(d: Datos, ejercicio: int) -> list[tuple[str, str]]:
    """Lo que declaró, para la hoja, el comprobante y las pantallas."""
    if not d.situacion:  # todavía no llegó a ese paso
        return []
    p = periodo(d, ejercicio)
    monto = formatear_pesos(d.importe or Decimal(0))
    if d.ventas is not None and d.compras is not None:
        filas = [
            (f"Ventas de combustible, {p}", formatear_pesos(d.ventas)),
            (f"Compras de combustible, {p}", formatear_pesos(d.compras)),
            ("Margen (ventas menos compras)", monto),
        ]
    else:
        filas = [(f"Facturación, {p}", monto)]
    if d.alumnos is not None:
        filas.append(("Cantidad de alumnos", str(d.alumnos)))
    return filas


def fuera_de_termino(presentada: date, vence: date) -> bool:
    return presentada > vence


def categoria(t: Tarifa, actividad: Regimen, monto: Decimal) -> str:
    """El encuadre del art. 19; vacío si la actividad no va por categorías."""
    if actividad is Regimen.SEGUROS:
        return "Categoría IV"
    if actividad is Regimen.BANCOS:
        return "Categoría V"
    if actividad not in (Regimen.GENERAL, Regimen.BEBIDAS, Regimen.COMBUSTIBLES) or monto <= 0:
        return ""
    cat = categoria_general(t, monto)
    if cat is not None:
        return f"Categoría {cat}"
    if actividad is Regimen.BEBIDAS:
        return "Categoría III"
    return "Gran Contribuyente" if actividad is Regimen.GENERAL else ""
