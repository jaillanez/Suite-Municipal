"""API de la bandeja, el buscador y el seguimiento de compras (solo lectura)."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from municipal.modules.compras.api.rutas import ERRORES, AlcanceDep, SessionDep, _error
from municipal.modules.compras.application import servicio, tablero
from municipal.modules.compras.domain.reglas import ETIQUETA_ESTADO, EstadoPedido
from municipal.modules.compras.domain.tablero import ETIQUETA_GRUPO, Grupo
from municipal.modules.contabilidad.domain.clasificadores import formatear_codigo_partida
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.proveedores.application import rubros as rubros_proveedores

router = APIRouter(prefix="/api/v1/compras", tags=["compras"])


class GrupoOut(BaseModel):
    grupo: Grupo
    etiqueta: str
    cantidad: int


class FilaOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    expediente_id: uuid.UUID
    expediente: str
    asunto: str
    oficina_solicitante: str
    expediente_en: str
    en_pase_a: str | None
    rubro: str | None
    estado: EstadoPedido
    estado_etiqueta: str
    grupo: Grupo
    grupo_etiqueta: str
    paso: str
    paso_oficina: str | None
    te_toca: bool
    dias: int
    demorado: bool
    fecha_necesaria: date | None
    valor_estimado: Decimal | None
    adjudicado: Decimal | None
    pagado: Decimal
    proveedores: list[str]


class TableroOut(BaseModel):
    grupos: list[GrupoOut]
    te_toca: int
    demorados: int
    dias_parado: int | None
    total: int
    pagina: int
    paginas: int
    filas: list[FilaOut]


def _fila(f: tablero.Fila) -> FilaOut:
    p, e = f.pedido, f.expediente
    return FilaOut(
        id=p.id,
        numero=p.numero,
        anio=p.anio,
        fecha=p.fecha,
        expediente_id=e.id,
        expediente=identificacion(e.numero, e.letra, e.anio),
        asunto=e.asunto,
        oficina_solicitante=p.oficina_solicitante,
        expediente_en=e.oficina_actual,
        en_pase_a=f.en_pase_a,
        rubro=f.rubro,
        estado=EstadoPedido(p.estado),
        estado_etiqueta=ETIQUETA_ESTADO[EstadoPedido(p.estado)],
        grupo=f.grupo,
        grupo_etiqueta=ETIQUETA_GRUPO[f.grupo],
        paso=f.paso,
        paso_oficina=f.paso_oficina,
        te_toca=f.te_toca,
        dias=f.dias,
        demorado=f.demorado,
        fecha_necesaria=p.fecha_necesaria,
        valor_estimado=p.valor_estimado,
        adjudicado=f.adjudicado,
        pagado=f.pagado,
        proveedores=f.proveedores,
    )


@router.get("/tablero", response_model=TableroOut)
async def ver_tablero(
    alcance: AlcanceDep,
    session: SessionDep,
    ver: Annotated[str, Query(max_length=20)] = "",
    q: Annotated[str, Query(max_length=100)] = "",
    oficina: Annotated[str, Query(max_length=12)] = "",
    rubro: uuid.UUID | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    importe_desde: Annotated[str, Query(max_length=40)] = "",
    importe_hasta: Annotated[str, Query(max_length=40)] = "",
    pagina: Annotated[int, Query(ge=1, le=100_000)] = 1,
) -> TableroOut:
    try:
        t = await tablero.tablero(
            session,
            alcance,
            tablero.Filtros(q, oficina, rubro, desde, hasta, importe_desde, importe_hasta),
            ver=ver,
            pagina=pagina,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return TableroOut(
        grupos=[
            GrupoOut(grupo=r.grupo, etiqueta=ETIQUETA_GRUPO[r.grupo], cantidad=r.cantidad)
            for r in t.resumen
        ],
        te_toca=t.te_toca,
        demorados=t.demorados,
        dias_parado=t.dias_parado,
        total=t.total,
        pagina=t.pagina,
        paginas=t.paginas,
        filas=[_fila(f) for f in t.filas],
    )


class RubroOut(BaseModel):
    id: uuid.UUID
    nombre: str


@router.get("/rubros", response_model=list[RubroOut])
async def rubros(alcance: AlcanceDep, session: SessionDep) -> list[RubroOut]:
    """Rubros activos del registro de proveedores, para el pedido y el buscador."""
    if not alcance.participa:
        return []
    filas = await rubros_proveedores.listar(session, solo_activos=True)
    return [RubroOut(id=r.id, nombre=r.nombre) for r in filas]


class NecesidadOut(BaseModel):
    id: uuid.UUID
    anio: int
    sector: str
    descripcion: str
    costo_total: Decimal
    partida_codigo: str | None


@router.get("/necesidades", response_model=list[NecesidadOut])
async def necesidades(anio: int, alcance: AlcanceDep, session: SessionDep) -> list[NecesidadOut]:
    """Necesidades aprobadas que la persona puede elegir en un pedido (las de su sector)."""
    filas = await servicio.necesidades_disponibles(session, alcance.actor, anio)
    return [
        NecesidadOut(
            id=n.id,
            anio=n.anio,
            sector=n.sector_codigo,
            descripcion=n.descripcion,
            costo_total=n.costo_total,
            partida_codigo=n.partida_codigo,
        )
        for n in filas
    ]


class EtapaOut(BaseModel):
    clave: str
    nombre: str
    estado: str


class PartidaOut(BaseModel):
    codigo: str
    codigo_formateado: str
    descripcion: str
    credito_vigente: Decimal | None
    saldo: Decimal | None


class SeguimientoOut(BaseModel):
    fila: FilaOut
    etapas: list[EtapaOut]
    preventiva: Decimal | None
    facturado: Decimal
    ordenado: Decimal | None
    retenido: Decimal
    necesidad: NecesidadOut | None
    partida: PartidaOut | None


@router.get("/pedidos/{id_pedido}/seguimiento", response_model=SeguimientoOut)
async def ver_seguimiento(
    id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> SeguimientoOut:
    try:
        s = await tablero.seguimiento(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc
    n = s.necesidad
    return SeguimientoOut(
        fila=_fila(s.fila),
        etapas=[EtapaOut(clave=c, nombre=x, estado=e.value) for c, x, e in s.etapas],
        preventiva=s.preventiva,
        facturado=s.facturado,
        ordenado=s.ordenado,
        retenido=s.retenido,
        necesidad=NecesidadOut(
            id=n.id,
            anio=n.anio,
            sector=n.sector_codigo,
            descripcion=n.descripcion,
            costo_total=n.costo_total,
            partida_codigo=n.partida_codigo,
        )
        if n
        else None,
        partida=PartidaOut(
            codigo=s.partida.codigo,
            codigo_formateado=formatear_codigo_partida(s.partida.codigo),
            descripcion=s.partida.descripcion,
            credito_vigente=s.credito_vigente,
            saldo=s.saldo,
        )
        if s.partida
        else None,
    )
