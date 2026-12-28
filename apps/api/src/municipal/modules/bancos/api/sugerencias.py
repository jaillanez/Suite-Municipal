"""API de «Dame sugerencias»: qué falta para cerrar la conciliación. Solo lee."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel

from municipal.modules.bancos.api.armados import PropuestaOut, _partes
from municipal.modules.bancos.api.rutas import (
    ERRORES,
    AlcanceDep,
    MovimientoOut,
    SessionDep,
    _error,
    _movimiento,
)
from municipal.modules.bancos.application import sugerencias as s

router = APIRouter(prefix="/api/v1/bancos/conciliaciones/{id_extracto}", tags=["bancos"])


class DelBancoOut(BaseModel):
    id: uuid.UUID
    fecha: date
    concepto: str
    comprobante: str
    importe: Decimal


class GrupoOut(BaseModel):
    renglones: list[DelBancoOut]
    movimientos: list[MovimientoOut]
    diferencia: Decimal  # banco − libro
    mismo_nombre: bool  # el banco y el libro nombran a la misma persona o empresa


class IgualOut(BaseModel):
    movimiento: MovimientoOut
    otro: MovimientoOut
    en_banco: int  # depósitos de ese importe en el banco, cerca de esas fechas
    marcar: bool  # conviene marcarlo como cargado dos veces


class RestoOut(BaseModel):
    nombre: str
    buscar: str
    canal: bool
    entra: bool
    cantidad: int
    importe: Decimal


class PeriodoOut(BaseModel):
    id: uuid.UUID
    desde: date
    hasta: date


class SugerenciasOut(BaseModel):
    cuenta: str
    desde: date
    hasta: date
    cerrado: bool
    opera: bool
    listo: bool  # ya se puede cerrar
    sueltos: int
    neto_sueltos: Decimal
    diferencia: Decimal
    extracto_cuadra: bool
    abiertos_antes: list[PeriodoOut]
    armados: list[PropuestaOut]
    automatico: int  # renglones que «Conciliar automáticamente» resuelve, como mínimo
    grupos: list[GrupoOut]
    casi_iguales: list[GrupoOut]
    faltantes: list[GrupoOut]
    iguales: list[IgualOut]
    resto: list[RestoOut]
    # Saldos con los que empezaron el libro y el banco, si no coinciden.
    comienzo_libro: Decimal | None
    comienzo_banco: Decimal | None


def _grupos(lista: list[s.Grupo]) -> list[GrupoOut]:
    return [
        GrupoOut(
            renglones=[
                DelBancoOut(
                    id=r.id,
                    fecha=r.fecha,
                    concepto=r.concepto,
                    comprobante=r.comprobante,
                    importe=r.importe,
                )
                for r in g.renglones
            ],
            movimientos=[_movimiento(m) for m in g.movimientos],
            diferencia=g.diferencia,
            mismo_nombre=g.mismo_nombre,
        )
        for g in lista
    ]


@router.get("/sugerencias", response_model=SugerenciasOut)
async def ver(id_extracto: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> SugerenciasOut:
    try:
        x = await s.ver(session, alcance, id_extracto)
    except ERRORES as exc:
        raise _error(exc) from exc
    return SugerenciasOut(
        cuenta=x.cuenta,
        desde=x.extracto.desde,
        hasta=x.extracto.hasta,
        cerrado=x.extracto.cerrado,
        opera=x.opera,
        listo=x.listo,
        sueltos=x.sueltos,
        neto_sueltos=x.neto_sueltos,
        diferencia=x.resumen.diferencia,
        extracto_cuadra=x.resumen.extracto_cuadra,
        abiertos_antes=[
            PeriodoOut(id=e.id, desde=e.desde, hasta=e.hasta) for e in x.abiertos_antes
        ],
        armados=[
            PropuestaOut(
                cobro=_movimiento(p.cobro),
                canal=p.canal,
                partes=_partes(p.partes),
                diferencia=p.diferencia,
            )
            for p in x.armados
        ],
        automatico=x.automatico,
        grupos=_grupos(x.grupos),
        casi_iguales=_grupos(x.casi_iguales),
        faltantes=_grupos(x.faltantes),
        iguales=[
            IgualOut(
                movimiento=_movimiento(i.movimiento),
                otro=_movimiento(i.otro),
                en_banco=i.en_banco,
                marcar=i.marcar,
            )
            for i in x.iguales
        ],
        resto=[
            RestoOut(
                nombre=r.nombre,
                buscar=r.buscar,
                canal=r.canal,
                entra=r.entra,
                cantidad=r.cantidad,
                importe=r.importe,
            )
            for r in x.resto
        ],
        comienzo_libro=x.comienzo.libro if x.comienzo else None,
        comienzo_banco=x.comienzo.banco if x.comienzo else None,
    )
