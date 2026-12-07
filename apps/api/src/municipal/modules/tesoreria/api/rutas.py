"""API de Tesorería: orden de pago, intervención concomitante, pago con retenciones y recibo;
listados, documentos para imprimir y configuración.

Los permisos se controlan en `servicio` y `ajustes`; acá solo se traducen sus errores. Los
importes viajan como texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.reglas import identificacion
from municipal.modules.gasto.domain.recepcion import comprobante
from municipal.modules.gasto.domain.reglas import ETIQUETA_RESULTADO, ResultadoIntervencion
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.identidad.domain.actor import Permiso
from municipal.modules.tesoreria.application import ajustes, servicio
from municipal.modules.tesoreria.application import retenciones as ret
from municipal.modules.tesoreria.application.servicio import (
    NoExiste,
    Repetido,
    SinPermisoTesoreria,
)
from municipal.modules.tesoreria.domain.reglas import (
    ETIQUETA_BASE,
    ETIQUETA_ETAPA,
    ETIQUETA_MEDIO,
    BaseCalculo,
    Medio,
    TesoreriaInvalida,
    formatear_cuit,
    numero_certificado,
    texto_periodo,
)
from municipal.modules.tesoreria.infrastructure.models import (
    CuentaModel,
    PagoModel,
    RetencionModel,
    VersionRetencionModel,
)
from municipal.shared.domain.tiempo import hoy_local
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/tesoreria", tags=["tesoreria"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoTesoreria, TesoreriaInvalida, Repetido)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoTesoreria):
        return HTTPException(403, str(exc))
    if isinstance(exc, Repetido):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


def _hoy() -> date:
    return hoy_local(get_settings().municipio_timezone)


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    participa: bool
    anio: int
    hoy: date
    oficina_tesoreria: str
    oficina_contaduria: str
    oficina_auditoria: str
    es_contaduria: bool
    es_auditoria: bool
    es_tesoreria: bool
    administra: bool
    ve_retenciones: bool
    configura: bool
    cuit_agente: str
    inscripcion_agente: str


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await servicio.acceso(session, alcance)
    hoy = _hoy()
    return AccesoOut(
        participa=alcance.participa,
        anio=hoy.year,
        hoy=hoy,
        oficina_tesoreria=a.config.oficina_tesoreria,
        oficina_contaduria=a.oficina_contaduria,
        oficina_auditoria=a.oficina_auditoria,
        es_contaduria=a.es_contaduria,
        es_auditoria=a.es_auditoria,
        es_tesoreria=a.es_tesoreria,
        administra=a.administra,
        ve_retenciones=a.ve_retenciones,
        configura=a.configura,
        # Solo quien administra ve el CUIT del agente.
        cuit_agente=a.config.cuit_agente if a.administra else "",
        inscripcion_agente=a.config.inscripcion_agente,
    )


class ConfiguracionIn(BaseModel):
    oficina_tesoreria: str = Field(max_length=12)
    cuit_agente: str = Field(default="", max_length=20)
    inscripcion_agente: str = Field(default="", max_length=80)


@router.put("/configuracion", response_model=AccesoOut)
async def configurar(
    cuerpo: ConfiguracionIn, alcance: AlcanceDep, session: SessionDep
) -> AccesoOut:
    try:
        await ajustes.actualizar_configuracion(
            session,
            alcance,
            oficina_tesoreria=cuerpo.oficina_tesoreria,
            cuit_agente=cuerpo.cuit_agente,
            inscripcion_agente=cuerpo.inscripcion_agente,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await acceso(alcance, session)


class CuentaOut(BaseModel):
    id: uuid.UUID
    banco: str
    numero: str
    denominacion: str
    activa: bool


class CuentaIn(BaseModel):
    banco: str = Field(max_length=160)
    numero: str = Field(max_length=80)
    denominacion: str = Field(default="", max_length=240)
    activa: bool = True


def _cuenta(c: CuentaModel) -> CuentaOut:
    return CuentaOut(
        id=c.id, banco=c.banco, numero=c.numero, denominacion=c.denominacion, activa=c.activa
    )


@router.get("/cuentas", response_model=list[CuentaOut])
async def cuentas(alcance: AlcanceDep, session: SessionDep) -> list[CuentaOut]:
    if not alcance.participa and not alcance.actor.puede(Permiso.CONFIGURAR):
        raise HTTPException(403, expedientes.SIN_ACCESO)
    return [_cuenta(c) for c in await ajustes.listar_cuentas(session)]


@router.post("/cuentas", response_model=CuentaOut, status_code=201)
async def crear_cuenta(cuerpo: CuentaIn, alcance: AlcanceDep, session: SessionDep) -> CuentaOut:
    try:
        c = await ajustes.guardar_cuenta(session, alcance, None, **cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return _cuenta(c)


@router.put("/cuentas/{id_cuenta}", response_model=CuentaOut)
async def actualizar_cuenta(
    id_cuenta: uuid.UUID, cuerpo: CuentaIn, alcance: AlcanceDep, session: SessionDep
) -> CuentaOut:
    try:
        c = await ajustes.guardar_cuenta(session, alcance, id_cuenta, **cuerpo.model_dump())
    except ERRORES as exc:
        raise _error(exc) from exc
    return _cuenta(c)


class VersionOut(BaseModel):
    id: uuid.UUID
    desde: date
    hasta: date | None
    alicuota: Decimal
    minimo_mensual: Decimal
    base: str
    base_etiqueta: str
    norma: str
    observaciones: str
    creada_por: str
    creada_en: datetime
    actualizada_por: str
    actualizada_en: datetime
    usos: int  # retenciones practicadas con esta versión
    primer_pago: date | None
    ultimo_pago: date | None


class TipoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    organismo: str
    activa: bool
    vigente: VersionOut | None  # la de hoy
    versiones: list[VersionOut]  # de la más nueva a la más vieja


class VersionIn(BaseModel):
    desde: date
    hasta: date | None = None
    alicuota: str = Field(max_length=20)
    minimo_mensual: str = Field(default="0", max_length=40)
    base: str = Field(default=BaseCalculo.TOTAL.value, max_length=12)
    norma: str = Field(default="", max_length=400)
    observaciones: str = Field(default="", max_length=1000)

    def datos(self) -> ret.DatosVersion:
        return ret.DatosVersion(**self.model_dump())


class TipoNuevoIn(BaseModel):
    nombre: str = Field(max_length=240)
    organismo: str = Field(max_length=240)
    version: VersionIn


class TipoIn(BaseModel):
    nombre: str = Field(max_length=240)
    organismo: str = Field(max_length=240)
    activa: bool = True


def _version(vu: ret.VersionConUso) -> VersionOut:
    v = vu.version
    return VersionOut(
        id=v.id,
        desde=v.desde,
        hasta=v.hasta,
        alicuota=v.alicuota,
        minimo_mensual=v.minimo_mensual,
        base=v.base,
        base_etiqueta=ETIQUETA_BASE[BaseCalculo(v.base)],
        norma=v.norma,
        observaciones=v.observaciones,
        creada_por=v.creada_por,
        creada_en=v.creada_en,
        actualizada_por=v.actualizada_por,
        actualizada_en=v.actualizada_en,
        usos=vu.uso.cantidad,
        primer_pago=vu.uso.primer_pago,
        ultimo_pago=vu.uso.ultimo_pago,
    )


def _tipo(t: ret.TipoConVersiones) -> TipoOut:
    hoy = _hoy()
    vigente = next(
        (
            vu
            for vu in t.versiones
            if vu.version.desde <= hoy and (vu.version.hasta is None or hoy <= vu.version.hasta)
        ),
        None,
    )
    return TipoOut(
        id=t.tipo.id,
        nombre=t.tipo.nombre,
        organismo=t.tipo.organismo,
        activa=t.tipo.activa,
        vigente=_version(vigente) if vigente else None,
        versiones=[_version(vu) for vu in t.versiones],
    )


@router.get("/retenciones/tipos", response_model=list[TipoOut])
async def tipos(alcance: AlcanceDep, session: SessionDep) -> list[TipoOut]:
    try:
        return [_tipo(t) for t in await ret.listar(session, alcance)]
    except ERRORES as exc:
        raise _error(exc) from exc


@router.get("/retenciones/tipos/{id_tipo}", response_model=TipoOut)
async def tipo(id_tipo: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> TipoOut:
    try:
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/retenciones/tipos", response_model=TipoOut, status_code=201)
async def crear_tipo(cuerpo: TipoNuevoIn, alcance: AlcanceDep, session: SessionDep) -> TipoOut:
    try:
        t = await ret.crear(
            session,
            alcance,
            nombre=cuerpo.nombre,
            organismo=cuerpo.organismo,
            version=cuerpo.version.datos(),
        )
        return _tipo(await ret.detalle(session, alcance, t.id))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/retenciones/tipos/{id_tipo}", response_model=TipoOut)
async def actualizar_tipo(
    id_tipo: uuid.UUID, cuerpo: TipoIn, alcance: AlcanceDep, session: SessionDep
) -> TipoOut:
    try:
        await ret.modificar(session, alcance, id_tipo, **cuerpo.model_dump())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/retenciones/tipos/{id_tipo}/versiones", response_model=TipoOut, status_code=201)
async def agregar_version(
    id_tipo: uuid.UUID, cuerpo: VersionIn, alcance: AlcanceDep, session: SessionDep
) -> TipoOut:
    try:
        await ret.agregar_version(session, alcance, id_tipo, cuerpo.datos())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/retenciones/tipos/{id_tipo}/versiones/{id_version}", response_model=TipoOut)
async def modificar_version(
    id_tipo: uuid.UUID,
    id_version: uuid.UUID,
    cuerpo: VersionIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> TipoOut:
    try:
        await ret.modificar_version(session, alcance, id_tipo, id_version, cuerpo.datos())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.delete("/retenciones/tipos/{id_tipo}/versiones/{id_version}", response_model=TipoOut)
async def borrar_version(
    id_tipo: uuid.UUID, id_version: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> TipoOut:
    try:
        await ret.borrar_version(session, alcance, id_tipo, id_version)
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


class CambioOut(BaseModel):
    ocurrido_en: datetime
    quien: str
    accion: str
    anterior: dict[str, str | None]
    nueva: dict[str, str | None]
    motivo: str


def _texto(v: object) -> str | None:
    return None if v is None else str(v)


@router.get("/retenciones/tipos/{id_tipo}/historial", response_model=list[CambioOut])
async def historial(
    id_tipo: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> list[CambioOut]:
    try:
        cambios = await ret.historial(session, alcance, id_tipo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        CambioOut(
            ocurrido_en=c.ocurrido_en,
            quien=c.quien,
            accion=c.accion,
            anterior={k: _texto(v) for k, v in (c.datos.get("anterior") or {}).items()},
            nueva={k: _texto(v) for k, v in (c.datos.get("nueva") or {}).items()},
            motivo=str(c.datos.get("motivo") or ""),
        )
        for c in cambios
    ]


class NumeracionOut(BaseModel):
    anio: int
    orden_pago: int  # próximo número
    certificado: int


class NumeracionIn(BaseModel):
    tipo: str = Field(max_length=20)
    anio: int
    proximo: int


@router.get("/numeracion", response_model=NumeracionOut)
async def numeracion(
    _actor: ActorDep, session: SessionDep, anio: int | None = None
) -> NumeracionOut:
    a = anio or _hoy().year
    return NumeracionOut(
        anio=a,
        orden_pago=await servicio.proximo_numero(session, "orden_pago", a),
        certificado=await servicio.proximo_numero(session, "certificado", a),
    )


@router.put("/numeracion", response_model=NumeracionOut)
async def fijar_numeracion(
    cuerpo: NumeracionIn, alcance: AlcanceDep, session: SessionDep
) -> NumeracionOut:
    try:
        await ajustes.fijar_proximo_numero(
            session, alcance, tipo=cuerpo.tipo, anio=cuerpo.anio, proximo=cuerpo.proximo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await numeracion(alcance.actor, session, cuerpo.anio)


# --- Circuito de un pedido ---------------------------------------------------------------------


class RetencionOut(BaseModel):
    id: uuid.UUID
    tipo_nombre: str
    organismo: str
    alicuota: Decimal
    base_calculo: str
    base_calculo_etiqueta: str
    base: Decimal
    calculado: Decimal
    importe: Decimal
    motivo_ajuste: str
    certificado: str | None


class PagoOut(BaseModel):
    id: uuid.UUID
    fecha: date
    medio: str
    medio_etiqueta: str
    cuenta: str
    comprobante: str
    importe: Decimal
    retenciones: Decimal
    neto: Decimal
    recibo_numero: str
    recibo_fecha: date | None
    creado_por: str
    anulado: bool
    motivo_anulacion: str
    anulado_por: str | None
    proveedor_nombre: str
    detalle_retenciones: list[RetencionOut]


class SugeridaOut(BaseModel):
    tipo_id: uuid.UUID
    nombre: str
    organismo: str
    version_id: uuid.UUID
    vigencia_desde: date
    vigencia_hasta: date | None
    norma: str
    alicuota: Decimal
    minimo_mensual: Decimal
    base_calculo: str
    base_calculo_etiqueta: str
    base: Decimal
    acumulado_previo: Decimal
    importe: Decimal


class CalculoOut(BaseModel):
    """Retenciones de un pago a una fecha, con la versión vigente de cada una."""

    fecha: date
    sugeridas: list[SugeridaOut]
    sin_vigencia: list[str]  # retenciones activas sin versión vigente a esa fecha
    pide_sin_iva: bool
    importe_sin_iva: Decimal | None


def _calculo(c: servicio.Calculo) -> CalculoOut:
    return CalculoOut(
        fecha=c.fecha,
        sugeridas=[
            SugeridaOut(
                tipo_id=s.tipo.id,
                nombre=s.tipo.nombre,
                organismo=s.tipo.organismo,
                version_id=s.version.id,
                vigencia_desde=s.version.desde,
                vigencia_hasta=s.version.hasta,
                norma=s.version.norma,
                alicuota=s.version.alicuota,
                minimo_mensual=s.version.minimo_mensual,
                base_calculo=s.version.base,
                base_calculo_etiqueta=ETIQUETA_BASE[BaseCalculo(s.version.base)],
                base=s.base,
                acumulado_previo=s.acumulado_previo,
                importe=s.importe,
            )
            for s in c.sugeridas
        ],
        sin_vigencia=[t.nombre for t in c.sin_vigencia],
        pide_sin_iva=c.pide_sin_iva,
        importe_sin_iva=c.importe_sin_iva,
    )


class FilaPagoOut(BaseModel):
    linea_id: uuid.UUID
    proveedor_nombre: str
    cuit: str
    factura: str
    medio: str
    medio_etiqueta: str
    importe: Decimal
    pago: PagoOut | None
    calculo: CalculoOut | None  # para pagar hoy, solo si el usuario puede pagar


class IntervencionOut(BaseModel):
    numero: int
    anio: int
    fecha: date
    resultado: str
    resultado_etiqueta: str
    observaciones: str
    creada_por: str


class OrdenOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    vencimiento: date | None
    importe: Decimal
    creada_por: str
    anulada: bool
    motivo_anulacion: str
    anulada_por: str | None


class LineaCompromisoOut(BaseModel):
    factura_id: uuid.UUID
    proveedor_nombre: str
    importe: Decimal


class AccionesOut(BaseModel):
    orden: bool
    anular_orden: bool
    intervencion: bool
    pagar: bool
    anular_pago: bool
    recibo: bool


class CuentaBreveOut(BaseModel):
    id: uuid.UUID
    nombre: str


class CircuitoOut(BaseModel):
    etapa: str | None
    etapa_etiqueta: str | None
    hoy: date
    lineas_compromiso: list[LineaCompromisoOut]
    orden: OrdenOut | None
    anuladas: list[OrdenOut]
    intervenciones: list[IntervencionOut]
    filas: list[FilaPagoOut]
    pagos_anulados: list[PagoOut]
    acciones: AccionesOut
    cuentas: list[CuentaBreveOut]


def _orden(o: object) -> OrdenOut:
    return OrdenOut.model_validate(o, from_attributes=True)


def _nombre_cuenta(c: CuentaModel) -> str:
    return f"{c.banco} n.º {c.numero}" + (f" ({c.denominacion})" if c.denominacion else "")


def _retencion(r: RetencionModel) -> RetencionOut:
    return RetencionOut(
        id=r.id,
        tipo_nombre=r.tipo_nombre,
        organismo=r.organismo,
        alicuota=r.alicuota,
        base_calculo=r.base_calculo,
        base_calculo_etiqueta=ETIQUETA_BASE[BaseCalculo(r.base_calculo)],
        base=r.base,
        calculado=r.calculado,
        importe=r.importe,
        motivo_ajuste=r.motivo_ajuste,
        certificado=numero_certificado(r.anio, r.certificado) if r.certificado else None,
    )


async def _pago(
    session: AsyncSession, p: PagoModel, nombre: str, rets: list[RetencionModel]
) -> PagoOut:
    cuenta = await session.get(CuentaModel, p.cuenta_id)
    return PagoOut(
        id=p.id,
        fecha=p.fecha,
        medio=p.medio,
        medio_etiqueta=ETIQUETA_MEDIO[Medio(p.medio)],
        cuenta=_nombre_cuenta(cuenta) if cuenta else "",
        comprobante=p.comprobante,
        importe=p.importe,
        retenciones=p.retenciones,
        neto=p.neto,
        recibo_numero=p.recibo_numero,
        recibo_fecha=p.recibo_fecha,
        creado_por=p.creado_por,
        anulado=p.anulado,
        motivo_anulacion=p.motivo_anulacion,
        anulado_por=p.anulado_por,
        proveedor_nombre=nombre,
        detalle_retenciones=[_retencion(r) for r in rets],
    )


@router.get("/pedidos/{id_pedido}", response_model=CircuitoOut)
async def circuito(id_pedido: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> CircuitoOut:
    try:
        c = await servicio.circuito(session, alcance, id_pedido)
    except ERRORES as exc:
        raise _error(exc) from exc
    nombres = {f.linea.id: f.linea.proveedor_nombre for f in c.filas}
    filas = []
    for f in c.filas:
        filas.append(
            FilaPagoOut(
                linea_id=f.linea.id,
                proveedor_nombre=f.linea.proveedor_nombre,
                cuit=formatear_cuit(f.cuit),
                factura=comprobante(f.factura.tipo, f.factura.punto_venta, f.factura.numero),
                medio=f.linea.medio,
                medio_etiqueta=ETIQUETA_MEDIO[Medio(f.linea.medio)],
                importe=f.linea.importe,
                pago=await _pago(session, f.pago, f.linea.proveedor_nombre, f.retenciones)
                if f.pago
                else None,
                calculo=_calculo(f.calculo) if f.calculo else None,
            )
        )
    return CircuitoOut(
        etapa=c.etapa.value if c.etapa else None,
        etapa_etiqueta=ETIQUETA_ETAPA[c.etapa] if c.etapa else None,
        hoy=_hoy(),
        lineas_compromiso=[
            LineaCompromisoOut(
                factura_id=lc.factura_id, proveedor_nombre=lc.proveedor_nombre, importe=lc.importe
            )
            for lc in c.lineas_compromiso
        ],
        orden=_orden(c.orden) if c.orden else None,
        anuladas=[_orden(o) for o in c.anuladas],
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
            for i in c.intervenciones
        ],
        filas=filas,
        pagos_anulados=[
            await _pago(session, p, nombres.get(p.linea_id, ""), []) for p in c.pagos_anulados
        ],
        acciones=AccionesOut(**{k: getattr(c.acciones, k) for k in AccionesOut.model_fields}),
        cuentas=[CuentaBreveOut(id=x.id, nombre=_nombre_cuenta(x)) for x in c.cuentas],
    )


class OrdenIn(BaseModel):
    medios: dict[uuid.UUID, str]
    vencimiento: date | None = None
    fojas: int


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=2000)


class IntervencionIn(BaseModel):
    resultado: str = Field(max_length=30)
    observaciones: str = Field(default="", max_length=8000)
    fojas: int


class PagoIn(BaseModel):
    linea_id: uuid.UUID
    fecha: date
    medio: str = Field(max_length=20)
    cuenta_id: uuid.UUID
    comprobante: str = Field(max_length=80)
    retenciones: dict[uuid.UUID, str] = Field(default_factory=dict)
    motivo_ajuste: str = Field(default="", max_length=2000)
    fojas: int
    importe_sin_iva: str | None = Field(default=None, max_length=40)


class ReciboIn(BaseModel):
    numero: str = Field(max_length=80)
    fecha: date
    fojas: int


@router.post("/pedidos/{id_pedido}/orden", response_model=CircuitoOut)
async def emitir_orden(
    id_pedido: uuid.UUID, cuerpo: OrdenIn, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
    try:
        await servicio.emitir_orden(
            session,
            alcance,
            id_pedido,
            medios=cuerpo.medios,
            vencimiento=cuerpo.vencimiento,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/orden/anular", response_model=CircuitoOut)
async def anular_orden(
    id_pedido: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
    try:
        await servicio.anular_orden(session, alcance, id_pedido, motivo=cuerpo.motivo)
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/intervencion", response_model=CircuitoOut)
async def intervencion(
    id_pedido: uuid.UUID, cuerpo: IntervencionIn, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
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
    return await circuito(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/pagos", response_model=CircuitoOut)
async def pagar(
    id_pedido: uuid.UUID, cuerpo: PagoIn, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
    try:
        await servicio.registrar_pago(
            session,
            alcance,
            id_pedido,
            id_linea=cuerpo.linea_id,
            fecha=cuerpo.fecha,
            medio=cuerpo.medio,
            id_cuenta=cuerpo.cuenta_id,
            comprobante_pago=cuerpo.comprobante,
            retenciones=cuerpo.retenciones,
            motivo_ajuste=cuerpo.motivo_ajuste,
            fojas=cuerpo.fojas,
            importe_sin_iva=cuerpo.importe_sin_iva,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session)


@router.get("/pedidos/{id_pedido}/lineas/{id_linea}/retenciones", response_model=CalculoOut)
async def calcular_retenciones(
    id_pedido: uuid.UUID,
    id_linea: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    fecha: Annotated[date, Query()],
    importe_sin_iva: Annotated[str | None, Query(max_length=40)] = None,
) -> CalculoOut:
    """Recalcula las retenciones del pago si Tesorería cambia la fecha o el importe sin IVA."""
    try:
        c = await servicio.calcular_para_linea(
            session, alcance, id_pedido, id_linea, fecha=fecha, importe_sin_iva=importe_sin_iva
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _calculo(c)


@router.post("/pedidos/{id_pedido}/pagos/{id_pago}/anular", response_model=CircuitoOut)
async def anular_pago(
    id_pedido: uuid.UUID,
    id_pago: uuid.UUID,
    cuerpo: MotivoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> CircuitoOut:
    try:
        await servicio.anular_pago(
            session, alcance, id_pedido, id_pago=id_pago, motivo=cuerpo.motivo
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session)


@router.post("/pedidos/{id_pedido}/pagos/{id_pago}/recibo", response_model=CircuitoOut)
async def recibo(
    id_pedido: uuid.UUID,
    id_pago: uuid.UUID,
    cuerpo: ReciboIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> CircuitoOut:
    try:
        await servicio.registrar_recibo(
            session,
            alcance,
            id_pedido,
            id_pago=id_pago,
            numero=cuerpo.numero,
            fecha=cuerpo.fecha,
            fojas=cuerpo.fojas,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session)


# --- Listados y documentos ---------------------------------------------------------------------


class FilaOrdenOut(BaseModel):
    id: uuid.UUID
    pedido_id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    expediente: str
    asunto: str
    importe: Decimal
    anulada: bool
    etapa: str | None
    etapa_etiqueta: str


@router.get("/ordenes", response_model=list[FilaOrdenOut])
async def ordenes(
    alcance: AlcanceDep, session: SessionDep, anio: Annotated[int | None, Query()] = None
) -> list[FilaOrdenOut]:
    try:
        filas = await servicio.listar_ordenes(session, alcance, anio=anio or _hoy().year)
    except ERRORES as exc:
        raise _error(exc) from exc
    return [
        FilaOrdenOut(
            id=f.orden.id,
            pedido_id=f.pedido_id,
            numero=f.orden.numero,
            anio=f.orden.anio,
            fecha=f.orden.fecha,
            expediente=identificacion(f.expediente.numero, f.expediente.letra, f.expediente.anio),
            asunto=f.expediente.asunto,
            importe=f.orden.importe,
            anulada=f.orden.anulada,
            etapa=f.etapa.value if f.etapa else None,
            etapa_etiqueta=ETIQUETA_ETAPA[f.etapa] if f.etapa else "Anulada",
        )
        for f in filas
    ]


class LineaDocumentoOut(BaseModel):
    proveedor_nombre: str
    cuit: str
    factura: str
    medio_etiqueta: str
    importe: Decimal


class DocumentoOrdenOut(BaseModel):
    id: uuid.UUID
    pedido_id: uuid.UUID
    numero: int
    anio: int
    fecha: date
    vencimiento: date | None
    expediente: str
    asunto: str
    preventiva: str
    compromiso: str
    decreto: str
    importe: Decimal
    importe_letras: str
    anulada: bool
    motivo_anulacion: str
    creada_por: str
    lineas: list[LineaDocumentoOut]


@router.get("/ordenes/{id_orden}", response_model=DocumentoOrdenOut)
async def documento_orden(
    id_orden: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> DocumentoOrdenOut:
    try:
        d = await servicio.documento_orden(session, alcance, id_orden)
    except ERRORES as exc:
        raise _error(exc) from exc
    o, e = d.orden, d.expediente
    return DocumentoOrdenOut(
        id=o.id,
        pedido_id=d.pedido_id,
        numero=o.numero,
        anio=o.anio,
        fecha=o.fecha,
        vencimiento=o.vencimiento,
        expediente=identificacion(e.numero, e.letra, e.anio),
        asunto=e.asunto,
        preventiva=f"{d.preventiva.numero}/{d.preventiva.anio}",
        compromiso=f"{d.compromiso.numero}/{d.compromiso.anio}",
        decreto=f"{d.decreto.numero}/{d.decreto.anio}",
        importe=o.importe,
        importe_letras=d.letras,
        anulada=o.anulada,
        motivo_anulacion=o.motivo_anulacion,
        creada_por=o.creada_por,
        lineas=[
            LineaDocumentoOut(
                proveedor_nombre=linea.proveedor_nombre,
                cuit=formatear_cuit(cuit),
                factura=comprobante(f.tipo, f.punto_venta, f.numero),
                medio_etiqueta=ETIQUETA_MEDIO[Medio(linea.medio)],
                importe=linea.importe,
            )
            for linea, f, cuit in d.lineas
        ],
    )


class FilaRetencionOut(BaseModel):
    id: uuid.UUID
    certificado: str
    fecha: date
    tipo_nombre: str
    organismo: str
    proveedor_nombre: str
    cuit: str
    orden: str
    expediente: str
    base_calculo_etiqueta: str
    base: Decimal
    alicuota: Decimal
    importe: Decimal


@router.get("/retenciones", response_model=list[FilaRetencionOut])
async def retenciones(
    alcance: AlcanceDep,
    session: SessionDep,
    anio: Annotated[int | None, Query()] = None,
    mes: Annotated[int | None, Query()] = None,
) -> list[FilaRetencionOut]:
    hoy = _hoy()
    try:
        filas = await servicio.retenciones_practicadas(
            session, alcance, anio=anio or hoy.year, mes=mes or hoy.month
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return [_fila_retencion(f) for f in filas]


def _fila_retencion(f: servicio.FilaRetencion) -> FilaRetencionOut:
    r, e = f.retencion, f.expediente
    return FilaRetencionOut(
        id=r.id,
        certificado=numero_certificado(r.anio, r.certificado or 0),
        fecha=f.pago.fecha,
        tipo_nombre=r.tipo_nombre,
        organismo=r.organismo,
        proveedor_nombre=f.proveedor_nombre,
        cuit=formatear_cuit(f.cuit),
        orden=f"{f.orden.numero}/{f.orden.anio}",
        expediente=identificacion(e.numero, e.letra, e.anio),
        base_calculo_etiqueta=ETIQUETA_BASE[BaseCalculo(r.base_calculo)],
        base=r.base,
        alicuota=r.alicuota,
        importe=r.importe,
    )


class CertificadoOut(FilaRetencionOut):
    factura: str
    cuit_agente: str
    inscripcion_agente: str
    minimo_mensual: Decimal
    norma: str  # la que respalda la versión con que se calculó
    vigencia: str
    acumulado_previo: Decimal
    retenido_previo: Decimal
    emitido_por: str
    emitido_en: datetime


@router.get("/retenciones/{id_retencion}/certificado", response_model=CertificadoOut)
async def certificado(
    id_retencion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> CertificadoOut:
    try:
        f, cfg, fac = await servicio.certificado(session, alcance, id_retencion)
    except ERRORES as exc:
        raise _error(exc) from exc
    r = f.retencion
    v = await session.get(VersionRetencionModel, r.version_id)
    return CertificadoOut(
        **_fila_retencion(f).model_dump(),
        factura=comprobante(fac.tipo, fac.punto_venta, fac.numero),
        cuit_agente=formatear_cuit(cfg.cuit_agente),
        inscripcion_agente=cfg.inscripcion_agente,
        minimo_mensual=r.minimo_mensual,
        norma=v.norma if v else "",
        vigencia=texto_periodo(v.desde, v.hasta) if v else "",
        acumulado_previo=r.acumulado_previo,
        retenido_previo=r.retenido_previo,
        emitido_por=f.pago.creado_por,
        emitido_en=f.pago.creado_en,
    )
