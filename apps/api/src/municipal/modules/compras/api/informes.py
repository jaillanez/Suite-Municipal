"""API de los informes de compras (solo lectura)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, ConfigDict

from municipal.modules.compras.api.rutas import ERRORES, AlcanceDep, SessionDep, _error
from municipal.modules.compras.application import informes
from municipal.modules.compras.domain.informes import (
    ETIQUETA_CUMPLIMIENTO,
    Cumplimiento,
    Hito,
)
from municipal.modules.proveedores.domain.inscripcion import ETIQUETAS_ESTADO, EstadoInscripcion

router = APIRouter(prefix="/api/v1/compras", tags=["compras"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
OficinaQ = Annotated[str, Query(max_length=12)]


class _Salida(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CambioOut(BaseModel):
    presupuesto_id: uuid.UUID
    variacion_pct: Decimal
    alto: bool


class UltimoPrecioOut(BaseModel):
    item_id: uuid.UUID
    precio: Decimal
    fecha: date
    proveedor: str
    pedido_id: uuid.UUID
    pedido: str
    cambios: list[CambioOut]


class UltimosPreciosOut(BaseModel):
    aviso_suba_pct: int | None
    precios: list[UltimoPrecioOut]


@router.get("/pedidos/{id_pedido}/ultimos-precios", response_model=UltimosPreciosOut)
async def ultimos_precios(
    id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> UltimosPreciosOut:
    try:
        limite, precios = await informes.ultimos_precios(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc
    return UltimosPreciosOut(
        aviso_suba_pct=limite,
        precios=[
            UltimoPrecioOut(
                item_id=u.item_id,
                precio=u.precio,
                fecha=u.fecha,
                proveedor=u.proveedor,
                pedido_id=u.pedido_id,
                pedido=u.pedido,
                cambios=[
                    CambioOut(presupuesto_id=i, variacion_pct=v, alto=alto)
                    for i, v, alto in u.cambios
                ],
            )
            for u in precios
        ],
    )


class RenglonOut(_Salida):
    clave: str
    nombre: str
    compras: int
    ordenado: Decimal
    facturado: Decimal
    pagado: Decimal


class GastoOut(BaseModel):
    desde: date
    hasta: date
    total: RenglonOut
    por_proveedor: list[RenglonOut]
    por_rubro: list[RenglonOut]
    por_oficina: list[RenglonOut]
    por_mes: list[RenglonOut]


async def _gasto(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: date | None,
    hasta: date | None,
    filtros: informes.FiltrosGasto,
) -> informes.InformeGasto:
    try:
        return await informes.gasto(session, alcance, informes.periodo(desde, hasta), filtros)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.get("/informes/gasto", response_model=GastoOut)
async def gasto(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: date | None = None,
    hasta: date | None = None,
    oficina: OficinaQ = "",
    rubro: uuid.UUID | None = None,
    proveedor: uuid.UUID | None = None,
) -> GastoOut:
    g = await _gasto(
        alcance, session, desde, hasta, informes.FiltrosGasto(oficina, rubro, proveedor)
    )

    def renglones(rs: list[informes.Renglon]) -> list[RenglonOut]:
        return [RenglonOut.model_validate(r) for r in rs]

    return GastoOut(
        desde=g.periodo.desde,
        hasta=g.periodo.hasta,
        total=RenglonOut.model_validate(g.total),
        por_proveedor=renglones(g.por_proveedor),
        por_rubro=renglones(g.por_rubro),
        por_oficina=renglones(g.por_oficina),
        por_mes=renglones(g.por_mes),
    )


@router.get("/informes/gasto/excel")
async def gasto_en_excel(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: date | None = None,
    hasta: date | None = None,
    oficina: OficinaQ = "",
    rubro: uuid.UUID | None = None,
    proveedor: uuid.UUID | None = None,
) -> Response:
    """Lo mismo que la pantalla, con una hoja por agrupación y otra con el detalle."""
    g = await _gasto(
        alcance, session, desde, hasta, informes.FiltrosGasto(oficina, rubro, proveedor)
    )
    nombre, contenido = informes.gasto_en_excel(g)
    return Response(
        contenido,
        media_type=XLSX,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "Cache-Control": "no-store",
        },
    )


class DemoraOut(_Salida):
    cantidad: int
    promedio: Decimal
    maximo: int


class CasoOut(_Salida):
    pedido_id: uuid.UUID
    pedido: str
    dias: int


class PasoOut(_Salida):
    paso: Hito
    etiqueta: str
    oficina: str
    demora: DemoraOut | None
    peor: CasoOut | None
    esperando: int
    espera_mayor: CasoOut | None


class DemorasOut(BaseModel):
    desde: date
    hasta: date
    compras: int
    total: DemoraOut | None
    pasos: list[PasoOut]


@router.get("/informes/demoras", response_model=DemorasOut)
async def demoras(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: date | None = None,
    hasta: date | None = None,
    oficina: OficinaQ = "",
) -> DemorasOut:
    try:
        d = await informes.demoras(
            session, alcance, informes.periodo(desde, hasta), oficina=oficina
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return DemorasOut(
        desde=d.periodo.desde,
        hasta=d.periodo.hasta,
        compras=d.compras,
        total=DemoraOut.model_validate(d.total) if d.total else None,
        pasos=[PasoOut.model_validate(p) for p in d.pasos],
    )


class GanadaOut(_Salida):
    pedido_id: uuid.UUID
    pedido: str
    adjudicado_el: date
    oficina: str
    articulos: list[str]
    importe: Decimal
    orden: str | None
    limite: date | None
    completa_el: date | None
    cumplimiento: Cumplimiento | None
    atraso: int
    mensual: bool


class RechazoOut(_Salida):
    pedido_id: uuid.UUID
    pedido: str
    fecha: date
    remito: str
    articulo: str
    cantidad: Decimal
    unidad: str
    motivo: str


class CuentaOut(BaseModel):
    cumplimiento: Cumplimiento
    etiqueta: str
    cantidad: int


class FichaOut(BaseModel):
    id: uuid.UUID
    razon_social: str
    estado_etiqueta: str
    adjudicado: Decimal
    entregas: list[CuentaOut]
    ganadas: list[GanadaOut]
    rechazos: list[RechazoOut]


@router.get("/informes/proveedores/{id_proveedor}", response_model=FichaOut)
async def ficha_proveedor(
    id_proveedor: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> FichaOut:
    try:
        f = await informes.ficha_proveedor(session, alcance, id_proveedor)
    except ERRORES as exc:
        raise _error(exc) from exc
    return FichaOut(
        id=f.proveedor.id,
        razon_social=f.proveedor.razon_social,
        estado_etiqueta=ETIQUETAS_ESTADO[EstadoInscripcion(f.proveedor.estado)],
        adjudicado=f.adjudicado,
        entregas=[
            CuentaOut(
                cumplimiento=c,
                etiqueta=etiqueta,
                cantidad=sum(g.cumplimiento == c for g in f.ganadas),
            )
            for c, etiqueta in ETIQUETA_CUMPLIMIENTO.items()
        ],
        ganadas=[GanadaOut.model_validate(g) for g in f.ganadas],
        rechazos=[RechazoOut.model_validate(r) for r in f.rechazos],
    )
