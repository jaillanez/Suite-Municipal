"""API de Rentas: valores de la OTA con vigencia y calculadora.

Los permisos se controlan en `servicio`; acá solo se traducen sus errores. Los importes viajan como
texto decimal («10400.00»).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import Base64Bytes, BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.rentas.application import fichas, informes, liquidaciones, servicio
from municipal.modules.rentas.application.liquidaciones import POR_PAGINA, Fila, RenglonIn
from municipal.modules.rentas.application.servicio import (
    Calculo,
    DatosNorma,
    NoExiste,
    Repetido,
    SinPermisoRentas,
)
from municipal.modules.rentas.domain.calculo import (
    ETIQUETA_REGIMEN,
    SIN_ZONA,
    Bonificaciones,
    FormaPago,
    OrdenBaldio,
    Redondeo,
    Regimen,
    Vivienda,
)
from municipal.modules.rentas.domain.catalogo import (
    GRUPOS,
    GRUPOS_ARANCEL,
    METROS_EXENTOS,
    RentasInvalida,
    es_arancel,
    leer_multiplicadores,
    leer_numero,
)
from municipal.modules.rentas.domain.informes import TipoInforme
from municipal.modules.rentas.domain.liquidacion import (
    Estado,
    Objeto,
    codigo_barras,
    numero_visible,
)
from municipal.modules.rentas.infrastructure.models import ConceptoModel, NormaModel
from municipal.modules.tesoreria.domain.reglas import formatear_cuit
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/rentas", tags=["rentas"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]


async def _hacer[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except NoExiste as exc:
        raise HTTPException(404, str(exc)) from exc
    except SinPermisoRentas as exc:
        raise HTTPException(403, str(exc)) from exc
    except Repetido as exc:
        raise HTTPException(409, str(exc)) from exc
    except RentasInvalida as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Acceso y configuración --------------------------------------------------------------------


class AccesoOut(BaseModel):
    ve: bool
    opera: bool
    configura: bool
    ve_contribuyentes: bool
    ve_registro: bool  # el que comparten Rentas y Comercio
    edita_contribuyentes: bool
    edita_inmuebles: bool
    edita_comercios: bool
    ve_deuda: bool
    rubros: list[str]  # los que puede liquidar
    hoy: date


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await _hacer(servicio.acceso(session, alcance))
    return AccesoOut(
        ve=a.ve,
        opera=a.opera,
        configura=a.configura,
        ve_contribuyentes=a.ve_todas,
        ve_registro=a.ve_registro,
        edita_contribuyentes=a.edita_contribuyentes,
        edita_inmuebles=a.edita_inmuebles,
        edita_comercios=a.edita_comercios,
        ve_deuda=a.ve_deuda,
        rubros=sorted(a.rubros),
        hoy=servicio.hoy(),
    )


class ConfigIn(BaseModel):
    oficina_rentas: str = Field(default="", max_length=12)
    oficinas_consulta: list[str] = Field(default_factory=list, max_length=50)
    redondeo: Redondeo
    orden_baldio: OrdenBaldio
    aplica_tope: bool
    dias_vencimiento: int
    rubros: dict[str, list[str]] = Field(default_factory=dict)  # rubro → oficinas que lo liquidan
    comercio_carga: bool
    comercio_ve_deuda: bool


class ConfigOut(ConfigIn):
    oficinas: dict[str, str]
    nombres_rubros: dict[str, str]
    actualizado_en: datetime
    actualizado_por: str


async def _config_out(session: AsyncSession, alcance: Alcance) -> ConfigOut:
    cfg, oficinas, rubros = await _hacer(servicio.configuracion(session, alcance))
    return ConfigOut(
        oficina_rentas=cfg.oficina_rentas,
        oficinas_consulta=list(cfg.oficinas_consulta),
        redondeo=Redondeo(cfg.redondeo),
        orden_baldio=OrdenBaldio(cfg.orden_baldio),
        aplica_tope=cfg.aplica_tope,
        dias_vencimiento=cfg.dias_vencimiento,
        rubros=rubros,
        comercio_carga=cfg.comercio_carga,
        comercio_ve_deuda=cfg.comercio_ve_deuda,
        nombres_rubros={g: n for g, n in GRUPOS.items() if g in GRUPOS_ARANCEL},
        oficinas=oficinas,
        actualizado_en=cfg.actualizado_en,
        actualizado_por=cfg.actualizado_por,
    )


@router.get("/configuracion", response_model=ConfigOut)
async def ver_configuracion(alcance: AlcanceDep, session: SessionDep) -> ConfigOut:
    return await _config_out(session, alcance)


@router.put("/configuracion", response_model=ConfigOut)
async def guardar_configuracion(
    datos: ConfigIn, alcance: AlcanceDep, session: SessionDep
) -> ConfigOut:
    await _hacer(servicio.actualizar_configuracion(session, alcance, **datos.model_dump()))
    return await _config_out(session, alcance)


# --- Normas y valores --------------------------------------------------------------------------


class NormaIn(BaseModel):
    nombre: str = Field(max_length=200)
    numero: str = Field(default="", max_length=60)
    fecha_sancion: date | None = None
    vigente_desde: date
    confirmada: bool = False

    def datos(self) -> DatosNorma:
        return DatosNorma(
            nombre=self.nombre,
            numero=self.numero,
            fecha_sancion=self.fecha_sancion,
            vigente_desde=self.vigente_desde,
            confirmada=self.confirmada,
        )


class NormaNuevaIn(NormaIn):
    copiar_de: uuid.UUID | None = None


class NormaOut(NormaIn):
    id: uuid.UUID
    cantidad: int
    actualizado_en: datetime
    actualizado_por: str


class CreadaOut(BaseModel):
    id: uuid.UUID


class MultiplicadorOut(BaseModel):
    nombre: str
    modo: str


class ValorOut(BaseModel):
    codigo: str
    grupo: str
    nombre: str
    tipo: str
    multiplicadores: list[MultiplicadorOut]
    nota: str
    es_arancel: bool
    pregunta_vivienda: bool
    valor: Decimal | None = None
    articulo: str = ""
    norma: str = ""
    norma_id: uuid.UUID | None = None


class NormaValoresOut(BaseModel):
    norma: NormaOut
    grupos: dict[str, str]
    valores: list[ValorOut]


class VigentesOut(BaseModel):
    fecha: date
    grupos: dict[str, str]
    valores: list[ValorOut]


class ValorIn(BaseModel):
    valor: str = Field(max_length=30)
    articulo: str = Field(default="", max_length=60)


def _norma_out(n: NormaModel, cantidad: int) -> NormaOut:
    return NormaOut(
        id=n.id,
        nombre=n.nombre,
        numero=n.numero,
        fecha_sancion=n.fecha_sancion,
        vigente_desde=n.vigente_desde,
        confirmada=n.confirmada,
        cantidad=cantidad,
        actualizado_en=n.actualizado_en,
        actualizado_por=n.actualizado_por,
    )


def _concepto_out(c: ConceptoModel) -> ValorOut:
    return ValorOut(
        codigo=c.codigo,
        grupo=c.grupo,
        nombre=c.nombre,
        tipo=c.tipo,
        multiplicadores=[
            MultiplicadorOut(nombre=m.nombre, modo=m.modo.value)
            for m in leer_multiplicadores(c.multiplicadores)
        ],
        nota=c.nota,
        es_arancel=es_arancel(c.grupo, c.tipo),
        pregunta_vivienda=c.codigo in METROS_EXENTOS,
    )


@router.get("/normas", response_model=list[NormaOut])
async def listar_normas(alcance: AlcanceDep, session: SessionDep) -> list[NormaOut]:
    return [_norma_out(n, c) for n, c in await _hacer(servicio.listar_normas(session, alcance))]


@router.post("/normas", response_model=CreadaOut, status_code=201)
async def crear_norma(datos: NormaNuevaIn, alcance: AlcanceDep, session: SessionDep) -> CreadaOut:
    nueva = await _hacer(servicio.crear_norma(session, alcance, datos.datos(), datos.copiar_de))
    return CreadaOut(id=nueva)


@router.put("/normas/{norma_id}", status_code=204)
async def actualizar_norma(
    norma_id: uuid.UUID, datos: NormaIn, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(servicio.actualizar_norma(session, alcance, norma_id, datos.datos()))
    return Response(status_code=204)


@router.delete("/normas/{norma_id}", status_code=204)
async def borrar_norma(norma_id: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> Response:
    await _hacer(servicio.borrar_norma(session, alcance, norma_id))
    return Response(status_code=204)


@router.get("/normas/{norma_id}/valores", response_model=NormaValoresOut)
async def valores_de_norma(
    norma_id: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> NormaValoresOut:
    n, conceptos, valores = await _hacer(servicio.valores_de_norma(session, alcance, norma_id))
    salida = []
    for c in conceptos:
        fila = _concepto_out(c)
        if v := valores.get(c.codigo):
            fila.valor = v.valor
            fila.articulo = v.articulo
            fila.norma = n.nombre
            fila.norma_id = n.id
        salida.append(fila)
    return NormaValoresOut(norma=_norma_out(n, len(valores)), grupos=GRUPOS, valores=salida)


@router.put("/normas/{norma_id}/valores/{codigo}", status_code=204)
async def guardar_valor(
    norma_id: uuid.UUID, codigo: str, datos: ValorIn, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(
        servicio.guardar_valor(session, alcance, norma_id, codigo, datos.valor, datos.articulo)
    )
    return Response(status_code=204)


@router.delete("/normas/{norma_id}/valores/{codigo}", status_code=204)
async def quitar_valor(
    norma_id: uuid.UUID, codigo: str, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(servicio.quitar_valor(session, alcance, norma_id, codigo))
    return Response(status_code=204)


@router.get("/vigentes", response_model=VigentesOut)
async def valores_vigentes(
    alcance: AlcanceDep, session: SessionDep, fecha: Annotated[date | None, Query()] = None
) -> VigentesOut:
    dia = fecha or servicio.hoy()
    conceptos, valores = await _hacer(servicio.valores_vigentes(session, alcance, dia))
    salida = []
    for c in conceptos:
        if v := valores.get(c.codigo):
            fila = _concepto_out(c)
            fila.valor = v.valor
            fila.articulo = v.articulo
            fila.norma = v.norma
            fila.norma_id = v.norma_id
            salida.append(fila)
    return VigentesOut(fecha=dia, grupos=GRUPOS, valores=salida)


# --- Calculadora -------------------------------------------------------------------------------


class BonificacionesIn(BaseModel):
    responsable: bool = False
    riva: bool = False
    electronico: bool = False

    def datos(self) -> Bonificaciones:
        return Bonificaciones(self.responsable, self.riva, self.electronico)


class InmuebleIn(BaseModel):
    fecha: date
    categoria: str = Field(max_length=1)
    propiedad_horizontal: bool = False
    baldio: bool = False
    unidades_excedentes: int = 0
    pago: FormaPago = FormaPago.MENSUAL
    bonificaciones: BonificacionesIn = BonificacionesIn()


class ComercioIn(BaseModel):
    fecha: date
    regimen: Regimen
    categoria: str = Field(default="", max_length=1)
    zona: str = Field(default="", max_length=1)
    facturacion: str = Field(default="", max_length=30)
    alumnos: int | None = None
    alta_nueva: bool = False
    pago: FormaPago = FormaPago.MENSUAL
    bonificaciones: BonificacionesIn = BonificacionesIn()


class RenglonArancelIn(BaseModel):
    codigo: str = Field(max_length=60)
    cantidades: list[str] = Field(default_factory=list, max_length=5)
    vivienda_unica: bool | None = None  # solo en una obra privada
    metros_construidos: str = Field(default="", max_length=30)

    def vivienda(self) -> Vivienda | None:
        if self.vivienda_unica is None:
            return None
        return Vivienda(self.vivienda_unica, self.metros_construidos)


class ArancelIn(RenglonArancelIn):
    fecha: date


class PasoOut(BaseModel):
    detalle: str
    importe: Decimal | None
    articulo: str


class CalculoOut(BaseModel):
    titulo: str
    total: Decimal
    pasos: list[PasoOut]
    avisos: list[str]
    normas: list[str]


def _calculo_out(c: Calculo) -> CalculoOut:
    r = c.resultado
    return CalculoOut(
        titulo=r.titulo,
        total=r.total,
        pasos=[PasoOut(detalle=p.detalle, importe=p.importe, articulo=p.articulo) for p in r.pasos],
        avisos=r.avisos,
        normas=c.normas,
    )


class RegimenOut(BaseModel):
    codigo: Regimen
    nombre: str
    lleva_zona: bool


@router.get("/regimenes", response_model=list[RegimenOut])
async def regimenes(_: ActorDep) -> list[RegimenOut]:
    return [
        RegimenOut(codigo=r, nombre=n, lleva_zona=r not in SIN_ZONA)
        for r, n in ETIQUETA_REGIMEN.items()
    ]


@router.post("/calcular/inmueble", response_model=CalculoOut)
async def calcular_inmueble(
    datos: InmuebleIn, alcance: AlcanceDep, session: SessionDep
) -> CalculoOut:
    return _calculo_out(
        await _hacer(
            servicio.calcular_inmueble(
                session,
                alcance,
                datos.fecha,
                categoria=datos.categoria,
                propiedad_horizontal=datos.propiedad_horizontal,
                baldio=datos.baldio,
                unidades_excedentes=datos.unidades_excedentes,
                pago=datos.pago,
                bonificaciones=datos.bonificaciones.datos(),
            )
        )
    )


@router.post("/calcular/comercio", response_model=CalculoOut)
async def calcular_comercio(
    datos: ComercioIn, alcance: AlcanceDep, session: SessionDep
) -> CalculoOut:
    facturacion = None
    if datos.facturacion.strip():
        try:
            facturacion = leer_numero(datos.facturacion, "El importe del mes")
        except RentasInvalida as exc:
            raise HTTPException(422, str(exc)) from exc
    return _calculo_out(
        await _hacer(
            servicio.calcular_comercio(
                session,
                alcance,
                datos.fecha,
                regimen=datos.regimen,
                categoria=datos.categoria,
                zona=datos.zona,
                facturacion=facturacion,
                alumnos=datos.alumnos,
                alta_nueva=datos.alta_nueva,
                pago=datos.pago,
                bonificaciones=datos.bonificaciones.datos(),
            )
        )
    )


@router.post("/calcular/arancel", response_model=CalculoOut)
async def calcular_arancel(
    datos: ArancelIn, alcance: AlcanceDep, session: SessionDep
) -> CalculoOut:
    return _calculo_out(
        await _hacer(
            servicio.calcular_arancel(
                session,
                alcance,
                datos.fecha,
                datos.codigo,
                datos.cantidades,
                datos.vivienda(),
            )
        )
    )


# --- Liquidaciones de aranceles ----------------------------------------------------------------


class LiquidacionIn(BaseModel):
    contribuyente: str = Field(max_length=400)
    documento: str = Field(max_length=40)
    objeto: Objeto
    objeto_numero: str = Field(default="", max_length=40)
    referencia: str = Field(default="", max_length=400)
    renglones: list[RenglonArancelIn] = Field(max_length=100)


class LiquidacionOut(BaseModel):
    id: uuid.UUID
    numero: str
    fecha: date
    vence_el: date
    contribuyente: str
    documento: str
    objeto: Objeto
    objeto_numero: str
    referencia: str
    importe: Decimal
    estado: Estado
    recibo: str | None
    creada_por: str


class ListaLiquidacionesOut(BaseModel):
    total: int
    por_pagina: int
    filas: list[LiquidacionOut]


class LineaLiquidacionOut(BaseModel):
    rubro: str
    nombre: str
    importe: Decimal
    pasos: list[PasoOut]


class DetalleLiquidacionOut(LiquidacionOut):
    codigo_barras: str
    normas: str
    motivo_anulacion: str
    anulada_por: str | None
    creada_en: datetime
    puede_anular: bool
    lineas: list[LineaLiquidacionOut]


class EmitidaOut(BaseModel):
    id: uuid.UUID
    numero: str


class AnularIn(BaseModel):
    motivo: str = Field(max_length=2000)


def _liquidacion_out(f: Fila) -> LiquidacionOut:
    x = f.liquidacion
    return LiquidacionOut(
        id=x.id,
        numero=numero_visible(x.anio, x.numero),
        fecha=x.fecha,
        vence_el=x.vence_el,
        contribuyente=x.contribuyente,
        documento=formatear_cuit(x.documento) if len(x.documento) == 11 else x.documento,
        objeto=Objeto(x.objeto),
        objeto_numero=x.objeto_numero,
        referencia=x.referencia,
        importe=x.importe,
        estado=f.estado,
        recibo=f.recibo,
        creada_por=x.creada_por,
    )


class HistorialIn(BaseModel):
    documento: str = Field(max_length=40)


class LineaPagoOut(BaseModel):
    concepto: str
    detalle: str
    importe: Decimal


class PagoOut(BaseModel):
    fecha: date
    recibo: str
    importe: Decimal
    lineas: list[LineaPagoOut]


class HistorialOut(BaseModel):
    nombre: str
    pagos: list[PagoOut]
    hay_mas_pagos: bool
    pendientes: list[LiquidacionOut]
    solo_propios: bool


@router.post("/personas/historial", response_model=HistorialOut)
async def historial_de_quien_paga(
    datos: HistorialIn, alcance: AlcanceDep, session: SessionDep
) -> HistorialOut:
    """Es un POST para que el DNI o CUIT no quede en la dirección ni en los registros."""
    h = await _hacer(liquidaciones.historial(session, alcance, datos.documento))
    return HistorialOut(
        nombre=h.nombre,
        pagos=[
            PagoOut(
                fecha=p.fecha,
                recibo=p.recibo,
                importe=p.importe,
                lineas=[
                    LineaPagoOut(concepto=x.concepto, detalle=x.detalle, importe=x.importe)
                    for x in p.lineas
                ],
            )
            for p in h.pagos
        ],
        hay_mas_pagos=h.hay_mas_pagos,
        pendientes=[_liquidacion_out(f) for f in h.pendientes],
        solo_propios=h.solo_propios,
    )


@router.get("/liquidaciones", response_model=ListaLiquidacionesOut)
async def listar_liquidaciones(
    alcance: AlcanceDep,
    session: SessionDep,
    texto: Annotated[str, Query(max_length=100)] = "",
    estado: Estado | None = None,
    pagina: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> ListaLiquidacionesOut:
    filas, total = await _hacer(
        liquidaciones.listar(session, alcance, texto=texto, cual=estado, pagina=pagina)
    )
    return ListaLiquidacionesOut(
        total=total, por_pagina=POR_PAGINA, filas=[_liquidacion_out(f) for f in filas]
    )


@router.post("/liquidaciones", response_model=EmitidaOut, status_code=201)
async def emitir_liquidacion(
    datos: LiquidacionIn, alcance: AlcanceDep, session: SessionDep
) -> EmitidaOut:
    x = await _hacer(
        liquidaciones.emitir(
            session,
            alcance,
            contribuyente=datos.contribuyente,
            documento=datos.documento,
            objeto=datos.objeto,
            objeto_numero=datos.objeto_numero,
            referencia=datos.referencia,
            renglones=[RenglonIn(r.codigo, r.cantidades, r.vivienda()) for r in datos.renglones],
        )
    )
    return EmitidaOut(id=x.id, numero=numero_visible(x.anio, x.numero))


@router.get("/liquidaciones/{id_liquidacion}", response_model=DetalleLiquidacionOut)
async def ver_liquidacion(
    id_liquidacion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> DetalleLiquidacionOut:
    d = await _hacer(liquidaciones.detalle(session, alcance, id_liquidacion))
    x = d.fila.liquidacion
    return DetalleLiquidacionOut(
        **_liquidacion_out(d.fila).model_dump(),
        codigo_barras=codigo_barras(x.anio, x.numero),
        normas=x.normas,
        motivo_anulacion=x.motivo_anulacion,
        anulada_por=x.anulada_por,
        creada_en=x.creada_en,
        puede_anular=d.puede_anular,
        lineas=[
            LineaLiquidacionOut(
                rubro=GRUPOS[y.grupo],
                nombre=y.nombre,
                importe=y.importe,
                pasos=[PasoOut.model_validate(p) for p in y.pasos],
            )
            for y in d.lineas
        ],
    )


@router.post("/liquidaciones/{id_liquidacion}/anular", status_code=204)
async def anular_liquidacion(
    id_liquidacion: uuid.UUID, datos: AnularIn, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(liquidaciones.anular(session, alcance, id_liquidacion, datos.motivo))
    return Response(status_code=204)


# --- Contribuyentes: informes del sistema actual, solo para consultar --------------------------

TAMANO_INFORME = 5 * 1024 * 1024


class ArchivoInformeIn(BaseModel):
    archivo: Base64Bytes = Field(max_length=TAMANO_INFORME)


class InformeIn(ArchivoInformeIn):
    fecha: date


class RevisionOut(BaseModel):
    tipo: TipoInforme
    fecha: date | None  # la que dice el archivo
    detalle: str
    cantidad: int
    sin_leer: int


class InformeOut(BaseModel):
    id: uuid.UUID
    tipo: TipoInforme
    fecha: date
    detalle: str
    cantidad: int
    sin_leer: int
    subido_por: str
    subido_en: datetime


class ResumenOut(BaseModel):
    inmuebles: int
    cuentas: int
    planes: int
    planes_con_impagas: int


class BuscarIn(BaseModel):
    texto: str = Field(default="", max_length=100)
    solo_con_cuenta: bool = False


class EncontradoOut(BaseModel):
    nomenclatura: str
    titular: str
    domicilio: str
    planes: int
    impagas: int
    con_cuenta: bool


class BusquedaOut(BaseModel):
    filas: list[EncontradoOut]
    hay_mas: bool


class PlanOut(BaseModel):
    numero: int
    nomenclatura: str
    titular: str
    domicilio: str
    emitido_el: date | None
    cuotas: int
    impagas: int
    suscriptor: str
    documento: str
    telefono: str
    correo: str
    al: date  # a qué día es el dato


class PlanesOut(BaseModel):
    total: int
    por_pagina: int
    filas: list[PlanOut]


class InmuebleOut(BaseModel):
    titular: str
    domicilio: str
    barrio: str
    parcela: str
    alta: date | None
    baja: date | None
    al: date


class CuotaOut(BaseModel):
    anio: int
    cuota: int
    importe: Decimal
    bonificacion: Decimal
    vence_el: date | None
    pagada_el: date | None
    plan: str


class FichaOut(BaseModel):
    nomenclatura: str
    inmueble: InmuebleOut | None
    planes: list[PlanOut]
    cuotas: list[CuotaOut]
    cuenta_al: date | None


def _plan_out(x: informes.PlanFechado) -> PlanOut:
    p = x.plan
    return PlanOut(
        numero=p.numero,
        nomenclatura=p.nomenclatura,
        titular=p.titular,
        domicilio=p.domicilio,
        emitido_el=p.emitido_el,
        cuotas=p.cuotas,
        impagas=p.impagas,
        suscriptor=p.suscriptor,
        documento=formatear_cuit(p.documento) if len(p.documento) == 11 else p.documento,
        telefono=p.telefono,
        correo=p.correo,
        al=x.fecha,
    )


@router.get("/informes", response_model=list[InformeOut])
async def listar_informes(alcance: AlcanceDep, session: SessionDep) -> list[InformeOut]:
    return [
        InformeOut.model_validate(x, from_attributes=True)
        for x in await _hacer(informes.listar(session, alcance))
    ]


@router.post("/informes/revisar", response_model=RevisionOut)
async def revisar_informe(
    datos: ArchivoInformeIn, alcance: AlcanceDep, session: SessionDep
) -> RevisionOut:
    x = await _hacer(informes.revisar(session, alcance, datos.archivo))
    return RevisionOut.model_validate(x, from_attributes=True)


@router.post("/informes", response_model=InformeOut, status_code=201)
async def subir_informe(datos: InformeIn, alcance: AlcanceDep, session: SessionDep) -> InformeOut:
    x = await _hacer(informes.subir(session, alcance, datos.archivo, datos.fecha))
    return InformeOut.model_validate(x, from_attributes=True)


@router.delete("/informes/{id_informe}", status_code=204)
async def borrar_informe(
    id_informe: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(informes.borrar(session, alcance, id_informe))
    return Response(status_code=204)


@router.get("/contribuyentes/resumen", response_model=ResumenOut)
async def resumen_contribuyentes(alcance: AlcanceDep, session: SessionDep) -> ResumenOut:
    r = await _hacer(informes.resumen(session, alcance))
    return ResumenOut.model_validate(r, from_attributes=True)


@router.post("/contribuyentes/buscar", response_model=BusquedaOut)
async def buscar_contribuyentes(
    datos: BuscarIn, alcance: AlcanceDep, session: SessionDep
) -> BusquedaOut:
    """Es un POST para que el nombre o el DNI no quede en la dirección ni en los registros."""
    filas, hay_mas = await _hacer(
        informes.buscar(session, alcance, datos.texto, solo_con_cuenta=datos.solo_con_cuenta)
    )
    return BusquedaOut(
        filas=[EncontradoOut.model_validate(x, from_attributes=True) for x in filas],
        hay_mas=hay_mas,
    )


@router.get("/contribuyentes/planes", response_model=PlanesOut)
async def listar_planes(
    alcance: AlcanceDep,
    session: SessionDep,
    solo_impagas: bool = True,
    pagina: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> PlanesOut:
    filas, total = await _hacer(
        informes.listar_planes(session, alcance, solo_impagas=solo_impagas, pagina=pagina)
    )
    return PlanesOut(
        total=total, por_pagina=informes.POR_PAGINA, filas=[_plan_out(x) for x in filas]
    )


@router.get("/contribuyentes/inmuebles/{nomenclatura}", response_model=FichaOut)
async def ficha_de_inmueble(
    nomenclatura: Annotated[str, Path(pattern=r"^(\d{12}|\d{15})$")],
    alcance: AlcanceDep,
    session: SessionDep,
) -> FichaOut:
    f = await _hacer(informes.ficha(session, alcance, nomenclatura))
    i = f.inmueble
    return FichaOut(
        nomenclatura=f.nomenclatura,
        inmueble=None
        if i is None
        else InmuebleOut(
            titular=i.inmueble.titular,
            domicilio=i.inmueble.domicilio,
            barrio=i.inmueble.barrio,
            parcela=i.inmueble.parcela,
            alta=i.inmueble.alta,
            baja=i.inmueble.baja,
            al=i.fecha,
        ),
        planes=[_plan_out(x) for x in f.planes],
        cuotas=[CuotaOut.model_validate(x, from_attributes=True) for x in f.cuotas],
        cuenta_al=f.cuenta_al,
    )


# --- Ficha de cada persona o empresa -----------------------------------------------------------


NomenclaturaPath = Annotated[str, Path(pattern=r"^(\d{12}|\d{15})$")]


class DocumentoIn(BaseModel):
    documento: str = Field(max_length=20)


class TextoIn(BaseModel):
    texto: str = Field(max_length=100)


class IdOut(BaseModel):
    id: uuid.UUID


class PersonaOut(BaseModel):
    nombre: str
    documento: str


class PersonasOut(BaseModel):
    filas: list[PersonaOut]
    hay_mas: bool


class TramiteOut(BaseModel):
    id: uuid.UUID
    numero: str
    fecha: date
    aranceles: list[str]
    contribuyente: str
    objeto: Objeto
    objeto_numero: str
    importe: Decimal
    estado: Estado
    recibo: str | None
    pagada_el: date | None
    medio: str


class PagoCajaOut(BaseModel):
    fecha: date
    recibo: str
    medio: str
    importe: Decimal
    lineas: list[LineaPagoOut]


class InmuebleSuyoOut(BaseModel):
    nomenclatura: str
    titular: str
    domicilio: str
    relaciones: list[str]
    confirmado: bool
    planes: int
    impagas: int
    cuotas: int | None
    sin_pago: int
    ultimo_pago: date | None
    categoria: str


class ComercioOut(BaseModel):
    id: uuid.UUID | None
    numero: str | None
    solicitud_id: uuid.UUID | None
    habilitacion_id: uuid.UUID | None
    nombre: str
    rubro: str
    domicilio: str
    estado: str
    encuadre: str
    desde: date | None
    vence_el: date | None
    baja_el: date | None
    titular: str
    titular_documento: str


class ComerciosOut(BaseModel):
    filas: list[ComercioOut]
    hay_mas: bool


class PropietarioOut(PersonaOut):
    comercios: int
    inmuebles: int


class PropietariosOut(BaseModel):
    filas: list[PropietarioOut]
    hay_mas: bool


class ProveedorOut(BaseModel):
    id: uuid.UUID
    razon_social: str
    estado: str
    desde: date


class MovimientoOut(BaseModel):
    fecha: date
    que: str
    detalle: str
    importe: Decimal | None


class FichaPersonaOut(BaseModel):
    id: uuid.UUID
    nombre: str
    documento: str
    telefonos: list[str]
    correos: list[str]
    inmuebles: list[InmuebleSuyoOut]
    posibles: list[InmuebleSuyoOut]
    planes: list[PlanOut]
    tramites: list[TramiteOut]
    pagos: list[PagoCajaOut]
    comercios: list[ComercioOut]
    proveedor: ProveedorOut | None
    movimientos: list[MovimientoOut]
    puede_confirmar: bool
    ve_deuda: bool


class TitularOut(BaseModel):
    id: uuid.UUID
    nombre: str
    documento: str


class DelInmuebleOut(BaseModel):
    titulares: list[TitularOut]
    tramites: list[TramiteOut]
    comercios: list[ComercioOut]
    puede_confirmar: bool
    ve_deuda: bool


def _documento(clave: str) -> str:
    return formatear_cuit(clave) if len(clave) == 11 else clave


def _tramite_out(t: fichas.Tramite) -> TramiteOut:
    return TramiteOut.model_validate(t, from_attributes=True)


def _comercios_out(filas: list[fichas.Comercio]) -> list[ComercioOut]:
    salida = [ComercioOut.model_validate(x, from_attributes=True) for x in filas]
    for x in salida:
        x.titular_documento = _documento(x.titular_documento)
    return salida


@router.post("/contribuyentes/personas/buscar", response_model=PersonasOut)
async def buscar_personas(datos: TextoIn, alcance: AlcanceDep, session: SessionDep) -> PersonasOut:
    filas, hay_mas = await _hacer(fichas.buscar(session, alcance, datos.texto))
    return PersonasOut(
        filas=[PersonaOut(nombre=p.nombre, documento=_documento(p.documento)) for p in filas],
        hay_mas=hay_mas,
    )


@router.post("/contribuyentes/propietarios", response_model=PropietariosOut)
async def buscar_propietarios(
    datos: TextoIn, alcance: AlcanceDep, session: SessionDep
) -> PropietariosOut:
    """Quienes tienen un comercio; con texto, cualquiera del registro."""
    filas, hay_mas = await _hacer(fichas.propietarios(session, alcance, datos.texto))
    return PropietariosOut(
        filas=[
            PropietarioOut(
                nombre=p.nombre,
                documento=_documento(p.documento),
                comercios=p.comercios,
                inmuebles=p.inmuebles,
            )
            for p in filas
        ],
        hay_mas=hay_mas,
    )


@router.post("/contribuyentes/comercios/buscar", response_model=ComerciosOut)
async def buscar_comercios(
    datos: TextoIn, alcance: AlcanceDep, session: SessionDep
) -> ComerciosOut:
    filas, hay_mas = await _hacer(fichas.buscar_comercios(session, alcance, datos.texto))
    return ComerciosOut(filas=_comercios_out(filas), hay_mas=hay_mas)


@router.post("/contribuyentes/personas/abrir", response_model=IdOut)
async def abrir_ficha(datos: DocumentoIn, alcance: AlcanceDep, session: SessionDep) -> IdOut:
    """Cambia el DNI o CUIT por el identificador de su ficha."""
    return IdOut(id=await _hacer(fichas.abrir(session, alcance, datos.documento)))


@router.get("/contribuyentes/personas/{id_persona}", response_model=FichaPersonaOut)
async def ficha_de_persona(
    id_persona: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> FichaPersonaOut:
    f = await _hacer(fichas.ficha(session, alcance, id_persona))
    return FichaPersonaOut(
        id=f.id,
        nombre=f.nombre,
        documento=_documento(f.documento),
        telefonos=f.telefonos,
        correos=f.correos,
        inmuebles=[InmuebleSuyoOut.model_validate(x, from_attributes=True) for x in f.inmuebles],
        posibles=[InmuebleSuyoOut.model_validate(x, from_attributes=True) for x in f.posibles],
        planes=[_plan_out(x) for x in f.planes],
        tramites=[_tramite_out(x) for x in f.tramites],
        pagos=[
            PagoCajaOut(
                fecha=p.fecha,
                recibo=p.recibo,
                medio=p.medio,
                importe=p.importe,
                lineas=[LineaPagoOut.model_validate(x, from_attributes=True) for x in p.lineas],
            )
            for p in f.pagos
        ],
        comercios=_comercios_out(f.comercios),
        proveedor=None
        if f.proveedor is None
        else ProveedorOut.model_validate(f.proveedor, from_attributes=True),
        movimientos=[MovimientoOut.model_validate(x, from_attributes=True) for x in f.movimientos],
        puede_confirmar=f.puede_confirmar,
        ve_deuda=f.ve_deuda,
    )


@router.put("/contribuyentes/personas/{id_persona}/inmuebles/{nomenclatura}", status_code=204)
async def confirmar_inmueble(
    id_persona: uuid.UUID, nomenclatura: NomenclaturaPath, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(fichas.confirmar_inmueble(session, alcance, id_persona, nomenclatura))
    return Response(status_code=204)


@router.delete("/contribuyentes/personas/{id_persona}/inmuebles/{nomenclatura}", status_code=204)
async def quitar_inmueble(
    id_persona: uuid.UUID, nomenclatura: NomenclaturaPath, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(fichas.quitar_inmueble(session, alcance, id_persona, nomenclatura))
    return Response(status_code=204)


@router.get("/contribuyentes/inmuebles/{nomenclatura}/movimientos", response_model=DelInmuebleOut)
async def movimientos_de_inmueble(
    nomenclatura: NomenclaturaPath, alcance: AlcanceDep, session: SessionDep
) -> DelInmuebleOut:
    d = await _hacer(fichas.del_inmueble(session, alcance, nomenclatura))
    return DelInmuebleOut(
        titulares=[
            TitularOut(id=x.id, nombre=x.nombre, documento=_documento(x.documento))
            for x in d.titulares
        ],
        tramites=[_tramite_out(x) for x in d.tramites],
        comercios=_comercios_out(d.comercios),
        puede_confirmar=d.puede_confirmar,
        ve_deuda=d.ve_deuda,
    )


@router.post("/contribuyentes/inmuebles/{nomenclatura}/titular", response_model=IdOut)
async def cargar_titular(
    nomenclatura: NomenclaturaPath, datos: DocumentoIn, alcance: AlcanceDep, session: SessionDep
) -> IdOut:
    return IdOut(
        id=await _hacer(fichas.cargar_titular(session, alcance, nomenclatura, datos.documento))
    )
