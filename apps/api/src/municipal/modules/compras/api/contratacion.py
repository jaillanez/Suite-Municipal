"""API de los tipos de contratación, el pliego y las garantías.

Importes y porcentajes viajan como texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from municipal.modules.compras.api.rutas import (
    ERRORES,
    AlcanceDep,
    ArchivoIn,
    SessionDep,
    _error,
    responder_archivo,
)
from municipal.modules.compras.application import contratacion as servicio
from municipal.modules.compras.domain.contratacion import (
    ETIQUETA_GARANTIA,
    ClaseGarantia,
    Regla,
    Tipo,
    leer_importe,
    leer_norma,
    leer_porcentaje,
)

router = APIRouter(prefix="/api/v1/compras", tags=["compras"])
PEDIDO = "/pedidos/{id_pedido}/contratacion"


# --- Configuración -----------------------------------------------------------------------------


class ReglaOut(BaseModel):
    vigente_desde: date
    tope: Decimal | None
    sin_tope: bool  # para cualquier importe
    minimo_presupuestos: int | None
    lleva_pliego: bool
    garantia_oferta: bool
    garantia_oferta_pct: Decimal | None
    garantia_cumplimiento: bool
    garantia_cumplimiento_pct: Decimal | None
    norma: str
    impide_adjudicar: bool


class TipoCargadoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activa: bool
    vigente: ReglaOut | None  # hoy
    reglas: list[ReglaOut]  # de la más nueva a la más vieja


def _regla(r: Regla | None) -> ReglaOut | None:
    return ReglaOut(**{k: getattr(r, k) for k in ReglaOut.model_fields}) if r else None


@router.get("/tipos", response_model=list[TipoCargadoOut])
async def tipos(_alcance: AlcanceDep, session: SessionDep) -> list[TipoCargadoOut]:
    return [
        TipoCargadoOut(
            id=t.forma.id,
            nombre=t.forma.nombre,
            activa=t.forma.activa,
            vigente=_regla(t.vigente),
            reglas=[s for s in (_regla(r) for r in t.reglas) if s is not None],
        )
        for t in await servicio.listar_tipos(session)
    ]


class ReglaIn(BaseModel):
    tope: str = Field(default="", max_length=40)
    sin_tope: bool = False
    minimo_presupuestos: int | None = None
    lleva_pliego: bool = False
    garantia_oferta: bool = False
    garantia_oferta_pct: str = Field(default="", max_length=10)
    garantia_cumplimiento: bool = False
    garantia_cumplimiento_pct: str = Field(default="", max_length=10)
    norma: str = Field(default="", max_length=400)
    impide_adjudicar: bool = False


@router.put("/tipos/{id_forma}/valores/{desde}", response_model=list[TipoCargadoOut])
async def guardar_valores(
    id_forma: uuid.UUID, desde: date, cuerpo: ReglaIn, alcance: AlcanceDep, session: SessionDep
) -> list[TipoCargadoOut]:
    try:
        await servicio.guardar_regla(
            session,
            alcance,
            id_forma,
            Regla(
                vigente_desde=desde,
                tope=leer_importe(cuerpo.tope, "el tope"),
                sin_tope=cuerpo.sin_tope,
                minimo_presupuestos=cuerpo.minimo_presupuestos,
                lleva_pliego=cuerpo.lleva_pliego,
                garantia_oferta=cuerpo.garantia_oferta,
                garantia_oferta_pct=leer_porcentaje(
                    cuerpo.garantia_oferta_pct, "el porcentaje de la garantía de oferta"
                ),
                garantia_cumplimiento=cuerpo.garantia_cumplimiento,
                garantia_cumplimiento_pct=leer_porcentaje(
                    cuerpo.garantia_cumplimiento_pct,
                    "el porcentaje de la garantía de cumplimiento",
                ),
                norma=leer_norma(cuerpo.norma),
                impide_adjudicar=cuerpo.impide_adjudicar,
            ),
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await tipos(alcance, session)


@router.delete("/tipos/{id_forma}/valores/{desde}", status_code=204)
async def quitar_valores(
    id_forma: uuid.UUID, desde: date, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.quitar_regla(session, alcance, id_forma, desde)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


# --- La contratación de un pedido --------------------------------------------------------------


class TipoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    regla: ReglaOut | None


class ElegidaOut(TipoOut):
    motivo: str
    motivo_adjudicacion: str
    fecha: date
    elegida_por: str


class RepetidoOut(BaseModel):
    id: uuid.UUID
    numero: str
    fecha: date
    asunto: str
    mismo_rubro: bool
    articulos: list[str]
    importe: Decimal | None


class PliegoOut(BaseModel):
    id: uuid.UUID
    descripcion: str
    nombre: str
    subido_en: datetime
    subido_por: str


class GarantiaOut(BaseModel):
    id: uuid.UUID
    clase: ClaseGarantia
    clase_etiqueta: str
    proveedor_nombre: str
    instrumento: str
    importe: Decimal
    recibida_el: date
    vence_el: date | None
    devuelta_el: date | None


class ProveedorGarantiaOut(BaseModel):
    clase: ClaseGarantia
    proveedor_id: uuid.UUID
    nombre: str


class ContratacionOut(BaseModel):
    elegida: ElegidaOut | None
    importe: Decimal | None
    sugerido: TipoOut | None
    control: bool
    opciones: list[TipoOut]
    observaciones: list[str]
    avisos: list[str]
    repetidos: list[RepetidoOut]
    dias_repetidos: int | None
    total_repetidos: Decimal | None
    pasan_juntos: bool
    pliegos: list[PliegoOut]
    garantias: list[GarantiaOut]
    proveedores: list[ProveedorGarantiaOut]
    puede_elegir: bool
    puede_quitar_pliego: bool
    puede_garantias: bool


def _tipo(t: Tipo) -> TipoOut:
    return TipoOut(id=t.id, nombre=t.nombre, regla=_regla(t.regla))


@router.get(PEDIDO, response_model=ContratacionOut)
async def consultar(
    id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> ContratacionOut:
    try:
        d = await servicio.consultar(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc
    return ContratacionOut(
        elegida=ElegidaOut(
            **_tipo(d.tipo).model_dump(),
            motivo=d.elegida.motivo,
            motivo_adjudicacion=d.elegida.motivo_adjudicacion,
            fecha=d.elegida.fecha,
            elegida_por=d.elegida.elegida_por,
        )
        if d.elegida is not None and d.tipo is not None
        else None,
        importe=d.importe,
        sugerido=_tipo(d.sugerido) if d.sugerido is not None else None,
        control=d.control,
        opciones=[_tipo(t) for t in d.opciones] if d.puede_elegir else [],
        observaciones=d.observaciones,
        avisos=d.avisos,
        repetidos=[
            RepetidoOut(
                id=r.pedido.id,
                numero=f"{r.pedido.numero}/{r.pedido.anio}",
                fecha=r.pedido.fecha,
                asunto=r.asunto,
                mismo_rubro=r.mismo_rubro,
                articulos=r.articulos,
                importe=r.importe,
            )
            for r in d.repetidos
        ],
        dias_repetidos=d.dias_repetidos,
        total_repetidos=d.total_repetidos,
        pasan_juntos=d.pasan_juntos,
        pliegos=[
            PliegoOut(
                id=p.id,
                descripcion=p.descripcion,
                nombre=p.nombre,
                subido_en=p.subido_en,
                subido_por=p.subido_por,
            )
            for p in d.pliegos
        ],
        garantias=[
            GarantiaOut(
                id=g.id,
                clase=ClaseGarantia(g.clase),
                clase_etiqueta=ETIQUETA_GARANTIA[ClaseGarantia(g.clase)],
                proveedor_nombre=g.proveedor_nombre,
                instrumento=g.instrumento,
                importe=g.importe,
                recibida_el=g.recibida_el,
                vence_el=g.vence_el,
                devuelta_el=g.devuelta_el,
            )
            for g in d.garantias
        ],
        proveedores=[
            ProveedorGarantiaOut(clase=clase, proveedor_id=o.proveedor_id, nombre=o.nombre)
            for clase, lista in d.proveedores.items()
            for o in lista
        ]
        if d.puede_garantias
        else [],
        puede_elegir=d.puede_elegir,
        puede_quitar_pliego=d.puede_quitar_pliego,
        puede_garantias=d.puede_garantias,
    )


class ElegirIn(BaseModel):
    forma_id: uuid.UUID
    motivo: str = Field(default="", max_length=2000)


@router.put(PEDIDO, response_model=ContratacionOut)
async def elegir(
    id_pedido: uuid.UUID, cuerpo: ElegirIn, alcance: AlcanceDep, session: SessionDep
) -> ContratacionOut:
    try:
        await servicio.elegir_tipo(
            session, alcance, id_pedido, id_forma=cuerpo.forma_id, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await consultar(id_pedido, alcance, session)


# --- Pliego ------------------------------------------------------------------------------------


class PliegoIn(BaseModel):
    descripcion: str = Field(max_length=400)
    archivo: ArchivoIn


@router.post(PEDIDO + "/pliegos", response_model=ContratacionOut, status_code=201)
async def agregar_pliego(
    id_pedido: uuid.UUID, cuerpo: PliegoIn, alcance: AlcanceDep, session: SessionDep
) -> ContratacionOut:
    try:
        await servicio.agregar_pliego(
            session,
            alcance,
            id_pedido,
            descripcion=cuerpo.descripcion,
            archivo=cuerpo.archivo.recibido(),
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await consultar(id_pedido, alcance, session)


@router.get(PEDIDO + "/pliegos/{id_pliego}")
async def archivo_pliego(
    id_pedido: uuid.UUID, id_pliego: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        a = await servicio.archivo_pliego(session, alcance, id_pedido, id_pliego)
    except ERRORES as exc:
        raise _error(exc) from exc
    return responder_archivo(a.nombre, a.tipo, a.contenido)


@router.delete(PEDIDO + "/pliegos/{id_pliego}", status_code=204)
async def quitar_pliego(
    id_pedido: uuid.UUID, id_pliego: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.quitar_pliego(session, alcance, id_pedido, id_pliego)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


# --- Garantías ---------------------------------------------------------------------------------


class GarantiaIn(BaseModel):
    clase: str = Field(max_length=20)
    proveedor_id: uuid.UUID
    instrumento: str = Field(max_length=400)
    importe: str = Field(max_length=40)
    recibida_el: date
    vence_el: date | None = None


@router.post(PEDIDO + "/garantias", response_model=ContratacionOut, status_code=201)
async def recibir_garantia(
    id_pedido: uuid.UUID, cuerpo: GarantiaIn, alcance: AlcanceDep, session: SessionDep
) -> ContratacionOut:
    try:
        await servicio.recibir_garantia(
            session,
            alcance,
            id_pedido,
            clase=cuerpo.clase,
            id_proveedor=cuerpo.proveedor_id,
            instrumento=cuerpo.instrumento,
            importe=cuerpo.importe,
            recibida_el=cuerpo.recibida_el,
            vence_el=cuerpo.vence_el,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await consultar(id_pedido, alcance, session)


class DevolverIn(BaseModel):
    fecha: date


@router.post(PEDIDO + "/garantias/{id_garantia}/devolver", response_model=ContratacionOut)
async def devolver_garantia(
    id_pedido: uuid.UUID,
    id_garantia: uuid.UUID,
    cuerpo: DevolverIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> ContratacionOut:
    try:
        await servicio.devolver_garantia(
            session, alcance, id_pedido, id_garantia, fecha=cuerpo.fecha
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await consultar(id_pedido, alcance, session)


@router.delete(PEDIDO + "/garantias/{id_garantia}", status_code=204)
async def quitar_garantia(
    id_pedido: uuid.UUID, id_garantia: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        await servicio.quitar_garantia(session, alcance, id_pedido, id_garantia)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(status_code=204)
