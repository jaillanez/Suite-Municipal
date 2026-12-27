"""Comercio → DDJJ: la bandeja, la carga en papel y la configuración. Lo del comercio está en el
módulo `portal`."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any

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
from municipal.modules.declaraciones.application import servicio
from municipal.modules.declaraciones.domain.reglas import Estado
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.habilitaciones.application import servicio as habilitaciones
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.infrastructure.correo import Correo, get_correo
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/declaraciones", tags=["declaraciones"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
CorreoDep = Annotated[Correo, Depends(get_correo)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]


class InicioOut(BaseModel):
    ejercicios: list[EjercicioOut]
    listas: ListasOut
    archivo_max_mb: int


@router.get("/inicio", response_model=InicioOut)
async def inicio(alcance: AlcanceDep, session: SessionDep, cfg: SettingsDep) -> InicioOut:
    await hacer(habilitaciones.exigir_opera(session, alcance))
    return InicioOut(
        ejercicios=[ejercicio_out(e) for e in await servicio.ejercicios(session)],
        listas=listas(),
        archivo_max_mb=cfg.habilitaciones_archivo_max_mb,
    )


class EjercicioIn(BaseModel):
    vence_el: date
    abierta: bool
    abre_el: date
    iva_obligatoria: bool
    sin_iva: bool


@router.put("/ejercicios/{anio}", response_model=EjercicioOut)
async def guardar_ejercicio(
    anio: int, cuerpo: EjercicioIn, alcance: AlcanceDep, session: SessionDep
) -> EjercicioOut:
    e = await hacer(servicio.guardar_ejercicio(session, alcance, anio, **cuerpo.model_dump()))
    return ejercicio_out(e)


class FilaOut(ResumenOut):
    origen: str
    arca_resultado: str


class BandejaOut(BaseModel):
    filas: list[FilaOut]
    cantidades: dict[str, int]
    total: int
    por_pagina: int


class BuscarIn(BaseModel):
    # En el cuerpo y no en la dirección: el CUIT no queda en los registros de acceso.
    ejercicio: int
    estado: Estado | None = None
    q: str = Field(default="", max_length=200)
    pagina: int = Field(default=1, ge=1, le=100_000)


@router.post("/buscar", response_model=BandejaOut)
async def buscar(cuerpo: BuscarIn, alcance: AlcanceDep, session: SessionDep) -> BandejaOut:
    b = await hacer(
        servicio.bandeja(
            session,
            alcance,
            ejercicio=cuerpo.ejercicio,
            estado=cuerpo.estado.value if cuerpo.estado else "",
            buscado=cuerpo.q,
            pagina=cuerpo.pagina,
        )
    )
    return BandejaOut(
        filas=[
            FilaOut(**resumen(d).model_dump(), origen=d.origen, arca_resultado=d.arca_resultado)
            for d in b.filas
        ],
        cantidades=b.cantidades,
        total=b.total,
        por_pagina=servicio.POR_PAGINA,
    )


class PapelDeclaradoIn(DatosIn):
    ejercicio: int
    recibida_el: date
    archivos: list[ArchivoIn] = Field(max_length=servicio.MAX_ARCHIVOS)


class IdOut(BaseModel):
    id: uuid.UUID


@router.post("", response_model=IdOut, status_code=201)
async def cargar(
    cuerpo: PapelDeclaradoIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> IdOut:
    r = await hacer(
        servicio.cargar_papel(
            session,
            cfg,
            alcance,
            cuerpo.ejercicio,
            cuerpo.datos(),
            cuerpo.recibida_el,
            [a.recibido() for a in cuerpo.archivos],
        )
    )
    return IdOut(id=(await enviar(correo, r)).id)


@router.get("/archivos/{id_}")
async def ver_archivo(id_: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> Response:
    a = await hacer(servicio.archivo(session, alcance, id_))
    return Response(
        a.contenido,
        media_type=a.tipo,
        headers={
            "Content-Disposition": f'inline; filename="{a.nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


class TasaOut(BaseModel):
    zona: str
    categoria: str
    total: Decimal | None
    pasos: list[str]
    avisos: list[str]


class ComercioOut(BaseModel):
    id: uuid.UUID
    nombre: str
    domicilio: str
    zona: str


class HistorialOut(BaseModel):
    en: datetime
    por: str
    que: str
    detalle: str


class FichaOut(BaseModel):
    declaracion: DeclaracionOut
    origen: str
    arca_resultado: str
    arca_detalle: str
    arca_por: str
    arca_en: datetime | None
    zona: str
    categoria: str
    calculo: dict[str, Any] | None
    comercio_id: uuid.UUID | None
    tasas: list[TasaOut]
    comercios: list[ComercioOut]
    otras: list[ResumenOut]
    historial: list[HistorialOut]


@router.get("/{id_}", response_model=FichaOut)
async def ver(id_: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> FichaOut:
    f = await hacer(servicio.ver(session, alcance, id_))
    d = f.declaracion
    return FichaOut(
        declaracion=declaracion_out(d, f.archivos, await servicio.anterior_de(session, d)),
        origen=d.origen,
        arca_resultado=d.arca_resultado,
        arca_detalle=d.arca_detalle,
        arca_por=d.arca_por,
        arca_en=d.arca_en,
        zona=d.zona,
        categoria=d.categoria,
        calculo=d.calculo,
        comercio_id=d.comercio_id,
        tasas=[
            TasaOut(
                zona=t.zona, categoria=t.categoria, total=t.total, pasos=t.pasos, avisos=t.avisos
            )
            for t in f.tasas
        ],
        comercios=[
            ComercioOut(id=x.id, nombre=x.nombre, domicilio=x.domicilio, zona=x.zona)
            for x in f.comercios
        ],
        otras=[resumen(o) for o in f.otras],
        historial=[
            HistorialOut(en=h.en, por=h.por, que=h.que, detalle=h.detalle) for h in f.historial
        ],
    )


@router.get("/{id_}/comprobante")
async def comprobante(id_: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> Response:
    d = (await hacer(servicio.ver(session, alcance, id_))).declaracion
    return pdf(await hacer(servicio.comprobante(session, d)), f"comprobante-{d.numero}.pdf")


def pdf(contenido: bytes, nombre: str) -> Response:
    return Response(
        contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "Cache-Control": "no-store",
        },
    )


class ArcaIn(BaseModel):
    resultado: str = Field(max_length=12)
    detalle: str = Field(default="", max_length=2000)


@router.post("/{id_}/arca", status_code=204)
async def arca(id_: uuid.UUID, cuerpo: ArcaIn, alcance: AlcanceDep, session: SessionDep) -> None:
    await hacer(servicio.anotar_arca(session, alcance, id_, cuerpo.resultado, cuerpo.detalle))


class DevolverIn(BaseModel):
    estado: Estado
    motivo: str = Field(max_length=4000)


@router.post("/{id_}/devolver", status_code=204)
async def devolver(
    id_: uuid.UUID,
    cuerpo: DevolverIn,
    alcance: AlcanceDep,
    session: SessionDep,
    cfg: SettingsDep,
    correo: CorreoDep,
) -> None:
    r = await hacer(servicio.devolver(session, cfg, alcance, id_, cuerpo.estado, cuerpo.motivo))
    await enviar(correo, r)


class AceptarIn(BaseModel):
    zona: str = Field(default="", max_length=1)
    comercio_id: uuid.UUID | None = None


@router.post("/{id_}/aceptar", status_code=204)
async def aceptar(
    id_: uuid.UUID,
    cuerpo: AceptarIn,
    alcance: AlcanceDep,
    session: SessionDep,
    correo: CorreoDep,
) -> None:
    r = await hacer(servicio.aceptar(session, alcance, id_, cuerpo.zona, cuerpo.comercio_id))
    await enviar(correo, r)


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=4000)


@router.post("/{id_}/reabrir", status_code=204)
async def reabrir(
    id_: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    await hacer(servicio.reabrir(session, alcance, id_, cuerpo.motivo))
