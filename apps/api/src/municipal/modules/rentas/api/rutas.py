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

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.identidad.api.deps import ActorDep
from municipal.modules.rentas.application import servicio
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
)
from municipal.modules.rentas.domain.catalogo import (
    GRUPOS,
    GRUPOS_ARANCEL,
    RentasInvalida,
    leer_multiplicadores,
    leer_numero,
)
from municipal.modules.rentas.infrastructure.models import ConceptoModel, NormaModel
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
    hoy: date


@router.get("/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await _hacer(servicio.acceso(session, alcance))
    return AccesoOut(ve=a.ve, opera=a.opera, configura=a.configura, hoy=servicio.hoy())


class ConfigIn(BaseModel):
    oficina_rentas: str = Field(default="", max_length=12)
    oficinas_consulta: list[str] = Field(default_factory=list, max_length=50)
    redondeo: Redondeo
    orden_baldio: OrdenBaldio


class ConfigOut(ConfigIn):
    oficinas: dict[str, str]
    actualizado_en: datetime
    actualizado_por: str


async def _config_out(session: AsyncSession, alcance: Alcance) -> ConfigOut:
    cfg, oficinas = await _hacer(servicio.configuracion(session, alcance))
    return ConfigOut(
        oficina_rentas=cfg.oficina_rentas,
        oficinas_consulta=list(cfg.oficinas_consulta),
        redondeo=Redondeo(cfg.redondeo),
        orden_baldio=OrdenBaldio(cfg.orden_baldio),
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
        es_arancel=c.grupo in GRUPOS_ARANCEL,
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


class ArancelIn(BaseModel):
    fecha: date
    codigo: str = Field(max_length=60)
    cantidades: list[str] = Field(default_factory=list, max_length=5)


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
    sin_confirmar: list[str]


def _calculo_out(c: Calculo) -> CalculoOut:
    r = c.resultado
    return CalculoOut(
        titulo=r.titulo,
        total=r.total,
        pasos=[PasoOut(detalle=p.detalle, importe=p.importe, articulo=p.articulo) for p in r.pasos],
        avisos=r.avisos,
        normas=c.normas,
        sin_confirmar=c.sin_confirmar,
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
            servicio.calcular_arancel(session, alcance, datos.fecha, datos.codigo, datos.cantidades)
        )
    )
