"""Lo que comparten el portal del comercio y la oficina."""

from __future__ import annotations

import base64
import binascii
import uuid
from collections.abc import Awaitable
from dataclasses import fields
from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field

from municipal.modules.declaraciones.application import servicio
from municipal.modules.declaraciones.domain.reglas import (
    ACTIVIDADES,
    ETIQUETA_CARACTER,
    ETIQUETA_ESTADO,
    ETIQUETA_PAPEL,
    Caracter,
    Datos,
    DeclaracionInvalida,
    Estado,
    Papel,
    renglones_importe,
)
from municipal.modules.declaraciones.infrastructure.models import (
    ArchivoModel,
    DeclaracionModel,
    EjercicioModel,
)
from municipal.modules.habilitaciones.application.servicio import SinPermiso
from municipal.modules.rentas.domain.calculo import Regimen
from municipal.shared.infrastructure.correo import Correo

MAX_BASE64 = 12_000_000


async def hacer[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except servicio.NoExiste as exc:
        raise HTTPException(404, str(exc)) from exc
    except SinPermiso as exc:
        raise HTTPException(403, str(exc)) from exc
    except DeclaracionInvalida as exc:
        raise HTTPException(422, str(exc)) from exc


async def enviar[T](correo: Correo, r: servicio.Resultado[T]) -> T:
    for m in r.mensajes:
        await run_in_threadpool(correo.enviar, m)
    return r.valor


class ArchivoIn(BaseModel):
    papel: str = Field(max_length=12)
    nombre: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)

    def recibido(self) -> servicio.Recibido:
        try:
            contenido = base64.b64decode(self.contenido_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(422, "Un archivo llegó dañado. Probá de nuevo.") from exc
        return servicio.Recibido(self.papel, self.nombre, contenido)


class DatosIn(BaseModel):
    """Con lo que no se manda vacío: qué hace falta lo dicen las reglas, con palabras claras."""

    cuit: str = Field(default="", max_length=20)
    nombre: str = Field(default="", max_length=400)
    comercio: str = Field(default="", max_length=400)
    domicilio: str = Field(default="", max_length=600)
    numero_comercio: str = Field(default="", max_length=40)
    actividad: str = Field(default="", max_length=20)
    situacion: str = Field(default="", max_length=12)
    importe: Decimal | None = None
    ventas: Decimal | None = None
    compras: Decimal | None = None
    alumnos: int | None = None
    aclaracion: str = Field(default="", max_length=2000)
    firmante: str = Field(default="", max_length=400)
    dni: str = Field(default="", max_length=20)
    caracter: str = Field(default="", max_length=15)
    correo: str = Field(default="", max_length=300)
    telefono: str = Field(default="", max_length=60)

    def datos(self) -> Datos:
        return Datos(**{f.name: getattr(self, f.name) for f in fields(Datos)})


class EjercicioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    anio: int
    vence_el: date
    abierta: bool
    abre_el: date
    iva_obligatoria: bool
    sin_iva: bool


class Opcion(BaseModel):
    valor: str
    etiqueta: str


class ListasOut(BaseModel):
    actividades: list[Opcion]
    caracteres: list[Opcion]
    papeles: list[Opcion]


def listas() -> ListasOut:
    return ListasOut(
        actividades=[Opcion(valor=k, etiqueta=v) for k, v in ACTIVIDADES.items()],
        caracteres=[Opcion(valor=k, etiqueta=v) for k, v in ETIQUETA_CARACTER.items()],
        papeles=[Opcion(valor=k, etiqueta=v) for k, v in ETIQUETA_PAPEL.items()],
    )


class PapelOut(BaseModel):
    id: uuid.UUID
    papel: str
    etiqueta: str
    nombre: str
    tamano: int
    subido_en: datetime


def papel_out(a: ArchivoModel) -> PapelOut:
    return PapelOut(
        id=a.id,
        papel=a.papel,
        etiqueta=ETIQUETA_PAPEL[Papel(a.papel)],
        nombre=a.nombre,
        tamano=a.tamano,
        subido_en=a.subido_en,
    )


class ResumenOut(BaseModel):
    id: uuid.UUID
    ejercicio: int
    numero: str
    estado: str
    estado_etiqueta: str
    comercio: str
    nombre: str
    cuit: str
    presentada_el: date | None
    fuera_de_termino: bool


def resumen(d: DeclaracionModel) -> ResumenOut:
    return ResumenOut(
        id=d.id,
        ejercicio=d.ejercicio,
        numero=servicio.numero_de(d),
        estado=d.estado,
        estado_etiqueta=ETIQUETA_ESTADO[Estado(d.estado)],
        comercio=d.comercio,
        nombre=d.nombre,
        cuit=d.cuit,
        presentada_el=d.presentada_el,
        fuera_de_termino=d.fuera_de_termino,
    )


class DatosOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    cuit: str
    nombre: str
    comercio: str
    domicilio: str
    numero_comercio: str
    actividad: str
    situacion: str
    importe: Decimal | None
    ventas: Decimal | None
    compras: Decimal | None
    alumnos: int | None
    aclaracion: str
    firmante: str
    dni: str
    caracter: str
    correo: str
    telefono: str


class Renglon(BaseModel):
    etiqueta: str
    valor: str


class DeclaracionOut(BaseModel):
    resumen: ResumenOut
    datos: DatosOut
    actividad: str
    caracter: str
    declarado: list[Renglon]
    control: str
    motivo: str
    rectifica: str
    papeles: list[PapelOut]


def declaracion_out(
    d: DeclaracionModel, papeles: list[ArchivoModel], anterior: DeclaracionModel | None
) -> DeclaracionOut:
    return DeclaracionOut(
        resumen=resumen(d),
        datos=DatosOut.model_validate(d),
        actividad=ACTIVIDADES[Regimen(d.actividad)] if d.actividad else "",
        caracter=ETIQUETA_CARACTER[Caracter(d.caracter)] if d.caracter else "",
        declarado=[
            Renglon(etiqueta=e, valor=v)
            for e, v in renglones_importe(servicio.datos_de(d), d.ejercicio)
        ],
        control=servicio.control_de(d),
        motivo=d.motivo,
        rectifica=servicio.numero_de(anterior) if anterior else "",
        papeles=[papel_out(a) for a in papeles],
    )


def ejercicio_out(e: EjercicioModel) -> EjercicioOut:
    return EjercicioOut.model_validate(e)
