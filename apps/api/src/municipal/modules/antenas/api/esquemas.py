from __future__ import annotations

import base64
import binascii
import uuid
from collections.abc import Awaitable
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from municipal.modules.antenas.application import comun, cuenta, registro
from municipal.modules.antenas.domain.planilla import Fila
from municipal.modules.antenas.domain.reglas import (
    ETIQUETA_LUGAR,
    ETIQUETA_TIPO,
    AntenaInvalida,
    Lugar,
    Modalidad,
    SistemaInteres,
    Tipo,
    formatear_cuit,
)
from municipal.modules.antenas.infrastructure.models import (
    AntenaModel,
    InspeccionModel,
    TitularModel,
)
from municipal.modules.rentas.application.servicio import NoExiste as NoExisteEnRentas
from municipal.modules.rentas.domain.catalogo import RentasInvalida

MAX_BASE64 = 12_000_000


async def hacer[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except (comun.NoExiste, NoExisteEnRentas) as exc:
        raise HTTPException(404, str(exc)) from exc
    except comun.SinPermisoAntenas as exc:
        raise HTTPException(403, str(exc)) from exc
    except (AntenaInvalida, RentasInvalida) as exc:
        raise HTTPException(422, str(exc)) from exc


class Desde(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Lo que llega ------------------------------------------------------------------------------


class ArchivoIn(BaseModel):
    nombre: str = Field(max_length=300)
    contenido_base64: str = Field(max_length=MAX_BASE64)

    def contenido(self) -> bytes:
        try:
            return base64.b64decode(self.contenido_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(422, "Un archivo llegó dañado. Probá de nuevo.") from exc

    def recibido(self) -> registro.Recibido:
        return registro.Recibido(self.nombre, self.contenido())


class TitularIn(BaseModel):
    cuit: str = Field(max_length=20)
    nombre: str = Field(max_length=400)
    domicilio: str = Field(default="", max_length=600)
    correo: str = Field(default="", max_length=300)
    telefono: str = Field(default="", max_length=60)
    contacto: str = Field(default="", max_length=400)


class AntenaIn(BaseModel):
    titular_id: uuid.UUID
    tipo: Tipo | Literal[""] = ""
    lugar: Lugar | Literal[""] = ""
    altura: Decimal | None = Field(default=None, max_digits=6, decimal_places=2)
    equipos: int | None = Field(default=None, le=100_000)
    domicilio: str = Field(max_length=600)
    nomenclatura: str = Field(default="", max_length=30)
    latitud: Decimal | None = None
    longitud: Decimal | None = None
    codigo_empresa: str = Field(default="", max_length=120)
    presupuesto: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)
    observaciones: str = Field(default="", max_length=2000)

    def datos(self) -> dict[str, Any]:
        return self.model_dump(exclude={"titular_id", "existente", "desde"})


class AntenaNuevaIn(AntenaIn):
    existente: bool = False
    desde: date | None = None


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=600)


class ControlIn(BaseModel):
    id: uuid.UUID
    cumple: bool


class InspeccionIn(BaseModel):
    fecha: date
    inspector: str = Field(max_length=240)
    controles: list[ControlIn] = Field(max_length=100)
    observaciones: str = Field(default="", max_length=4000)
    subsanar_hasta: date | None = None
    archivos: list[ArchivoIn] = Field(default=[], max_length=registro.MAX_ARCHIVOS)


class DeudaIn(BaseModel):
    anio: int
    importe: Decimal = Field(max_digits=18, decimal_places=2)
    al: date
    aclaracion: str = Field(default="", max_length=400)


class CargosIn(BaseModel):
    cargos: list[uuid.UUID] = Field(min_length=1, max_length=100)


class PlanIn(CargosIn):
    modalidad: Modalidad
    cuotas: int = Field(default=1, ge=1, le=60)
    primera: date | None = None


class PlanNuevoIn(PlanIn):
    total: Decimal = Field(max_digits=18, decimal_places=2)


class RenglonIn(BaseModel):
    id: uuid.UUID | None = None
    texto: str = Field(max_length=400)
    activo: bool = True
    obligatorio: bool = True

    def renglon(self) -> comun.Renglon:
        return comun.Renglon(self.id, self.texto, self.activo, self.obligatorio)


class AjustesIn(Desde):
    oficina: str = Field(max_length=12)
    oficinas_consulta: list[str] = Field(max_length=50)
    empresa: str = Field(max_length=240)
    empresa_carga: bool
    empresa_carga_existentes: bool
    empresa_inspecciona: bool
    empresa_emite: bool
    empresa_planes: bool
    empresa_deuda: bool
    empresa_habilita: bool
    empresa_anula: bool
    vence_mes: int
    vence_dia: int
    dias_boleta: int
    dias_boleta_vencida: int
    alta_paga_anual: bool
    altura_corte: Decimal = Field(max_digits=6, decimal_places=2)
    torre_azotea: str = Field(max_length=60)
    azotea_vivienda: str = Field(max_length=60)
    cuotas_maximas: int
    dias_primera_cuota: int
    sistema_interes: SistemaInteres
    plan_solo_vencidas: bool
    exige_inspeccion: bool
    dias_subsanar: int


class ConfiguracionIn(BaseModel):
    ajustes: AjustesIn
    documentos: list[RenglonIn] = Field(max_length=50)
    controles: list[RenglonIn] = Field(max_length=50)


# --- Lo que sale -------------------------------------------------------------------------------


class AccesoOut(BaseModel):
    ve: bool
    empresa: str
    es_empresa: bool
    configura: bool
    elige_oficinas: bool
    carga: bool
    carga_existentes: bool
    inspecciona: bool
    emite: bool
    planes: bool
    deuda: bool
    habilita: bool
    anula: bool
    falta_oficina: bool


def acceso_out(a: comun.Acceso) -> AccesoOut:
    return AccesoOut(
        ve=a.ve,
        empresa=a.config.empresa,
        es_empresa=a.empresa and not a.municipio,
        configura=a.municipio,
        elige_oficinas=a.admin,
        carga=a.carga,
        carga_existentes=a.carga_existentes,
        inspecciona=a.inspecciona,
        emite=a.emite,
        planes=a.planes,
        deuda=a.deuda,
        habilita=a.habilita,
        anula=a.anula,
        falta_oficina=a.municipio and not a.oficina,
    )


class PanelOut(BaseModel):
    acceso: AccesoOut
    cantidades: dict[str, int]
    deuda_vencida: Decimal
    cobrado: Decimal
    planes_atrasados: int


class OficinaOut(Desde):
    codigo: str
    nombre: str


class RenglonOut(BaseModel):
    id: uuid.UUID
    texto: str
    activo: bool
    obligatorio: bool = True


class OpcionOut(BaseModel):
    valor: str
    etiqueta: str


class ConfiguracionOut(BaseModel):
    ajustes: AjustesIn
    documentos: list[RenglonOut]
    controles: list[RenglonOut]
    oficinas: list[OficinaOut]
    importes: list[OpcionOut]  # los de la OTA que se pueden elegir
    elige_oficinas: bool
    actualizado_en: datetime
    actualizado_por: str


class TitularOut(BaseModel):
    id: uuid.UUID
    cuit: str
    nombre: str
    domicilio: str
    correo: str
    telefono: str
    contacto: str


def titular_out(t: TitularModel) -> TitularOut:
    return TitularOut(
        id=t.id,
        cuit=formatear_cuit(t.cuit),
        nombre=t.nombre,
        domicilio=t.domicilio,
        correo=t.correo,
        telefono=t.telefono,
        contacto=t.contacto,
    )


class FilaTitularOut(TitularOut):
    antenas: int
    vencida: Decimal


class AntenaOut(Desde):
    id: uuid.UUID
    numero: int
    titular_id: uuid.UUID
    estado: str
    tipo: str
    tipo_etiqueta: str
    lugar: str
    lugar_etiqueta: str
    altura: Decimal | None
    equipos: int | None
    domicilio: str
    nomenclatura: str
    latitud: Decimal | None
    longitud: Decimal | None
    codigo_empresa: str
    presupuesto: Decimal | None
    observaciones: str
    existente: bool
    habilitada_el: date | None
    baja_el: date | None
    motivo_baja: str
    actualizado_en: datetime
    actualizado_por: str


def antena_out(x: AntenaModel) -> AntenaOut:
    campos = {k: getattr(x, k) for k in AntenaOut.model_fields if not k.endswith("_etiqueta")}
    return AntenaOut(
        **campos,
        tipo_etiqueta=ETIQUETA_TIPO[Tipo(x.tipo)] if x.tipo else "",
        lugar_etiqueta=ETIQUETA_LUGAR[Lugar(x.lugar)] if x.lugar else "",
    )


class FilaAntenaOut(BaseModel):
    antena: AntenaOut
    titular: str
    falta: list[str]
    vencida: Decimal
    ultima_inspeccion: date | None
    conforme: bool | None
    inspeccionada: bool


class PuntoOut(BaseModel):
    id: uuid.UUID
    numero: int
    codigo: str
    titular: str
    domicilio: str
    lat: float  # solo para dibujar el mapa
    lng: float


class ListaOut(BaseModel):
    filas: list[FilaAntenaOut]
    total: int
    por_pagina: int
    puntos: list[PuntoOut]


def lista_out(r: registro.Lista) -> ListaOut:
    return ListaOut(
        filas=[
            FilaAntenaOut(
                antena=antena_out(f.antena),
                titular=f.titular.nombre,
                falta=f.falta,
                vencida=f.vencida,
                ultima_inspeccion=None if f.ultima is None else f.ultima.fecha,
                conforme=None if f.ultima is None else f.ultima.conforme,
                inspeccionada=f.inspeccionada,
            )
            for f in r.filas
        ],
        total=r.total,
        por_pagina=registro.POR_PAGINA,
        puntos=[
            PuntoOut(
                id=f.antena.id,
                numero=f.antena.numero,
                codigo=f.antena.codigo_empresa,
                titular=f.titular.nombre,
                domicilio=f.antena.domicilio,
                lat=float(f.antena.latitud),
                lng=float(f.antena.longitud),
            )
            for f in r.todas
            if f.antena.latitud is not None and f.antena.longitud is not None
        ],
    )


class BoletaBreveOut(BaseModel):
    id: uuid.UUID
    numero: str
    fecha: date
    vence_el: date
    importe: Decimal
    estado: str
    recibo: str | None
    cobrada_el: date | None


def boleta_out(b: cuenta.Boleta) -> BoletaBreveOut:
    x = b.liquidacion
    return BoletaBreveOut(
        id=x.id,
        numero=b.numero,
        fecha=x.fecha,
        vence_el=x.vence_el,
        importe=x.importe,
        estado=b.estado.value,
        recibo=b.recibo,
        cobrada_el=b.cobrada_el,
    )


class CargoOut(BaseModel):
    id: uuid.UUID
    antena_id: uuid.UUID
    antena: int
    tipo: str
    anio: int
    detalle: str
    importe: Decimal
    interes: Decimal
    total: Decimal
    vence_el: date | None
    estado: str
    plan_id: uuid.UUID | None
    plan: str | None
    boleta: BoletaBreveOut | None
    motivo_anulacion: str
    pasos: list[dict[str, str | None]]


def cargo_out(c: cuenta.CargoLeido, numeros: dict[uuid.UUID, int]) -> CargoOut:
    x = c.cargo
    return CargoOut(
        id=x.id,
        antena_id=x.antena_id,
        antena=numeros.get(x.antena_id, 0),
        tipo=x.tipo,
        anio=x.anio,
        detalle=x.detalle,
        importe=x.importe,
        interes=c.interes,
        total=c.total,
        vence_el=x.vence_el,
        estado=c.estado.value,
        plan_id=x.plan_id,
        plan=c.plan,
        boleta=None if c.boleta is None else boleta_out(c.boleta),
        motivo_anulacion=x.motivo_anulacion,
        pasos=x.pasos,
    )


class PlanBreveOut(BaseModel):
    id: uuid.UUID
    numero: str
    fecha: date
    modalidad: str
    situacion: str
    cuotas: int
    pagadas: int
    total: Decimal


def plan_breve(p: cuenta.PlanLeido) -> PlanBreveOut:
    return PlanBreveOut(
        id=p.plan.id,
        numero=p.numero,
        fecha=p.plan.fecha,
        modalidad=p.plan.modalidad,
        situacion=p.situacion,
        cuotas=len(p.cuotas),
        pagadas=sum(c.pagada for c in p.cuotas),
        total=sum((c.importe for c in p.cuotas), Decimal("0.00")),
    )


class FichaTitularOut(BaseModel):
    titular: TitularOut
    acceso: AccesoOut
    antenas: list[AntenaOut]
    cargos: list[CargoOut]
    planes: list[PlanBreveOut]
    boletas: list[BoletaBreveOut]
    vencida: Decimal
    solo_vencidas: bool
    cuotas_maximas: int
    dias_primera_cuota: int


class ArchivoOut(Desde):
    id: uuid.UUID
    nombre: str
    tipo: str
    subido_en: datetime
    subido_por: str


class PapelOut(BaseModel):
    id: uuid.UUID
    nombre: str
    obligatorio: bool
    archivo: ArchivoOut | None


class InspeccionOut(BaseModel):
    id: uuid.UUID
    fecha: date
    inspector: str
    conforme: bool
    subsanar_hasta: date | None
    controles: list[dict[str, Any]]
    observaciones: str
    archivos: list[ArchivoOut]


def inspeccion_out(i: InspeccionModel, archivos: list[ArchivoOut]) -> InspeccionOut:
    return InspeccionOut(
        id=i.id,
        fecha=i.fecha,
        inspector=i.inspector,
        conforme=i.conforme,
        subsanar_hasta=i.subsanar_hasta,
        controles=i.controles,
        observaciones=i.observaciones,
        archivos=archivos,
    )


class FichaAntenaOut(BaseModel):
    antena: AntenaOut
    titular: TitularOut
    acceso: AccesoOut
    falta: list[str]
    papeles: list[PapelOut]
    inspecciones: list[InspeccionOut]
    controles: list[RenglonOut]
    cargos: list[CargoOut]
    faltan_para_habilitar: list[str]
    aviso_anual: str
    anual_cargada: bool
    habilitacion_liquidada: bool
    dias_subsanar: int
    archivo_max_mb: int


class RenglonAnualOut(BaseModel):
    id: uuid.UUID
    antena: int
    titular: str
    domicilio: str
    importe: Decimal | None
    problema: str


class AnualOut(BaseModel):
    anio: int
    vence_el: date
    total: Decimal
    ya_liquidadas: int
    renglones: list[RenglonAnualOut]


def anual_out(r: cuenta.Anual) -> AnualOut:
    return AnualOut(
        anio=r.anio,
        vence_el=r.vence_el,
        total=r.total,
        ya_liquidadas=r.ya_liquidadas,
        renglones=[
            RenglonAnualOut(
                id=x.antena.id,
                antena=x.antena.numero,
                titular=x.titular,
                domicilio=x.antena.domicilio,
                importe=x.importe,
                problema=x.problema,
            )
            for x in r.renglones
        ],
    )


class CuotaCalculadaOut(Desde):
    numero: int
    vence_el: date
    capital: Decimal
    interes: Decimal
    importe: Decimal


class PropuestaOut(BaseModel):
    capital: Decimal
    interes_mora: Decimal
    quita: Decimal
    tasa: Decimal
    total: Decimal
    cuotas: list[CuotaCalculadaOut]
    boletas: list[str]  # las que se anulan


class CuotaOut(CuotaCalculadaOut):
    id: uuid.UUID
    pagada: bool
    vencida: bool
    boleta: BoletaBreveOut | None


class PlanOut(BaseModel):
    plan: PlanBreveOut
    titular: TitularOut
    capital: Decimal
    interes_mora: Decimal
    quita: Decimal
    tasa: Decimal
    sistema_interes: str
    motivo_baja: str
    baja_el: date | None
    creado_por: str
    deuda: list[str]
    cuotas: list[CuotaOut]
    puede_emitir: bool
    puede_baja: bool


class PasoOut(BaseModel):
    detalle: str
    importe: Decimal | None = None
    articulo: str = ""


class LineaOut(BaseModel):
    nombre: str
    importe: Decimal
    pasos: list[PasoOut]


class BoletaOut(BoletaBreveOut):
    titular: TitularOut
    referencia: str
    nomenclatura: str
    normas: str
    motivo_anulacion: str
    creada_por: str
    creada_en: datetime
    codigo_barras: str
    lineas: list[LineaOut]
    puede_anular: bool


class FilaPlanillaOut(BaseModel):
    renglon: int
    titular: str
    codigo: str
    domicilio: str
    tipo: str
    altura: Decimal | None
    problemas: list[str]


def fila_planilla(f: Fila) -> FilaPlanillaOut:
    return FilaPlanillaOut(
        renglon=f.renglon,
        titular=f.titular,
        codigo=f.codigo,
        domicilio=f.domicilio,
        tipo=ETIQUETA_TIPO[f.tipo] if f.tipo else "",
        altura=f.altura,
        problemas=f.problemas,
    )


class ImportacionOut(BaseModel):
    nuevas: list[FilaPlanillaOut]
    repetidas: int
    con_problemas: list[FilaPlanillaOut]
    contribuyentes_nuevos: int


class IdOut(BaseModel):
    id: uuid.UUID
