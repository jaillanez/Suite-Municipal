"""API de la autorización del gasto (preventiva, factibilidad, intervención, dictamen y decreto) y
de lo que sigue: remito, facturas y compromiso de gastos.

Los permisos se controlan en `servicio`; acá solo se traducen sus errores. Los importes viajan
como texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.contabilidad.domain.clasificadores import formatear_codigo_partida
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.gasto.application import recepcion, servicio
from municipal.modules.gasto.application.servicio import NoExiste, Repetido, SinPermisoGasto
from municipal.modules.gasto.domain.orden_compra import (
    ETIQUETA_MODALIDAD,
    ETIQUETA_ORDEN,
    Modalidad,
)
from municipal.modules.gasto.domain.recepcion import ETIQUETA_ETAPA, Etapa, comprobante
from municipal.modules.gasto.domain.reglas import (
    ETIQUETA_PASO,
    ETIQUETA_RESULTADO,
    GastoInvalido,
    ResultadoIntervencion,
)
from municipal.modules.gasto.infrastructure.models import (
    FacturaModel,
    PreventivaModel,
    RemitoModel,
)
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.domain.tiempo import hoy_local
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/gasto", tags=["gasto"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoGasto, GastoInvalido, Repetido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoGasto):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


def _anio_actual() -> int:
    return hoy_local(get_settings().municipio_timezone).year


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    participa: bool
    anio: int
    oficina_contaduria: str
    oficina_hacienda: str
    oficina_auditoria: str
    oficina_legal: str
    oficina_intendencia: str
    oficina_suministro: str
    es_contaduria: bool
    es_auditoria: bool
    es_compras: bool
    configura: bool


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await servicio.acceso(session, alcance)
    c = a.config
    return AccesoOut(
        participa=alcance.participa,
        anio=_anio_actual(),
        oficina_contaduria=c.oficina_contaduria,
        oficina_hacienda=c.oficina_hacienda,
        oficina_auditoria=c.oficina_auditoria,
        oficina_legal=c.oficina_legal,
        oficina_intendencia=c.oficina_intendencia,
        oficina_suministro=c.oficina_suministro,
        es_contaduria=a.es_contaduria,
        es_auditoria=a.es_auditoria,
        es_compras=a.es_compras,
        configura=a.configura,
    )


class ConfiguracionIn(BaseModel):
    oficina_contaduria: str = Field(max_length=12)
    oficina_hacienda: str = Field(max_length=12)
    oficina_auditoria: str = Field(max_length=12)
    oficina_legal: str = Field(max_length=12)
    oficina_intendencia: str = Field(max_length=12)
    oficina_suministro: str = Field(max_length=12)


@router.put("/configuracion", response_model=AccesoOut)
async def configurar(
    cuerpo: ConfiguracionIn, alcance: AlcanceDep, session: SessionDep
) -> AccesoOut:
    try:
        await servicio.actualizar_configuracion(session, alcance, cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return await acceso(alcance, session)


class FormaOut(BaseModel):
    id: uuid.UUID
    nombre: str
    activa: bool


class FormaIn(BaseModel):
    nombre: str = Field(max_length=240)
    activa: bool = True


@router.get("/formas", response_model=list[FormaOut])
async def formas(_actor: ActorDep, session: SessionDep, activas: bool = False) -> list[FormaOut]:
    return [
        FormaOut(id=f.id, nombre=f.nombre, activa=f.activa)
        for f in await servicio.listar_formas(session, solo_activas=activas)
    ]


@router.post("/formas", response_model=FormaOut, status_code=201)
async def crear_forma(cuerpo: FormaIn, alcance: AlcanceDep, session: SessionDep) -> FormaOut:
    try:
        f = await servicio.crear_forma(session, alcance, nombre=cuerpo.nombre)
    except ERRORES as exc:
        raise _error(exc) from exc
    return FormaOut(id=f.id, nombre=f.nombre, activa=f.activa)


@router.put("/formas/{id_forma}", response_model=FormaOut)
async def actualizar_forma(
    id_forma: uuid.UUID, cuerpo: FormaIn, alcance: AlcanceDep, session: SessionDep
) -> FormaOut:
    try:
        f = await servicio.actualizar_forma(
            session, alcance, id_forma, nombre=cuerpo.nombre, activa=cuerpo.activa
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return FormaOut(id=f.id, nombre=f.nombre, activa=f.activa)


class NumeracionOut(BaseModel):
    anio: int
    preventiva: int  # próximo número
    intervencion: int
    compromiso: int
    orden_compra: int


class NumeracionIn(BaseModel):
    tipo: str = Field(max_length=20)
    anio: int
    proximo: int


@router.get("/numeracion", response_model=NumeracionOut)
async def numeracion(
    _actor: ActorDep, session: SessionDep, anio: int | None = None
) -> NumeracionOut:
    a = anio or _anio_actual()
    return NumeracionOut(
        anio=a,
        preventiva=await servicio.proximo_numero(session, "preventiva", a),
        intervencion=await servicio.proximo_numero(session, "intervencion", a),
        compromiso=await servicio.proximo_numero(session, "compromiso", a),
        orden_compra=await servicio.proximo_numero(session, "orden_compra", a),
    )


@router.put("/numeracion", response_model=NumeracionOut)
async def fijar_numeracion(
    cuerpo: NumeracionIn, alcance: AlcanceDep, session: SessionDep
) -> NumeracionOut:
    try:
        await servicio.fijar_proximo_numero(
            session, alcance, tipo=cuerpo.tipo, anio=cuerpo.anio, proximo=cuerpo.proximo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await numeracion(alcance.actor, session, cuerpo.anio)


# --- Saldos ------------------------------------------------------------------------------------


class SaldoOut(BaseModel):
    partida: str
    partida_formateada: str
    descripcion: str
    credito_vigente: Decimal
    afectado_previo: Decimal
    preventivas: Decimal
    saldo: Decimal


def _saldo(s: servicio.SaldoPartida) -> SaldoOut:
    return SaldoOut(
        partida=s.partida.codigo,
        partida_formateada=formatear_codigo_partida(s.partida.codigo),
        descripcion=s.partida.descripcion,
        credito_vigente=s.credito_vigente,
        afectado_previo=s.afectado_previo,
        preventivas=s.preventivas,
        saldo=s.saldo,
    )


@router.get("/saldos", response_model=list[SaldoOut])
async def saldos(
    alcance: AlcanceDep, session: SessionDep, anio: int | None = None
) -> list[SaldoOut]:
    try:
        filas = await servicio.saldos(session, alcance, anio=anio or _anio_actual())
    except ERRORES as exc:
        raise _error(exc) from exc
    return [_saldo(s) for s in filas]


class AfectadoIn(BaseModel):
    anio: int
    importe: str = Field(max_length=40)


@router.put("/saldos/{partida}/afectado", response_model=SaldoOut)
async def fijar_afectado(
    partida: str, cuerpo: AfectadoIn, alcance: AlcanceDep, session: SessionDep
) -> SaldoOut:
    try:
        s = await servicio.fijar_afectado_previo(
            session, alcance, partida=partida[:11], anio=cuerpo.anio, importe=cuerpo.importe
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _saldo(s)


# --- Estado del pedido -------------------------------------------------------------------------


class LineaOut(BaseModel):
    partida: str
    partida_formateada: str
    descripcion: str
    saldo_previo: Decimal
    importe: Decimal


class PreventivaOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    forma_contratacion: str
    importe: Decimal
    creada_por: str
    factibilidad_por: str | None
    factibilidad_en: datetime | None
    anulada: bool
    motivo_anulacion: str
    anulada_por: str | None
    lineas: list[LineaOut]


class IntervencionOut(BaseModel):
    numero: int
    anio: int
    fecha: date
    resultado: str
    resultado_etiqueta: str
    observaciones: str
    creada_por: str


class DictamenOut(BaseModel):
    fecha: date
    conforme: bool
    texto: str
    creado_por: str


class DecretoOut(BaseModel):
    numero: int
    anio: int
    fecha: date
    texto: str
    creado_por: str


class ProveedorOut(BaseModel):
    nombre: str
    total: Decimal


class AccionesOut(BaseModel):
    preventiva: bool
    anular: bool
    factibilidad: bool
    intervencion: bool
    dictamen: bool
    decreto: bool


class RemitoOut(BaseModel):
    id: uuid.UUID
    numero: str
    fecha: date
    observaciones: str
    creado_por: str
    anulado: bool
    motivo_anulacion: str
    anulado_por: str | None
    proveedor_nombre: str


class FacturaOut(BaseModel):
    id: uuid.UUID
    comprobante: str
    tipo: str
    punto_venta: int
    numero: int
    fecha: date
    importe: Decimal
    cae: str
    creada_por: str
    anulada: bool
    motivo_anulacion: str
    anulada_por: str | None
    proveedor_nombre: str


class LineaEntregaOut(BaseModel):
    linea_id: uuid.UUID
    cantidad: Decimal
    rechazada: Decimal
    motivo_rechazo: str


class EntregaOut(RemitoOut):
    vencimiento_id: uuid.UUID | None
    factura_id: uuid.UUID | None
    lineas: list[LineaEntregaOut]


class FacturaVigenteOut(FacturaOut):
    compromiso: str | None  # «3300/2026»


class RenglonOut(BaseModel):
    id: uuid.UUID
    orden: int
    descripcion: str
    unidad: str
    cantidad: Decimal
    precio_unitario: Decimal
    importe: Decimal
    recibida: Decimal
    rechazada: Decimal
    pendiente: Decimal
    facturada: Decimal
    importe_facturado: Decimal


class VencimientoOut(BaseModel):
    id: uuid.UUID
    numero: int
    fecha: date
    remito_id: uuid.UUID | None  # conformado


class OrdenCompraOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    importe: Decimal
    modalidad: str
    modalidad_etiqueta: str
    estado: str
    estado_etiqueta: str
    plazo_entrega: str
    entregar_antes: date | None
    lugar_entrega: str
    forma_pago: str
    observaciones: str
    motivo_cierre: str
    cerrada_por: str | None
    creada_por: str
    renglones: list[RenglonOut]
    vencimientos: list[VencimientoOut]
    entregas: list[EntregaOut]
    facturas: list[FacturaVigenteOut]


class OrdenAnuladaOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    proveedor_nombre: str
    motivo_anulacion: str
    anulada_por: str | None


class FilaProveedorOut(BaseModel):
    proveedor_id: uuid.UUID
    nombre: str
    total: Decimal
    # Para precargar la orden de compra: del presupuesto ganador y del pedido.
    plazo_entrega: str
    lugar_entrega: str
    forma_pago: str
    orden: OrdenCompraOut | None


class LineaCompromisoOut(BaseModel):
    proveedor_nombre: str
    importe: Decimal


class CompromisoOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    importe: Decimal
    creado_por: str
    lineas: list[LineaCompromisoOut]


class AccionesEjecucionOut(BaseModel):
    orden_compra: bool
    anular_orden_compra: bool
    cerrar_orden_compra: bool
    remito: bool
    anular_remito: bool
    factura: bool
    anular_factura: bool
    compromiso: bool


class EjecucionOut(BaseModel):
    etapa: str | None
    etapa_etiqueta: str | None
    proveedores: list[FilaProveedorOut]
    ordenes_anuladas: list[OrdenAnuladaOut]
    remitos_anulados: list[RemitoOut]
    facturas_anuladas: list[FacturaOut]
    compromisos: list[CompromisoOut]
    a_comprometer: Decimal  # lo facturado sin compromiso
    acciones: AccionesEjecucionOut


def _remito(r: RemitoModel) -> RemitoOut:
    return RemitoOut.model_validate(r, from_attributes=True)


def _factura(f: FacturaModel) -> FacturaOut:
    return FacturaOut(
        id=f.id,
        comprobante=comprobante(f.tipo, f.punto_venta, f.numero),
        tipo=f.tipo,
        punto_venta=f.punto_venta,
        numero=f.numero,
        fecha=f.fecha,
        importe=f.importe,
        cae=f.cae,
        creada_por=f.creada_por,
        anulada=f.anulada,
        motivo_anulacion=f.motivo_anulacion,
        anulada_por=f.anulada_por,
        proveedor_nombre=f.proveedor_nombre,
    )


def _orden_compra(x: recepcion.FilaOrden) -> OrdenCompraOut:
    o = x.modelo
    return OrdenCompraOut(
        id=o.id,
        numero=o.numero,
        anio=o.anio,
        fecha=o.fecha,
        importe=o.importe,
        modalidad=o.modalidad,
        modalidad_etiqueta=ETIQUETA_MODALIDAD[Modalidad(o.modalidad)],
        estado=x.estado.value,
        estado_etiqueta=ETIQUETA_ORDEN[x.estado],
        plazo_entrega=o.plazo_entrega,
        entregar_antes=o.entregar_antes,
        lugar_entrega=o.lugar_entrega,
        forma_pago=o.forma_pago,
        observaciones=o.observaciones,
        motivo_cierre=o.motivo_cierre,
        cerrada_por=o.cerrada_por,
        creada_por=o.creada_por,
        renglones=[
            RenglonOut(
                id=f.modelo.id,
                orden=f.renglon.orden,
                descripcion=f.renglon.descripcion,
                unidad=f.renglon.unidad,
                cantidad=f.renglon.cantidad,
                precio_unitario=f.renglon.precio,
                importe=f.renglon.importe,
                recibida=f.renglon.recibida,
                rechazada=f.rechazada,
                pendiente=f.renglon.pendiente,
                facturada=f.renglon.facturada,
                importe_facturado=f.renglon.importe_facturado,
            )
            for f in x.renglones
        ],
        vencimientos=[
            VencimientoOut(id=v.id, numero=v.numero, fecha=v.fecha, remito_id=r.id if r else None)
            for v, r in x.vencimientos
        ],
        entregas=[
            EntregaOut(
                **_remito(e.remito).model_dump(),
                vencimiento_id=e.remito.vencimiento_id,
                factura_id=e.remito.factura_id,
                lineas=[
                    LineaEntregaOut(
                        linea_id=lr.linea_id,
                        cantidad=lr.cantidad,
                        rechazada=lr.rechazada,
                        motivo_rechazo=lr.motivo_rechazo,
                    )
                    for lr in e.lineas
                ],
            )
            for e in x.entregas
        ],
        facturas=[
            FacturaVigenteOut(
                **_factura(f.factura).model_dump(),
                compromiso=f"{f.compromiso.numero}/{f.compromiso.anio}" if f.compromiso else None,
            )
            for f in x.facturas
        ],
    )


def _ejecucion(x: recepcion.Ejecucion) -> EjecucionOut:
    return EjecucionOut(
        etapa=x.etapa.value if x.etapa else None,
        etapa_etiqueta=ETIQUETA_ETAPA[x.etapa] if x.etapa else None,
        proveedores=[
            FilaProveedorOut(
                proveedor_id=f.adjudicado.proveedor_id,
                nombre=f.adjudicado.nombre,
                total=f.adjudicado.total,
                plazo_entrega=f.sugerido.plazo_entrega,
                lugar_entrega=f.sugerido.lugar_entrega,
                forma_pago=f.sugerido.forma_pago,
                orden=_orden_compra(f.orden) if f.orden else None,
            )
            for f in x.proveedores
        ],
        ordenes_anuladas=[
            OrdenAnuladaOut.model_validate(o, from_attributes=True) for o in x.ordenes_anuladas
        ],
        remitos_anulados=[_remito(r) for r in x.remitos_anulados],
        facturas_anuladas=[_factura(f) for f in x.facturas_anuladas],
        compromisos=[
            CompromisoOut(
                id=c.id,
                numero=c.numero,
                anio=c.anio,
                fecha=c.fecha,
                importe=c.importe,
                creado_por=c.creado_por,
                lineas=[
                    LineaCompromisoOut(
                        proveedor_nombre=linea.proveedor_nombre, importe=linea.importe
                    )
                    for linea in lineas
                ],
            )
            for c, lineas in x.compromisos
        ],
        a_comprometer=x.a_comprometer,
        acciones=AccionesEjecucionOut(
            **{k: getattr(x.acciones, k) for k in AccionesEjecucionOut.model_fields}
        ),
    )


class EstadoOut(BaseModel):
    pedido_id: uuid.UUID
    pedido: str
    expediente_id: uuid.UUID
    expediente: str
    asunto: str
    oficina_solicitante: str
    adjudicado: bool
    total_adjudicado: Decimal
    proveedores: list[ProveedorOut]
    paso: str
    paso_etiqueta: str
    preventiva: PreventivaOut | None
    anuladas: list[PreventivaOut]
    intervenciones: list[IntervencionOut]
    dictamenes: list[DictamenOut]
    decreto: DecretoOut | None
    acciones: AccionesOut
    ejecucion: EjecucionOut


def _preventiva(p: PreventivaModel, lineas: list[LineaOut]) -> PreventivaOut:
    return PreventivaOut(
        id=p.id,
        numero=p.numero,
        anio=p.anio,
        fecha=p.fecha,
        forma_contratacion=p.forma_contratacion,
        importe=p.importe,
        creada_por=p.creada_por,
        factibilidad_por=p.factibilidad_por,
        factibilidad_en=p.factibilidad_en,
        anulada=p.anulada,
        motivo_anulacion=p.motivo_anulacion,
        anulada_por=p.anulada_por,
        lineas=lineas,
    )


@router.get("/pedidos/{id_pedido}", response_model=EstadoOut)
async def estado(id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> EstadoOut:
    try:
        e = await servicio.estado(session, alcance, id_pedido)
        x = await recepcion.ejecucion(session, alcance, e)
    except ERRORES as exc:
        raise _error(exc) from exc
    exp = e.expediente
    return EstadoOut(
        pedido_id=e.pedido.id,
        pedido=f"{e.pedido.numero}/{e.pedido.anio}",
        expediente_id=exp.id,
        expediente=identificacion(exp.numero, exp.letra, exp.anio),
        asunto=exp.asunto,
        oficina_solicitante=e.pedido.oficina_solicitante,
        adjudicado=e.pedido.estado == "adjudicado",
        total_adjudicado=e.adjudicacion.total,
        proveedores=[
            ProveedorOut(nombre=t.nombre, total=t.total) for t in e.adjudicacion.por_proveedor
        ],
        paso=e.paso.value,
        paso_etiqueta=ETIQUETA_PASO[e.paso],
        preventiva=_preventiva(
            e.preventiva,
            [
                LineaOut(
                    partida=linea.partida_codigo,
                    partida_formateada=formatear_codigo_partida(linea.partida_codigo),
                    descripcion=partida.descripcion,
                    saldo_previo=linea.saldo_previo,
                    importe=linea.importe,
                )
                for linea, partida in e.lineas
            ],
        )
        if e.preventiva
        else None,
        anuladas=[_preventiva(p, []) for p in e.anuladas],
        intervenciones=[
            IntervencionOut(
                numero=i.numero,
                anio=i.anio,
                fecha=i.fecha,
                resultado=i.resultado,
                resultado_etiqueta=ETIQUETA_RESULTADO[ResultadoIntervencion(i.resultado)],
                observaciones=i.observaciones,
                creada_por=i.creada_por,
            )
            for i in e.intervenciones
        ],
        dictamenes=[
            DictamenOut(fecha=d.fecha, conforme=d.conforme, texto=d.texto, creado_por=d.creado_por)
            for d in e.dictamenes
        ],
        decreto=DecretoOut(
            numero=e.decreto.numero,
            anio=e.decreto.anio,
            fecha=e.decreto.fecha,
            texto=e.decreto.texto,
            creado_por=e.decreto.creado_por,
        )
        if e.decreto
        else None,
        acciones=AccionesOut(**{k: getattr(e.acciones, k) for k in AccionesOut.model_fields}),
        ejecucion=_ejecucion(x),
    )


class LineaIn(BaseModel):
    partida: str = Field(max_length=11)
    importe: str = Field(max_length=40)


class PreventivaIn(BaseModel):
    forma_id: uuid.UUID
    lineas: list[LineaIn] = Field(max_length=40)
    fojas: int


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


class FojasIn(BaseModel):
    fojas: int = 0


class IntervencionIn(BaseModel):
    resultado: str = Field(max_length=30)
    observaciones: str = Field(default="", max_length=8000)
    fojas: int


class DictamenIn(BaseModel):
    conforme: bool
    texto: str = Field(max_length=8000)
    fojas: int


class DecretoIn(BaseModel):
    numero: int
    fecha: date
    fojas: int


@router.post("/pedidos/{id_pedido}/preventiva", response_model=EstadoOut)
async def emitir_preventiva(
    id_pedido: uuid.UUID, cuerpo: PreventivaIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.emitir_preventiva(
            session,
            alcance,
            id_pedido,
            id_forma=cuerpo.forma_id,
            lineas=[(linea.partida, linea.importe) for linea in cuerpo.lineas],
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/anular", response_model=EstadoOut)
async def anular(
    id_pedido: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.anular_preventiva(session, alcance, id_pedido, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/factibilidad", response_model=EstadoOut)
async def factibilidad(
    id_pedido: uuid.UUID, cuerpo: FojasIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.dar_factibilidad(session, alcance, id_pedido, fojas=cuerpo.fojas)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/intervencion", response_model=EstadoOut)
async def intervencion(
    id_pedido: uuid.UUID, cuerpo: IntervencionIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.intervenir(
            session,
            alcance,
            id_pedido,
            resultado=cuerpo.resultado,
            observaciones=cuerpo.observaciones,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/dictamen", response_model=EstadoOut)
async def dictamen(
    id_pedido: uuid.UUID, cuerpo: DictamenIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.dictaminar(
            session,
            alcance,
            id_pedido,
            conforme=cuerpo.conforme,
            texto_dictamen=cuerpo.texto,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/decreto", response_model=EstadoOut)
async def decreto(
    id_pedido: uuid.UUID, cuerpo: DecretoIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await servicio.registrar_decreto(
            session,
            alcance,
            id_pedido,
            numero=cuerpo.numero,
            fecha=cuerpo.fecha,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


class OrdenCompraIn(BaseModel):
    proveedor_id: uuid.UUID
    modalidad: str = Field(default="entrega", max_length=10)
    meses: int | None = None  # servicio mensual
    primer_vencimiento: date | None = None
    plazo_entrega: str = Field(default="", max_length=1000)
    entregar_antes: date | None = None  # solo por entregas; permite medir si cumplió
    lugar_entrega: str = Field(default="", max_length=1000)
    forma_pago: str = Field(default="", max_length=1000)
    observaciones: str = Field(default="", max_length=4000)
    fojas: int


class CierreIn(BaseModel):
    cerrar: bool  # False: se vuelve a esperar lo que falta
    motivo: str = Field(max_length=2000)


@router.post("/pedidos/{id_pedido}/ordenes-compra", response_model=EstadoOut)
async def orden_compra(
    id_pedido: uuid.UUID, cuerpo: OrdenCompraIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await recepcion.emitir_orden_compra(
            session,
            alcance,
            id_pedido,
            id_proveedor=cuerpo.proveedor_id,
            modalidad=cuerpo.modalidad,
            meses=cuerpo.meses,
            primer_vencimiento=cuerpo.primer_vencimiento,
            plazo_entrega=cuerpo.plazo_entrega,
            entregar_antes=cuerpo.entregar_antes,
            lugar_entrega=cuerpo.lugar_entrega,
            forma_pago=cuerpo.forma_pago,
            observaciones=cuerpo.observaciones,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.get("/pedidos/{id_pedido}/ordenes-compra/{id_orden}/pdf")
async def orden_compra_pdf(
    id_pedido: uuid.UUID, id_orden: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    try:
        nombre, contenido = await recepcion.orden_compra_pdf(session, alcance, id_pedido, id_orden)
    except ERRORES as exc:
        raise _error(exc) from exc
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/pedidos/{id_pedido}/ordenes-compra/{id_orden}/anular", response_model=EstadoOut)
async def anular_orden_compra(
    id_pedido: uuid.UUID,
    id_orden: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> EstadoOut:
    try:
        await recepcion.anular_orden_compra(
            session, alcance, id_pedido, id_orden=id_orden, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/ordenes-compra/{id_orden}/cierre", response_model=EstadoOut)
async def cerrar_orden_compra(
    id_pedido: uuid.UUID,
    id_orden: uuid.UUID,
    cuerpo: CierreIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> EstadoOut:
    try:
        await recepcion.cerrar_orden_compra(
            session,
            alcance,
            id_pedido,
            id_orden=id_orden,
            cerrar=cuerpo.cerrar,
            motivo=cuerpo.motivo,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


class LineaRemitoIn(BaseModel):
    linea_id: uuid.UUID
    cantidad: str = Field(default="0", max_length=30)
    rechazada: str = Field(default="0", max_length=30)
    motivo_rechazo: str = Field(default="", max_length=1000)


class RemitoIn(BaseModel):
    orden_id: uuid.UUID
    numero: str = Field(default="", max_length=60)
    fecha: date
    lineas: list[LineaRemitoIn] = Field(default_factory=list, max_length=500)
    vencimiento_id: uuid.UUID | None = None  # servicio mensual: qué mes se conforma
    observaciones: str = Field(default="", max_length=4000)
    fojas: int


class LineaFacturaIn(BaseModel):
    linea_id: uuid.UUID
    cantidad: str = Field(max_length=30)
    precio: str = Field(max_length=40)


class FacturaIn(BaseModel):
    orden_id: uuid.UUID
    remitos: list[uuid.UUID] = Field(max_length=100)
    lineas: list[LineaFacturaIn] = Field(max_length=500)
    tipo: str = Field(max_length=2)
    punto_venta: int
    numero: int
    fecha: date
    importe: str = Field(max_length=40)
    cae: str = Field(default="", max_length=30)
    fojas: int


@router.post("/pedidos/{id_pedido}/remitos", response_model=EstadoOut)
async def remito(
    id_pedido: uuid.UUID, cuerpo: RemitoIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await recepcion.registrar_remito(
            session,
            alcance,
            id_pedido,
            id_orden=cuerpo.orden_id,
            numero=cuerpo.numero,
            fecha=cuerpo.fecha,
            lineas={x.linea_id: (x.cantidad, x.rechazada, x.motivo_rechazo) for x in cuerpo.lineas},
            id_vencimiento=cuerpo.vencimiento_id,
            observaciones=cuerpo.observaciones,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/remitos/{id_remito}/anular", response_model=EstadoOut)
async def anular_remito(
    id_pedido: uuid.UUID,
    id_remito: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> EstadoOut:
    try:
        await recepcion.anular_remito(
            session, alcance, id_pedido, id_remito=id_remito, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/facturas", response_model=EstadoOut)
async def factura(
    id_pedido: uuid.UUID, cuerpo: FacturaIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await recepcion.registrar_factura(
            session,
            alcance,
            id_pedido,
            id_orden=cuerpo.orden_id,
            remitos=cuerpo.remitos,
            lineas={x.linea_id: (x.cantidad, x.precio) for x in cuerpo.lineas},
            tipo=cuerpo.tipo,
            punto_venta=cuerpo.punto_venta,
            numero=cuerpo.numero,
            fecha=cuerpo.fecha,
            importe=cuerpo.importe,
            cae=cuerpo.cae,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/facturas/{id_factura}/anular", response_model=EstadoOut)
async def anular_factura(
    id_pedido: uuid.UUID,
    id_factura: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> EstadoOut:
    try:
        await recepcion.anular_factura(
            session, alcance, id_pedido, id_factura=id_factura, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/compromiso", response_model=EstadoOut)
async def compromiso(
    id_pedido: uuid.UUID, cuerpo: FojasIn, alcance: AlcanceDep, session: SessionDep
) -> EstadoOut:
    try:
        await recepcion.emitir_compromiso(session, alcance, id_pedido, fojas=cuerpo.fojas)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await estado(id_pedido, alcance, session)


# --- Listado -----------------------------------------------------------------------------------


class FilaOut(BaseModel):
    pedido_id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    expediente: str
    asunto: str
    importe: Decimal
    anulada: bool
    paso: str
    paso_etiqueta: str
    etapa: str | None


@router.get("/preventivas", response_model=list[FilaOut])
async def preventivas(
    alcance: AlcanceDep, session: SessionDep, anio: Annotated[int | None, Query()] = None
) -> list[FilaOut]:
    try:
        filas = await servicio.listar_preventivas(session, alcance, anio=anio or _anio_actual())
    except ERRORES as exc:
        raise _error(exc) from exc
    etapas: dict[uuid.UUID, Etapa] = {}
    for f in filas:
        if f.paso.value == "autorizado" and not f.preventiva.anulada:
            etapas[f.preventiva.id] = await recepcion.etapa_de(session, f.preventiva)
    return [
        FilaOut(
            pedido_id=f.preventiva.pedido_id,
            numero=f.preventiva.numero,
            anio=f.preventiva.anio,
            fecha=f.preventiva.fecha,
            expediente=identificacion(f.expediente.numero, f.expediente.letra, f.expediente.anio),
            asunto=f.expediente.asunto,
            importe=f.preventiva.importe,
            anulada=f.preventiva.anulada,
            paso=f.paso.value,
            paso_etiqueta="Anulada"
            if f.preventiva.anulada
            else ETIQUETA_ETAPA[etapas[f.preventiva.id]]
            if f.preventiva.id in etapas
            else ETIQUETA_PASO[f.paso],
            etapa=etapas[f.preventiva.id].value if f.preventiva.id in etapas else None,
        )
        for f in filas
    ]
