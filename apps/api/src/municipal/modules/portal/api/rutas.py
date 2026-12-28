"""El portal del comercio (comercio.rivadavia.gob.ar/mi-cuenta): lo que ve cada cuenta.

Cada función sigue en su módulo; acá solo se junta lo de una cuenta. Las cuentas son de otro realm:
ninguna ruta de acá sirve con un usuario del municipio, ni al revés.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings, get_settings
from municipal.modules.declaraciones.api.esquemas import (
    ArchivoIn,
    DatosIn,
    DeclaracionOut,
    EjercicioOut,
    ListasOut,
    ResumenOut,
    declaracion_out,
    ejercicio_out,
    enviar,
    hacer,
    listas,
    resumen,
)
from municipal.modules.declaraciones.api.rutas import pdf
from municipal.modules.declaraciones.application import servicio as declaraciones
from municipal.modules.declaraciones.domain.reglas import (
    CORRIGE_EL_COMERCIO,
    ETIQUETA_PAPEL,
    SE_RECTIFICA,
    Estado,
    Parte,
    papeles_que_faltan,
    partes_que_faltan,
)
from municipal.modules.habilitaciones.api import rutas as habilitaciones_api
from municipal.modules.habilitaciones.application import cuenta as de_la_cuenta
from municipal.modules.habilitaciones.application import servicio as habilitaciones
from municipal.modules.habilitaciones.domain.reglas import ETIQUETA_SOLICITUD, EstadoSolicitud
from municipal.modules.identidad.api.deps import CuentaDep
from municipal.shared.infrastructure.correo import Correo, get_correo
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/portal", tags=["portal del comercio"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
CorreoDep = Annotated[Correo, Depends(get_correo)]


class SolicitudOut(BaseModel):
    id: uuid.UUID
    numero: str
    nombre: str
    estado: str
    estado_etiqueta: str
    presentada_en: datetime


class CuentaOut(BaseModel):
    nombre: str
    correo: str
    ejercicios: list[EjercicioOut]  # los que se pueden presentar por internet
    por_abrir: list[EjercicioOut]  # los que abren más adelante
    declaraciones: list[ResumenOut]
    solicitudes: list[SolicitudOut]
    solicitudes_por_revisar: bool  # hay con su correo, y Comercio tiene que revisar de quién son


@router.get("/cuenta", response_model=CuentaOut)
async def mi_cuenta(cuenta: CuentaDep, session: SessionDep) -> CuentaOut:
    abiertos = [e for e in await declaraciones.ejercicios(session) if e.abierta]
    return CuentaOut(
        nombre=cuenta.nombre,
        correo=cuenta.correo,
        ejercicios=[ejercicio_out(e) for e in abiertos if declaraciones.se_presenta(e)],
        por_abrir=[ejercicio_out(e) for e in abiertos if not declaraciones.se_presenta(e)],
        declaraciones=[resumen(d) for d in await declaraciones.las_de(session, cuenta)],
        solicitudes=[
            SolicitudOut(
                id=s.id,
                numero=habilitaciones.numero_solicitud(s),
                nombre=s.nombre_fantasia or s.razon_social,
                estado=s.estado,
                estado_etiqueta=ETIQUETA_SOLICITUD[EstadoSolicitud(s.estado)],
                presentada_en=s.presentada_en,
            )
            for s in await de_la_cuenta.solicitudes(session, cuenta.correo)
        ],
        solicitudes_por_revisar=await de_la_cuenta.hay_por_revisar(session, cuenta.correo),
    )


# --- Habilitación ------------------------------------------------------------------------------


@router.get("/solicitudes/{id_}", response_model=habilitaciones_api.SeguimientoOut)
async def ver_solicitud(
    id_: uuid.UUID, cuenta: CuentaDep, session: SessionDep, cfg: SettingsDep
) -> habilitaciones_api.SeguimientoOut:
    s = await habilitaciones_api._hacer(de_la_cuenta.solicitud(session, cuenta.correo, id_))
    return await habilitaciones_api.armar_seguimiento(session, cfg, s)


@router.post("/solicitudes/{id_}/archivos", response_model=habilitaciones_api.MensajeOut)
async def completar_solicitud(
    id_: uuid.UUID,
    cuerpo: habilitaciones_api.CompletarIn,
    cuenta: CuentaDep,
    session: SessionDep,
    cfg: SettingsDep,
) -> habilitaciones_api.MensajeOut:
    recibidos = habilitaciones_api._archivos(cuerpo.archivos)
    await habilitaciones_api._hacer(
        de_la_cuenta.completar(session, cfg, cuenta.correo, id_, recibidos)
    )
    return habilitaciones_api.MensajeOut(
        mensaje="Recibimos los papeles. La solicitud volvió a revisión."
    )


# --- Declaración jurada ------------------------------------------------------------------------


class FormularioOut(BaseModel):
    listas: ListasOut
    archivo_max_mb: int


@router.get("/declaraciones/formulario", response_model=FormularioOut)
async def formulario(_: CuentaDep, cfg: SettingsDep) -> FormularioOut:
    return FormularioOut(listas=listas(), archivo_max_mb=cfg.habilitaciones_archivo_max_mb)


class NuevaIn(DatosIn):
    ejercicio: int


class IdOut(BaseModel):
    id: uuid.UUID


@router.post("/declaraciones", response_model=IdOut, status_code=201)
async def empezar(cuerpo: NuevaIn, cuenta: CuentaDep, session: SessionDep) -> IdOut:
    d = await hacer(declaraciones.empezar(session, cuenta, cuerpo.ejercicio, cuerpo.datos()))
    return IdOut(id=d.id)


class MiDeclaracionOut(BaseModel):
    declaracion: DeclaracionOut
    ejercicio: EjercicioOut
    se_corrige: bool
    se_rectifica: bool
    completar: list[Parte]  # los pasos de datos que faltan
    faltan: list[str]  # los papeles
    pide_poder: bool


@router.get("/declaraciones/{id_}", response_model=MiDeclaracionOut)
async def ver(id_: uuid.UUID, cuenta: CuentaDep, session: SessionDep) -> MiDeclaracionOut:
    d = await hacer(declaraciones.la_de(session, cuenta, id_))
    papeles = await declaraciones.archivos(session, d.id)
    e = await hacer(declaraciones._ejercicio(session, d.ejercicio))
    faltan = papeles_que_faltan(
        {a.papel for a in papeles}, iva_obligatoria=e.iva_obligatoria, caracter=d.caracter
    )
    return MiDeclaracionOut(
        declaracion=declaracion_out(d, papeles, await declaraciones.anterior_de(session, d)),
        ejercicio=ejercicio_out(e),
        se_corrige=Estado(d.estado) in CORRIGE_EL_COMERCIO,
        se_rectifica=Estado(d.estado) in SE_RECTIFICA,
        completar=partes_que_faltan(declaraciones.datos_de(d)),
        faltan=[ETIQUETA_PAPEL[p] for p in faltan],
        pide_poder=d.caracter == "apoderado",
    )


class ParteIn(DatosIn):
    parte: Parte


class CorregidaOut(BaseModel):
    volver_a_firmar: bool


@router.put("/declaraciones/{id_}", response_model=CorregidaOut)
async def guardar_parte(
    id_: uuid.UUID, cuerpo: ParteIn, cuenta: CuentaDep, session: SessionDep
) -> CorregidaOut:
    refirmar = await hacer(
        declaraciones.guardar_parte(session, cuenta, id_, cuerpo.parte, cuerpo.datos())
    )
    return CorregidaOut(volver_a_firmar=refirmar)


@router.post("/declaraciones/{id_}/archivos", status_code=204)
async def subir(
    id_: uuid.UUID, cuerpo: ArchivoIn, cuenta: CuentaDep, session: SessionDep, cfg: SettingsDep
) -> None:
    await hacer(declaraciones.subir(session, cfg, cuenta, id_, cuerpo.recibido()))


class NumeroOut(BaseModel):
    numero: str = Field(description="Número y año, por ejemplo 12/2027")


@router.post("/declaraciones/{id_}/presentar", response_model=NumeroOut)
async def presentar(
    id_: uuid.UUID, cuenta: CuentaDep, session: SessionDep, cfg: SettingsDep, correo: CorreoDep
) -> NumeroOut:
    r = await hacer(declaraciones.presentar(session, cfg, cuenta, id_))
    return NumeroOut(numero=declaraciones.numero_de(await enviar(correo, r)))


@router.post("/declaraciones/{id_}/rectificar", response_model=IdOut)
async def rectificar(id_: uuid.UUID, cuenta: CuentaDep, session: SessionDep) -> IdOut:
    return IdOut(id=await hacer(declaraciones.rectificar(session, cuenta, id_)))


@router.get("/declaraciones/{id_}/hoja")
async def hoja(id_: uuid.UUID, cuenta: CuentaDep, session: SessionDep) -> Response:
    d = await hacer(declaraciones.la_de(session, cuenta, id_))
    return pdf(await hacer(declaraciones.hoja(session, d)), f"declaracion-jurada-{d.ejercicio}.pdf")


@router.get("/declaraciones/{id_}/comprobante")
async def comprobante(id_: uuid.UUID, cuenta: CuentaDep, session: SessionDep) -> Response:
    d = await hacer(declaraciones.la_de(session, cuenta, id_))
    return pdf(await hacer(declaraciones.comprobante(session, d)), f"comprobante-{d.numero}.pdf")
