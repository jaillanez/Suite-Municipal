"""API de los cobros armados con varios depósitos y de los cobros cargados dos veces."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from municipal.modules.bancos.api.rutas import (
    ERRORES,
    AlcanceDep,
    MovimientoOut,
    SessionDep,
    _error,
    _movimiento,
)
from municipal.modules.bancos.application import armados as a
from municipal.modules.bancos.application import conciliacion
from municipal.modules.bancos.application import planilla_conciliacion as planilla

router = APIRouter(prefix="/api/v1/bancos/conciliaciones/{id_extracto}", tags=["bancos"])


class ParteOut(BaseModel):
    id: uuid.UUID
    fecha: date
    comprobante: str
    importe: Decimal
    # Período de la conciliación donde está el depósito; vacío si es anterior al libro.
    desde: date | None
    hasta: date | None


class PropuestaOut(BaseModel):
    cobro: MovimientoOut
    canal: str
    partes: list[ParteOut]
    diferencia: Decimal  # libro − banco


class ApartadoOut(BaseModel):
    grupo_id: uuid.UUID
    especie: str
    canal: str
    movimientos: list[MovimientoOut]
    partes: list[ParteOut]
    nota: str
    automatico: bool
    conciliado_por: str
    deshacible: bool
    revisado: bool


class RepetidoOut(BaseModel):
    movimiento_id: uuid.UUID
    otro: MovimientoOut
    canal: bool


class ArmadosOut(BaseModel):
    propuestas: list[PropuestaOut]
    apartados: list[ApartadoOut]
    repetidos: list[RepetidoOut]
    pide_anterior: bool
    depositos_anteriores: int
    antes_del_libro: Decimal | None
    opera: bool


def _partes(lista: list[a.Parte]) -> list[ParteOut]:
    return [
        ParteOut(
            id=p.id,
            fecha=p.fecha,
            comprobante=p.comprobante,
            importe=p.importe,
            desde=p.periodo[0] if p.periodo else None,
            hasta=p.periodo[1] if p.periodo else None,
        )
        for p in lista
    ]


@router.get("/armados", response_model=ArmadosOut)
async def ver(id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> ArmadosOut:
    try:
        x = await a.ver(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return ArmadosOut(
        propuestas=[
            PropuestaOut(
                cobro=_movimiento(p.cobro),
                canal=p.canal,
                partes=_partes(p.partes),
                diferencia=p.diferencia,
            )
            for p in x.propuestas
        ],
        apartados=[
            ApartadoOut(
                grupo_id=g.grupo.id,
                especie=g.grupo.especie or "",
                canal=g.canal,
                movimientos=[_movimiento(m, conciliado=True) for m in g.movimientos],
                partes=_partes(g.partes),
                nota=g.grupo.nota,
                automatico=g.grupo.automatico,
                conciliado_por=g.grupo.conciliado_por,
                deshacible=g.deshacible,
                revisado=g.revisado,
            )
            for g in x.apartados
        ],
        repetidos=[
            RepetidoOut(movimiento_id=r.movimiento_id, otro=_movimiento(r.otro), canal=r.canal)
            for r in x.repetidos
        ],
        pide_anterior=x.pide_anterior,
        depositos_anteriores=x.depositos_anteriores,
        antes_del_libro=x.antes_del_libro,
        opera=x.opera,
    )


class CobrosIn(BaseModel):
    cobros: list[uuid.UUID] = Field(max_length=500)


class ConciliadosOut(BaseModel):
    cantidad: int


@router.post("/armados", response_model=ConciliadosOut)
async def conciliar(
    id_extracto: uuid.UUID, cuerpo: CobrosIn, alcance: AlcanceDep, session: SessionDep
) -> ConciliadosOut:
    try:
        n = await a.conciliar(session, alcance, id_extracto, cuerpo.cobros)
    except ERRORES as exc:
        raise _error(exc) from exc
    return ConciliadosOut(cantidad=n)


class AnterioresIn(BaseModel):
    pdf: str = Field(max_length=14_000_000)


class AnterioresOut(BaseModel):
    nuevos: int
    repetidos: int


@router.post("/depositos-anteriores", response_model=AnterioresOut)
async def anteriores(
    id_extracto: uuid.UUID, cuerpo: AnterioresIn, alcance: AlcanceDep, session: SessionDep
) -> AnterioresOut:
    """El extracto anterior al comienzo del libro: solo se toman los depósitos que hacen falta."""
    try:
        nuevos, repetidos = await a.cargar_anteriores(session, alcance, id_extracto, pdf=cuerpo.pdf)
    except ERRORES as exc:
        raise _error(exc) from exc
    return AnterioresOut(nuevos=nuevos, repetidos=repetidos)


class RepetidoIn(BaseModel):
    movimiento: uuid.UUID
    nota: str = Field(default="", max_length=400)


@router.post("/repetidos", status_code=204)
async def repetido(
    id_extracto: uuid.UUID, cuerpo: RepetidoIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    try:
        await a.marcar_repetido(session, alcance, id_extracto, cuerpo.movimiento, cuerpo.nota)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/apartados/{id_grupo}/deshacer", status_code=204)
async def deshacer(
    id_extracto: uuid.UUID, id_grupo: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> None:
    """Una anulación, un cobro armado (en todos sus períodos) o un cobro repetido."""
    try:
        await conciliacion.deshacer_especie(session, alcance, id_extracto, id_grupo)
    except ERRORES as exc:
        raise _error(exc) from exc


# --- Planilla de Excel armada por Tesorería ------------------------------------------------------


class PlanillaIn(BaseModel):
    xlsx: str = Field(max_length=1_400_000)  # hasta 1 MB


class CorregidoOut(BaseModel):
    fecha: date
    planilla: Decimal
    banco: Decimal


class PropuestoOut(PropuestaOut):
    es_comision: bool  # la diferencia es la comisión que descontó la empresa
    corregidos: list[CorregidoOut]  # importes que en el banco difieren en centavos


class PlanillaOut(BaseModel):
    propuestos: list[PropuestoOut]
    ya_conciliados: int
    avisos: list[str]


@router.post("/planilla", response_model=PlanillaOut)
async def revisar_planilla(
    id_extracto: uuid.UUID, cuerpo: PlanillaIn, alcance: AlcanceDep, session: SessionDep
) -> PlanillaOut:
    """Lee la planilla y dice qué se puede conciliar. No guarda nada."""
    try:
        x = await planilla.revisar(session, alcance, id_extracto, xlsx=cuerpo.xlsx)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PlanillaOut(
        propuestos=[
            PropuestoOut(
                cobro=_movimiento(p.propuesta.cobro),
                canal=p.propuesta.canal,
                partes=_partes(p.propuesta.partes),
                diferencia=p.propuesta.diferencia,
                es_comision=p.es_comision,
                corregidos=[
                    CorregidoOut(fecha=c.fecha, planilla=c.planilla, banco=c.banco)
                    for c in p.corregidos
                ],
            )
            for p in x.propuestos
        ],
        ya_conciliados=x.ya_conciliados,
        avisos=x.avisos,
    )


class PlanillaConciliarIn(PlanillaIn):
    cobros: list[uuid.UUID] = Field(max_length=500)


@router.post("/planilla/conciliar", response_model=ConciliadosOut)
async def conciliar_planilla(
    id_extracto: uuid.UUID, cuerpo: PlanillaConciliarIn, alcance: AlcanceDep, session: SessionDep
) -> ConciliadosOut:
    try:
        n = await planilla.conciliar(
            session, alcance, id_extracto, xlsx=cuerpo.xlsx, cobros=cuerpo.cobros
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return ConciliadosOut(cantidad=n)
