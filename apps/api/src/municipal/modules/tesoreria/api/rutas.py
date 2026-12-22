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
from municipal.modules.proveedores.infrastructure.models import ProveedorModel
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
from municipal.modules.tesoreria.domain.reglas_retencion import ETIQUETA_MODO, Modo, Regla
from municipal.modules.tesoreria.infrastructure.models import (
    ConceptoRetencionModel,
    CondicionRetencionModel,
    CuentaModel,
    PagoModel,
    ReglaRetencionModel,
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


class TramoOut(BaseModel):
    desde: Decimal
    hasta: Decimal | None
    fijo: Decimal
    porcentaje: Decimal


class ReglaOut(BaseModel):
    id: uuid.UUID
    concepto_id: uuid.UUID
    condicion_id: uuid.UUID
    modo: str
    modo_etiqueta: str
    base: str
    base_etiqueta: str
    alicuota: Decimal | None
    tramos: list[TramoOut]
    minimo_no_sujeto: Decimal
    minimo_retencion: Decimal
    tope: Decimal | None
    acumula: bool
    base_minima: Decimal
    umbral_mensual: Decimal


class VersionOut(BaseModel):
    id: uuid.UUID
    desde: date
    hasta: date | None
    norma: str
    observaciones: str
    creada_por: str
    creada_en: datetime
    actualizada_por: str
    actualizada_en: datetime
    usos: int  # retenciones practicadas con esta versión
    primer_pago: date | None
    ultimo_pago: date | None
    reglas: list[ReglaOut]


class ItemOut(BaseModel):
    """Concepto o condición de una retención."""

    id: uuid.UUID
    codigo: str
    nombre: str
    activo: bool


class TipoOut(BaseModel):
    id: uuid.UUID
    nombre: str
    organismo: str
    activa: bool
    vigente: VersionOut | None  # la de hoy
    versiones: list[VersionOut]  # de la más nueva a la más vieja
    conceptos: list[ItemOut]
    condiciones: list[ItemOut]


class VersionIn(BaseModel):
    desde: date
    hasta: date | None = None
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


class CondicionIn(BaseModel):
    nombre: str = Field(max_length=320)
    activo: bool = True


class ConceptoIn(BaseModel):
    codigo: str = Field(default="", max_length=40)
    nombre: str = Field(max_length=320)
    activo: bool = True


class TramoIn(BaseModel):
    desde: str = Field(default="0", max_length=40)
    hasta: str | None = Field(default=None, max_length=40)
    fijo: str = Field(default="0", max_length=40)
    porcentaje: str = Field(max_length=20)


class ReglaIn(BaseModel):
    concepto_id: uuid.UUID
    condicion_id: uuid.UUID
    modo: str = Field(max_length=12)
    base: str = Field(default=BaseCalculo.TOTAL.value, max_length=12)
    alicuota: str | None = Field(default=None, max_length=20)
    tramos: list[TramoIn] = Field(default_factory=list, max_length=40)
    minimo_no_sujeto: str = Field(default="0", max_length=40)
    minimo_retencion: str = Field(default="0", max_length=40)
    tope: str | None = Field(default=None, max_length=40)
    acumula: bool = True
    base_minima: str | None = Field(default=None, max_length=40)
    umbral_mensual: str | None = Field(default=None, max_length=40)

    def datos(self) -> ret.DatosRegla:
        return ret.DatosRegla(
            concepto_id=self.concepto_id,
            condicion_id=self.condicion_id,
            modo=self.modo,
            base=self.base,
            alicuota=self.alicuota,
            tramos=[(t.desde, t.hasta, t.fijo, t.porcentaje) for t in self.tramos],
            minimo_no_sujeto=self.minimo_no_sujeto,
            minimo_retencion=self.minimo_retencion,
            tope=self.tope,
            acumula=self.acumula,
            base_minima=self.base_minima,
            umbral_mensual=self.umbral_mensual,
        )


def _regla(fila: ReglaRetencionModel, regla: Regla) -> ReglaOut:
    return ReglaOut(
        id=fila.id,
        concepto_id=fila.concepto_id,
        condicion_id=fila.condicion_id,
        modo=regla.modo.value,
        modo_etiqueta=ETIQUETA_MODO[regla.modo],
        base=regla.base.value,
        base_etiqueta=ETIQUETA_BASE[regla.base],
        alicuota=regla.alicuota,
        tramos=[
            TramoOut(desde=t.desde, hasta=t.hasta, fijo=t.fijo, porcentaje=t.porcentaje)
            for t in regla.tramos
        ],
        minimo_no_sujeto=regla.minimo_no_sujeto,
        minimo_retencion=regla.minimo_retencion,
        tope=regla.tope,
        acumula=regla.acumula,
        base_minima=regla.base_minima,
        umbral_mensual=regla.umbral_mensual,
    )


def _version(vu: ret.VersionConUso) -> VersionOut:
    v = vu.version
    return VersionOut(
        id=v.id,
        desde=v.desde,
        hasta=v.hasta,
        norma=v.norma,
        observaciones=v.observaciones,
        creada_por=v.creada_por,
        creada_en=v.creada_en,
        actualizada_por=v.actualizada_por,
        actualizada_en=v.actualizada_en,
        usos=vu.uso.cantidad,
        primer_pago=vu.uso.primer_pago,
        ultimo_pago=vu.uso.ultimo_pago,
        reglas=[_regla(f, r) for f, r in vu.reglas],
    )


def _item(x: ConceptoRetencionModel | CondicionRetencionModel) -> ItemOut:
    return ItemOut(
        id=x.id,
        codigo=x.codigo if isinstance(x, ConceptoRetencionModel) else "",
        nombre=x.nombre,
        activo=x.activo,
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
        conceptos=[_item(c) for c in t.conceptos],
        condiciones=[_item(c) for c in t.condiciones],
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


@router.post("/retenciones/tipos/{id_tipo}/condiciones", response_model=TipoOut, status_code=201)
async def agregar_condicion(
    id_tipo: uuid.UUID, cuerpo: CondicionIn, alcance: AlcanceDep, session: SessionDep
) -> TipoOut:
    try:
        await ret.guardar_condicion(session, alcance, id_tipo, None, **cuerpo.model_dump())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/retenciones/tipos/{id_tipo}/condiciones/{id_condicion}", response_model=TipoOut)
async def modificar_condicion(
    id_tipo: uuid.UUID,
    id_condicion: uuid.UUID,
    cuerpo: CondicionIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> TipoOut:
    try:
        await ret.guardar_condicion(session, alcance, id_tipo, id_condicion, **cuerpo.model_dump())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.post("/retenciones/tipos/{id_tipo}/conceptos", response_model=TipoOut, status_code=201)
async def agregar_concepto(
    id_tipo: uuid.UUID, cuerpo: ConceptoIn, alcance: AlcanceDep, session: SessionDep
) -> TipoOut:
    try:
        await ret.guardar_concepto(session, alcance, id_tipo, None, **cuerpo.model_dump())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.put("/retenciones/tipos/{id_tipo}/conceptos/{id_concepto}", response_model=TipoOut)
async def modificar_concepto(
    id_tipo: uuid.UUID,
    id_concepto: uuid.UUID,
    cuerpo: ConceptoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> TipoOut:
    try:
        await ret.guardar_concepto(session, alcance, id_tipo, id_concepto, **cuerpo.model_dump())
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


@router.put("/retenciones/tipos/{id_tipo}/versiones/{id_version}/reglas", response_model=TipoOut)
async def guardar_regla(
    id_tipo: uuid.UUID,
    id_version: uuid.UUID,
    cuerpo: ReglaIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> TipoOut:
    """Crea o reemplaza la regla del concepto y la condición indicados."""
    try:
        await ret.guardar_regla(session, alcance, id_tipo, id_version, cuerpo.datos())
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


@router.delete(
    "/retenciones/tipos/{id_tipo}/versiones/{id_version}/reglas/{id_regla}",
    response_model=TipoOut,
)
async def borrar_regla(
    id_tipo: uuid.UUID,
    id_version: uuid.UUID,
    id_regla: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
) -> TipoOut:
    try:
        await ret.borrar_regla(session, alcance, id_tipo, id_version, id_regla)
        return _tipo(await ret.detalle(session, alcance, id_tipo))
    except ERRORES as exc:
        raise _error(exc) from exc


class FichaOut(BaseModel):
    tipo_id: uuid.UUID
    condicion_id: uuid.UUID
    concepto_id: uuid.UUID | None


class ExclusionOut(BaseModel):
    id: uuid.UUID
    tipo_id: uuid.UUID
    numero: str
    porcentaje: Decimal
    desde: date
    hasta: date | None
    observaciones: str
    vigente: bool  # hoy
    creada_por: str


class ProveedorRetencionesOut(BaseModel):
    id: uuid.UUID
    razon_social: str
    cuit: str
    condicion_iva: str
    ingresos_brutos: str
    fichas: list[FichaOut]
    exclusiones: list[ExclusionOut]


def _proveedor_ret(f: ret.FichaProveedor) -> ProveedorRetencionesOut:
    hoy = _hoy()
    p = f.proveedor
    return ProveedorRetencionesOut(
        id=p.id,
        razon_social=p.razon_social,
        cuit=formatear_cuit(p.cuit),
        condicion_iva=p.condicion_iva,
        ingresos_brutos=p.ingresos_brutos,
        fichas=[
            FichaOut(tipo_id=t, condicion_id=x.condicion_id, concepto_id=x.concepto_id)
            for t, x in f.fichas.items()
        ],
        exclusiones=[
            ExclusionOut(
                id=e.id,
                tipo_id=e.tipo_id,
                numero=e.numero,
                porcentaje=e.porcentaje,
                desde=e.desde,
                hasta=e.hasta,
                observaciones=e.observaciones,
                vigente=e.desde <= hoy and (e.hasta is None or hoy <= e.hasta),
                creada_por=e.creada_por,
            )
            for e in f.exclusiones
        ],
    )


@router.get("/retenciones/proveedores", response_model=list[ProveedorRetencionesOut])
async def proveedores_retenciones(
    alcance: AlcanceDep,
    session: SessionDep,
    buscar: Annotated[str, Query(max_length=100)] = "",
) -> list[ProveedorRetencionesOut]:
    try:
        return [_proveedor_ret(f) for f in await ret.fichas(session, alcance, buscar=buscar)]
    except ERRORES as exc:
        raise _error(exc) from exc


async def _un_proveedor(
    session: AsyncSession, alcance: Alcance, id_proveedor: uuid.UUID
) -> ProveedorRetencionesOut:
    for f in await ret.fichas(session, alcance, buscar=""):
        if f.proveedor.id == id_proveedor:
            return _proveedor_ret(f)
    p = await session.get(ProveedorModel, id_proveedor)
    if p is None:
        raise NoExiste("El proveedor no existe.")
    return _proveedor_ret(ret.FichaProveedor(p, {}, []))


class FichaIn(BaseModel):
    condicion_id: uuid.UUID | None = None
    concepto_id: uuid.UUID | None = None


@router.put(
    "/retenciones/proveedores/{id_proveedor}/fichas/{id_tipo}",
    response_model=ProveedorRetencionesOut,
)
async def guardar_ficha(
    id_proveedor: uuid.UUID,
    id_tipo: uuid.UUID,
    cuerpo: FichaIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> ProveedorRetencionesOut:
    try:
        await ret.guardar_ficha(session, alcance, id_proveedor, id_tipo, **cuerpo.model_dump())
        return await _un_proveedor(session, alcance, id_proveedor)
    except ERRORES as exc:
        raise _error(exc) from exc


class ExclusionIn(BaseModel):
    tipo_id: uuid.UUID
    numero: str = Field(max_length=120)
    porcentaje: str = Field(max_length=20)
    desde: date
    hasta: date | None = None
    observaciones: str = Field(default="", max_length=1000)


@router.post(
    "/retenciones/proveedores/{id_proveedor}/exclusiones",
    response_model=ProveedorRetencionesOut,
    status_code=201,
)
async def agregar_exclusion(
    id_proveedor: uuid.UUID, cuerpo: ExclusionIn, alcance: AlcanceDep, session: SessionDep
) -> ProveedorRetencionesOut:
    try:
        await ret.agregar_exclusion(
            session, alcance, id_proveedor, ret.DatosExclusion(**cuerpo.model_dump())
        )
        return await _un_proveedor(session, alcance, id_proveedor)
    except ERRORES as exc:
        raise _error(exc) from exc


@router.delete(
    "/retenciones/proveedores/{id_proveedor}/exclusiones/{id_exclusion}",
    response_model=ProveedorRetencionesOut,
)
async def borrar_exclusion(
    id_proveedor: uuid.UUID, id_exclusion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> ProveedorRetencionesOut:
    try:
        await ret.borrar_exclusion(session, alcance, id_proveedor, id_exclusion)
        return await _un_proveedor(session, alcance, id_proveedor)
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
    concepto_nombre: str
    condicion_nombre: str
    alicuota: Decimal | None  # sin alícuota única si se calculó por escala
    exclusion: Decimal  # porcentaje del certificado de exclusión aplicado
    detalle: str  # la cuenta, en palabras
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
    conceptos: list[ItemOut]  # los que tienen regla en la versión vigente
    condiciones: list[ItemOut]
    concepto_id: uuid.UUID | None  # el elegido (o el de la ficha del proveedor, o el único)
    condicion_id: uuid.UUID | None
    falta: str  # qué falta para calcularla; vacío si se calculó
    modo: str | None
    modo_etiqueta: str | None
    alicuota: Decimal | None
    minimo_no_sujeto: Decimal | None
    minimo_retencion: Decimal | None
    tope: Decimal | None
    base_calculo: str | None
    base_calculo_etiqueta: str | None
    base: Decimal | None
    acumulado_previo: Decimal | None
    retenido_previo: Decimal | None
    exclusion: Decimal | None  # porcentaje del certificado vigente
    exclusion_numero: str | None
    detalle: str
    importe: Decimal


class CalculoOut(BaseModel):
    """Retenciones de un pago a una fecha, con la versión vigente de cada una."""

    fecha: date
    sugeridas: list[SugeridaOut]
    sin_vigencia: list[str]  # activas sin versión vigente (o sin reglas) a esa fecha
    pide_sin_iva: bool
    importe_sin_iva: Decimal | None


def _sugerida(s: servicio.Sugerencia) -> SugeridaOut:
    regla, r = s.regla, s.resultado
    return SugeridaOut(
        tipo_id=s.tipo.id,
        nombre=s.tipo.nombre,
        organismo=s.tipo.organismo,
        version_id=s.version.id,
        vigencia_desde=s.version.desde,
        vigencia_hasta=s.version.hasta,
        norma=s.version.norma,
        conceptos=[_item(c) for c in s.conceptos],
        condiciones=[_item(c) for c in s.condiciones],
        concepto_id=s.concepto.id if s.concepto else None,
        condicion_id=s.condicion.id if s.condicion else None,
        falta=s.falta,
        modo=regla.modo.value if regla else None,
        modo_etiqueta=ETIQUETA_MODO[regla.modo] if regla else None,
        alicuota=regla.alicuota if regla else None,
        minimo_no_sujeto=regla.minimo_no_sujeto if regla else None,
        minimo_retencion=regla.minimo_retencion if regla else None,
        tope=regla.tope if regla else None,
        base_calculo=regla.base.value if regla else None,
        base_calculo_etiqueta=ETIQUETA_BASE[regla.base] if regla else None,
        base=r.base if r else None,
        acumulado_previo=r.acumulado_previo if r else None,
        retenido_previo=r.retenido_previo if r else None,
        exclusion=s.exclusion.porcentaje if s.exclusion else None,
        exclusion_numero=s.exclusion.numero if s.exclusion else None,
        detalle=r.detalle if r else "",
        importe=s.importe,
    )


def _calculo(c: servicio.Calculo) -> CalculoOut:
    return CalculoOut(
        fecha=c.fecha,
        sugeridas=[_sugerida(s) for s in c.sugeridas],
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


class CompromisoBreveOut(BaseModel):
    id: uuid.UUID
    numero: int
    anio: int
    importe: Decimal
    etapa: str
    etapa_etiqueta: str


class CircuitoOut(BaseModel):
    compromiso_id: uuid.UUID | None
    compromisos: list[CompromisoBreveOut]  # todos los de la compra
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
        concepto_nombre=r.concepto_nombre,
        condicion_nombre=r.condicion_nombre,
        alicuota=r.alicuota,
        exclusion=r.exclusion,
        detalle=r.detalle,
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
async def circuito(
    id_pedido: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    compromiso: uuid.UUID | None = None,
) -> CircuitoOut:
    try:
        c = await servicio.circuito(session, alcance, id_pedido, compromiso)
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
        compromiso_id=c.compromiso.id if c.compromiso else None,
        compromisos=[
            CompromisoBreveOut(
                id=x.id,
                numero=x.numero,
                anio=x.anio,
                importe=x.importe,
                etapa=et.value,
                etapa_etiqueta=ETIQUETA_ETAPA[et],
            )
            for x, et in c.compromisos
        ],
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


class DeCompromiso(BaseModel):
    """Con entregas en partes una compra tiene varios compromisos: hay que decir cuál."""

    compromiso_id: uuid.UUID | None = None


class OrdenIn(DeCompromiso):
    medios: dict[uuid.UUID, str]
    vencimiento: date | None = None
    fojas: int


class MotivoIn(DeCompromiso):
    motivo: str = Field(max_length=2000)


class IntervencionIn(DeCompromiso):
    resultado: str = Field(max_length=30)
    observaciones: str = Field(default="", max_length=8000)
    fojas: int


class EleccionIn(BaseModel):
    concepto_id: uuid.UUID | None = None
    condicion_id: uuid.UUID | None = None


class PagoIn(DeCompromiso):
    linea_id: uuid.UUID
    fecha: date
    medio: str = Field(max_length=20)
    cuenta_id: uuid.UUID
    comprobante: str = Field(max_length=80)
    retenciones: dict[uuid.UUID, str] = Field(default_factory=dict)
    motivo_ajuste: str = Field(default="", max_length=2000)
    fojas: int
    importe_sin_iva: str | None = Field(default=None, max_length=40)
    # por retención: el concepto y la condición elegidos (si no, la ficha del proveedor)
    elecciones: dict[uuid.UUID, EleccionIn] = Field(default_factory=dict)


class ReciboIn(DeCompromiso):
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
            id_compromiso=cuerpo.compromiso_id,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session, cuerpo.compromiso_id)


@router.post("/pedidos/{id_pedido}/orden/anular", response_model=CircuitoOut)
async def anular_orden(
    id_pedido: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> CircuitoOut:
    try:
        await servicio.anular_orden(
            session,
            alcance,
            id_pedido,
            motivo=cuerpo.motivo,
            id_compromiso=cuerpo.compromiso_id,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session, cuerpo.compromiso_id)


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
            id_compromiso=cuerpo.compromiso_id,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session, cuerpo.compromiso_id)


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
            elecciones={t: (e.concepto_id, e.condicion_id) for t, e in cuerpo.elecciones.items()},
            id_compromiso=cuerpo.compromiso_id,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session, cuerpo.compromiso_id)


def _leer_elecciones(valores: list[str]) -> dict[uuid.UUID, servicio.Eleccion]:
    salida: dict[uuid.UUID, servicio.Eleccion] = {}
    for v in valores:
        partes = v.split(":")
        try:
            if len(partes) != 3:
                raise ValueError(v)
            tipo, concepto, condicion = (uuid.UUID(x) if x else None for x in partes)
        except ValueError as exc:
            raise HTTPException(422, "Elección de retención no válida.") from exc
        if tipo is None:
            raise HTTPException(422, "Elección de retención no válida.")
        salida[tipo] = (concepto, condicion)
    return salida


@router.get("/pedidos/{id_pedido}/lineas/{id_linea}/retenciones", response_model=CalculoOut)
async def calcular_retenciones(
    id_pedido: uuid.UUID,
    id_linea: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    fecha: Annotated[date, Query()],
    importe_sin_iva: Annotated[str | None, Query(max_length=40)] = None,
    eleccion: Annotated[list[str] | None, Query(max_length=20)] = None,
) -> CalculoOut:
    """Recalcula las retenciones del pago si Tesorería cambia la fecha, el importe sin IVA o el
    concepto o la condición de alguna. Cada `eleccion` es «retención:concepto:condición» (ids;
    concepto o condición pueden ir vacíos)."""
    try:
        c = await servicio.calcular_para_linea(
            session,
            alcance,
            id_pedido,
            id_linea,
            fecha=fecha,
            importe_sin_iva=importe_sin_iva,
            elecciones=_leer_elecciones(eleccion or []),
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
            session,
            alcance,
            id_pedido,
            id_pago=id_pago,
            motivo=cuerpo.motivo,
            id_compromiso=cuerpo.compromiso_id,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session, cuerpo.compromiso_id)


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
            id_compromiso=cuerpo.compromiso_id,
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return await circuito(id_pedido, alcance, session, cuerpo.compromiso_id)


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
    concepto_nombre: str
    condicion_nombre: str
    base: Decimal
    alicuota: Decimal | None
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
        concepto_nombre=r.concepto_nombre,
        condicion_nombre=r.condicion_nombre,
        base=r.base,
        alicuota=r.alicuota,
        importe=r.importe,
    )


class CertificadoOut(FilaRetencionOut):
    factura: str
    cuit_agente: str
    inscripcion_agente: str
    minimo_mensual: Decimal  # monto no sujeto
    minimo_retencion: Decimal
    tope: Decimal | None
    exclusion: Decimal
    modo_etiqueta: str
    detalle: str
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
        minimo_retencion=r.minimo_retencion,
        tope=r.tope,
        exclusion=r.exclusion,
        modo_etiqueta=ETIQUETA_MODO[Modo(r.modo)],
        detalle=r.detalle,
        norma=v.norma if v else "",
        vigencia=texto_periodo(v.desde, v.hasta) if v else "",
        acumulado_previo=r.acumulado_previo,
        retenido_previo=r.retenido_previo,
        emitido_por=f.pago.creado_por,
        emitido_en=f.pago.creado_en,
    )
