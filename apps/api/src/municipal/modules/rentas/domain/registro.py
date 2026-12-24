"""Datos que carga Rentas: contribuyentes, inmuebles, comercios y sus archivos.

Reglas de lo obligatorio y de cada formato. No importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from municipal.modules.rentas.domain.calculo import CATEGORIAS_INMUEBLE
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.contribuyente import clave, es_empresa
from municipal.modules.rentas.domain.liquidacion import Objeto, validar_documento, validar_objeto


class TipoInmueble(StrEnum):
    EDIFICADO = "edificado"
    BALDIO = "baldio"


class Condicion(StrEnum):
    """Ante ARCA: con esto la OTA encuadra la Tasa Comercial (art. 19)."""

    MONOTRIBUTO = "monotributo"
    GENERAL = "general"
    SIN_INSCRIPCION = "sin_inscripcion"


@dataclass(frozen=True, slots=True)
class DatosContribuyente:
    documento: str
    nombre: str
    domicilio: str = ""
    celular: str = ""
    telefono: str = ""
    correo: str = ""
    representante: str = ""
    observaciones: str = ""


@dataclass(frozen=True, slots=True)
class DatosInmueble:
    nomenclatura: str
    domicilio: str
    tipo: TipoInmueble
    barrio: str = ""
    categoria: str = ""
    propiedad_horizontal: bool = False
    superficie: Decimal | None = None
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    observaciones: str = ""


@dataclass(frozen=True, slots=True)
class DatosComercio:
    nombre: str
    rubro: str
    domicilio: str
    condicion: Condicion
    inicio_el: date
    numero: str | None = None
    nomenclatura: str = ""
    celular: str = ""
    correo: str = ""
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    observaciones: str = ""


def _texto(valor: str, maximo: int, que: str) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) > maximo:
        raise RentasInvalida(f"{que}: hasta {maximo} letras.")
    return limpio


def _obligatorio(valor: str, maximo: int, que: str) -> str:
    limpio = _texto(valor, maximo, que)
    if len(limpio) < 2:
        raise RentasInvalida(f"Falta completar: {que.lower()}.")
    return limpio


def _telefono(valor: str, que: str) -> str:
    limpio = _texto(valor, 40, que)
    if limpio and not 10 <= len(re.sub(r"\D", "", limpio)) <= 15:
        raise RentasInvalida(f"{que}: escribilo con la característica, por ejemplo 264 4000000.")
    return limpio


def _correo(valor: str) -> str:
    limpio = valor.strip().lower()
    if limpio and (len(limpio) > 255 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", limpio)):
        raise RentasInvalida("El correo no está bien escrito.")
    return limpio


def _ubicacion(
    latitud: Decimal | None, longitud: Decimal | None
) -> tuple[Decimal | None, Decimal | None]:
    if latitud is None and longitud is None:
        return None, None
    if latitud is None or longitud is None:
        raise RentasInvalida("La ubicación lleva la latitud y la longitud.")
    # Provincia de San Juan, con margen: un punto afuera es un error de carga.
    if not (Decimal(-33) <= latitud <= Decimal(-28) and Decimal(-71) <= longitud <= Decimal(-66)):
        raise RentasInvalida("La ubicación quedó fuera de la provincia de San Juan.")
    seis = Decimal("0.000001")
    return latitud.quantize(seis), longitud.quantize(seis)


def validar_contribuyente(d: DatosContribuyente) -> DatosContribuyente:
    limpio = replace(
        d,
        documento=validar_documento(d.documento),
        nombre=_obligatorio(d.nombre, 200, "Nombre y apellido o razón social"),
        domicilio=_texto(d.domicilio, 200, "Domicilio"),
        celular=_telefono(d.celular, "Celular"),
        telefono=_telefono(d.telefono, "Otro teléfono"),
        correo=_correo(d.correo),
        representante=_texto(d.representante, 200, "Representante"),
        observaciones=_texto(d.observaciones, 1000, "Observaciones"),
    )
    if len(limpio.documento) in (9, 10):
        raise RentasInvalida("El DNI lleva 7 u 8 números y el CUIT, 11.")
    if len(limpio.documento) == 11 and not cuit_valido(limpio.documento):
        raise RentasInvalida("El CUIT no es correcto: revisá los números.")
    if not (limpio.celular or limpio.correo):
        raise RentasInvalida("Cargá el celular o el correo, para poder avisarle.")
    if not es_empresa(clave(limpio.documento)):
        limpio = replace(limpio, representante="")
    return limpio


def cuit_valido(cuit: str) -> bool:
    suma = sum(int(n) * f for n, f in zip(cuit, (5, 4, 3, 2, 7, 6, 5, 4, 3, 2), strict=False))
    verificador = (11 - suma % 11) % 11
    return verificador != 10 and verificador == int(cuit[10])


def validar_inmueble(d: DatosInmueble) -> DatosInmueble:
    if d.categoria and d.categoria not in CATEGORIAS_INMUEBLE:
        raise RentasInvalida("La categoría va de la A a la F.")
    if d.superficie is not None and not 0 < d.superficie < Decimal("1000000000"):
        raise RentasInvalida("La superficie tiene que ser mayor que cero.")
    latitud, longitud = _ubicacion(d.latitud, d.longitud)
    return replace(
        d,
        nomenclatura=validar_objeto(Objeto.INMUEBLE, d.nomenclatura),
        domicilio=_obligatorio(d.domicilio, 200, "Calle y número"),
        barrio=_texto(d.barrio, 120, "Barrio"),
        superficie=None if d.superficie is None else d.superficie.quantize(Decimal("0.01")),
        latitud=latitud,
        longitud=longitud,
        observaciones=_texto(d.observaciones, 1000, "Observaciones"),
    )


def validar_comercio(d: DatosComercio, hoy: date) -> DatosComercio:
    if d.inicio_el > hoy:
        raise RentasInvalida("El inicio de actividades no puede ser una fecha futura.")
    latitud, longitud = _ubicacion(d.latitud, d.longitud)
    numero = (d.numero or "").strip()
    return replace(
        d,
        nombre=_obligatorio(d.nombre, 200, "Nombre del comercio"),
        rubro=_obligatorio(d.rubro, 120, "Rubro"),
        domicilio=_obligatorio(d.domicilio, 200, "Calle y número"),
        numero=validar_objeto(Objeto.COMERCIO, numero) if numero else None,
        nomenclatura=validar_objeto(Objeto.INMUEBLE, d.nomenclatura)
        if d.nomenclatura.strip()
        else "",
        celular=_telefono(d.celular, "Celular"),
        correo=_correo(d.correo),
        latitud=latitud,
        longitud=longitud,
        observaciones=_texto(d.observaciones, 1000, "Observaciones"),
    )


def leer_decimal(valor: str, que: str) -> Decimal | None:
    """«250,5» o «-31.5375»; vacío es None."""
    limpio = valor.strip().replace(",", ".")
    if not limpio:
        return None
    try:
        numero = Decimal(limpio)
    except InvalidOperation:
        numero = Decimal("NaN")
    if not numero.is_finite() or len(limpio) > 20:
        raise RentasInvalida(f"{que}: escribí un número.")
    return numero


# --- Archivos ----------------------------------------------------------------------------------

_OFFICE = "application/vnd.openxmlformats-officedocument."
EXCEL, WORD = f"{_OFFICE}spreadsheetml.sheet", f"{_OFFICE}wordprocessingml.document"
A_LA_VISTA = frozenset({"application/pdf", "image/jpeg", "image/png", "image/webp"})
_OLE = {"xls": "application/vnd.ms-excel", "doc": "application/msword"}


@dataclass(frozen=True, slots=True)
class Archivo:
    nombre: str
    tipo: str
    contenido: bytes


def _tipo(nombre: str, contenido: bytes) -> str | None:
    """El tipo real, por lo que tiene adentro y no por cómo se llama."""
    if contenido.startswith(b"%PDF-"):
        return "application/pdf"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    if contenido.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return _OLE.get(nombre.rpartition(".")[2].lower())
    if contenido.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(contenido)) as z:
                partes = z.namelist()
        except zipfile.BadZipFile:
            return None
        if any(p.lower().endswith("vbaproject.bin") for p in partes):
            raise RentasInvalida(f"{nombre}: no se aceptan archivos con macros.")
        if "xl/workbook.xml" in partes:
            return EXCEL
        if "word/document.xml" in partes:
            return WORD
    return None


def validar_archivo(nombre: str, contenido: bytes, maximo_mb: int) -> Archivo:
    limpio = re.sub(r"[^\w.\- ]", "_", nombre.strip())[-150:] or "archivo"
    if not contenido:
        raise RentasInvalida(f"{limpio}: el archivo está vacío.")
    if len(contenido) > maximo_mb * 1024 * 1024:
        raise RentasInvalida(f"{limpio}: el archivo supera {maximo_mb} MB.")
    tipo = _tipo(limpio, contenido)
    if tipo is None:
        raise RentasInvalida(f"{limpio}: se aceptan PDF, fotos (JPG, PNG o WebP), Excel y Word.")
    return Archivo(limpio, tipo, contenido)
