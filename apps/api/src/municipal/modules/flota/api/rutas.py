"""API de Flota: padrón, alta, ficha y legajo, documentos, lecturas, choferes, fotos, QR,
importaciones, pedidos de mantenimiento y configuración.

Los permisos se controlan en `servicio`; acá solo se traducen sus errores. Los archivos viajan en
base64 dentro del JSON, como en el resto de 1908. La ficha pública del QR
(`/api/v1/publico/flota/{codigo}`) muestra solo lo mínimo.
"""

from __future__ import annotations

import base64
import binascii
import io
import uuid
from collections.abc import Awaitable
from datetime import date, datetime
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.bancos.domain.planilla import leer_planilla
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.flota.application import servicio
from municipal.modules.flota.application.servicio import (
    AltaIn,
    DatosItem,
    FiltrosPadron,
    NoExiste,
    Repetido,
    SinPermisoFlota,
)
from municipal.modules.flota.domain.catalogo import ClaseCatalogo
from municipal.modules.flota.domain.importacion import (
    CAMPOS_PATRIMONIAL,
    CAMPOS_POLIZA,
    ETIQUETA_CAMPO,
    fila_mapeada,
    sugerir_mapeo,
)
from municipal.modules.flota.domain.reglas import (
    ETIQUETA_DOCUMENTO,
    EstadoPedido,
    EstadoUnidad,
    FlotaInvalida,
    Prioridad,
    TipoDocumento,
    TipoEvidencia,
    estado_documento,
    mostrar_dominio,
)
from municipal.modules.flota.infrastructure.models import (
    CatalogoModel,
    PedidoModel,
    UnidadModel,
)
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/flota", tags=["flota"])
router_publico = APIRouter(prefix="/api/v1/publico/flota", tags=["flota"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
# Base64 de un archivo de hasta 10 MB (+ un tercio de la codificación).
MAX_BASE64 = 14_000_000


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]


async def _hacer[T](coro: Awaitable[T]) -> T:
    try:
        return await coro
    except NoExiste as exc:
        raise HTTPException(404, str(exc)) from exc
    except SinPermisoFlota as exc:
        raise HTTPException(403, str(exc)) from exc
    except Repetido as exc:
        raise HTTPException(409, str(exc)) from exc
    except FlotaInvalida as exc:
        raise HTTPException(422, str(exc)) from exc


def _bytes(b64: str | None) -> bytes | None:
    if not b64:
        return None
    try:
        return base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "El archivo llegó dañado. Probá de nuevo.") from exc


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


class ConfigOut(BaseModel):
    oficina_flota: str
    oficinas_consulta: list[str]
    dias_aviso: dict[str, int]
    criticos: list[str]
    fuente_seguro: bool
    telefono_contacto: str
    items_poliza: int
    documentos: dict[str, str]
    # Oficinas del municipio (código → nombre) para elegir la de Flota y las de consulta.
    oficinas: dict[str, str]
    actualizado_en: datetime
    actualizado_por: str


class ConfigIn(BaseModel):
    oficina_flota: str = Field(default="", max_length=12)
    oficinas_consulta: list[str] = Field(default_factory=list, max_length=50)
    dias_aviso: dict[str, int] = Field(default_factory=dict)
    criticos: list[str] = Field(default_factory=list, max_length=10)
    fuente_seguro: bool = True
    telefono_contacto: str = Field(default="", max_length=40)


async def _config_out(session: AsyncSession) -> ConfigOut:
    cfg = await servicio.configuracion(session)
    return ConfigOut(
        oficina_flota=cfg.oficina_flota,
        oficinas_consulta=list(cfg.oficinas_consulta),
        dias_aviso=dict(cfg.dias_aviso),
        criticos=list(cfg.criticos),
        fuente_seguro=cfg.fuente_seguro,
        telefono_contacto=cfg.telefono_contacto,
        items_poliza=await servicio.items_poliza(session),
        documentos={t.value: e for t, e in ETIQUETA_DOCUMENTO.items()},
        oficinas={
            o.codigo: o.nombre
            for o in await expedientes.listar_oficinas(session)
            if o.activa or o.codigo == cfg.oficina_flota or o.codigo in cfg.oficinas_consulta
        },
        actualizado_en=cfg.actualizado_en,
        actualizado_por=cfg.actualizado_por,
    )


@router.get("/configuracion", response_model=ConfigOut)
async def ver_configuracion(alcance: AlcanceDep, session: SessionDep) -> ConfigOut:
    await _hacer(servicio._exigir_ve(session, alcance))
    return await _config_out(session)


@router.put("/configuracion", response_model=ConfigOut)
async def guardar_configuracion(
    cuerpo: ConfigIn, alcance: AlcanceDep, session: SessionDep
) -> ConfigOut:
    await _hacer(
        servicio.actualizar_configuracion(
            session,
            alcance,
            oficina_flota=cuerpo.oficina_flota,
            oficinas_consulta=cuerpo.oficinas_consulta,
            dias_aviso=cuerpo.dias_aviso,
            criticos=cuerpo.criticos,
            fuente_seguro=cuerpo.fuente_seguro,
            telefono_contacto=cuerpo.telefono_contacto,
        )
    )
    return await _config_out(session)


# --- Sedes, áreas y tipos ----------------------------------------------------------------------

_CLASES = {"sedes": ClaseCatalogo.SEDE, "areas": ClaseCatalogo.AREA, "tipos": ClaseCatalogo.TIPO}
ClaseRuta = Literal["sedes", "areas", "tipos"]


class ItemOut(BaseModel):
    id: uuid.UUID
    codigo: str
    nombre: str
    sigla: str  # sede: 3, tipo: 2 (van en el código interno FL-<SEDE>-<TIPO>-NNN); área: vacía
    activo: bool
    orden: int
    unidades: int  # cuántas unidades lo usan (no se puede borrar si es > 0)


class ItemIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)
    sigla: str = Field(default="", max_length=3)
    activo: bool = True
    orden: int = Field(default=0, ge=0, le=9999)


def _item(it: CatalogoModel, uso: int = 0) -> ItemOut:
    return ItemOut(
        id=it.id,
        codigo=it.codigo,
        nombre=it.nombre,
        sigla=it.sigla,
        activo=it.activo,
        orden=it.orden,
        unidades=uso,
    )


def _datos(c: ItemIn) -> DatosItem:
    return DatosItem(nombre=c.nombre, sigla=c.sigla, activo=c.activo, orden=c.orden)


@router.get("/configuracion/{clase}", response_model=list[ItemOut])
async def lista_catalogo(
    clase: ClaseRuta, alcance: AlcanceDep, session: SessionDep
) -> list[ItemOut]:
    filas = await _hacer(servicio.listar_catalogo(session, alcance, _CLASES[clase]))
    return [_item(it, uso) for it, uso in filas]


@router.post("/configuracion/{clase}", response_model=ItemOut, status_code=201)
async def crear_item(
    clase: ClaseRuta, cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep
) -> ItemOut:
    return _item(
        await _hacer(servicio.crear_item(session, alcance, _CLASES[clase], _datos(cuerpo)))
    )


@router.put("/configuracion/{clase}/{id_item}", response_model=ItemOut)
async def editar_item(
    clase: ClaseRuta, id_item: uuid.UUID, cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep
) -> ItemOut:
    it = await _hacer(
        servicio.editar_item(session, alcance, _CLASES[clase], id_item, _datos(cuerpo))
    )
    return _item(it)


@router.delete("/configuracion/{clase}/{id_item}", status_code=204)
async def borrar_item(
    clase: ClaseRuta, id_item: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(servicio.eliminar_item(session, alcance, _CLASES[clase], id_item))
    return Response(status_code=204)


# --- Padrón ------------------------------------------------------------------------------------


class UnidadOut(BaseModel):
    id: uuid.UUID
    codigo_qr: str
    codigo: str | None
    dominio: str | None
    dominio_visible: str
    estado: str
    tipo: str
    tipo_nombre: str
    marca: str
    modelo: str
    anio: int | None
    color: str
    nro_motor: str
    nro_chasis: str
    titular: str
    sede: str
    area_asignada: str
    criticidad: str
    tipo_medidor: str
    padre_id: uuid.UUID | None
    foto_principal_id: uuid.UUID | None
    creada_en: datetime


def _unidad(u: UnidadModel, tipos: dict[str, str]) -> UnidadOut:
    return UnidadOut(
        id=u.id,
        codigo_qr=u.codigo_qr,
        codigo=u.codigo,
        dominio=u.dominio,
        dominio_visible=mostrar_dominio(u.dominio),
        estado=u.estado,
        tipo=u.tipo,
        tipo_nombre=tipos.get(u.tipo, u.tipo),
        marca=u.marca,
        modelo=u.modelo,
        anio=u.anio,
        color=u.color,
        nro_motor=u.nro_motor,
        nro_chasis=u.nro_chasis,
        titular=u.titular,
        sede=u.sede,
        area_asignada=u.area_asignada,
        criticidad=u.criticidad,
        tipo_medidor=u.tipo_medidor,
        padre_id=u.padre_id,
        foto_principal_id=u.foto_principal_id,
        creada_en=u.creada_en,
    )


class LecturaOut(BaseModel):
    id: uuid.UUID
    fecha: datetime
    valor: int
    medidor: str
    origen: str
    evidencia_id: uuid.UUID | None
    registrado_por: str


class FilaPadronOut(BaseModel):
    unidad: UnidadOut
    semaforo: str
    no_debe_salir: list[str]
    documentos: dict[str, str]  # tipo -> estado del que manda
    ultima_lectura: LecturaOut | None


def _lectura(lec: object) -> LecturaOut:
    return LecturaOut.model_validate(lec, from_attributes=True)


@router.get("/unidades", response_model=list[FilaPadronOut])
async def padron(
    alcance: AlcanceDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=40)] = "",
    sede: Annotated[str, Query(max_length=120)] = "",
    tipo: Annotated[str, Query(max_length=20)] = "",
    area: Annotated[str, Query(max_length=120)] = "",
    estado: Annotated[str, Query(pattern="^(|BORRADOR|ACTIVA|INOPERATIVA|BAJA)$")] = "",
    semaforo: Annotated[str, Query(pattern="^(|ROJO|AMARILLO|VERDE|GRIS)$")] = "",
) -> list[FilaPadronOut]:
    filtros = FiltrosPadron(sede=sede, tipo=tipo, area=area, estado=estado, semaforo=semaforo, q=q)
    filas = await _hacer(servicio.padron(session, alcance, filtros))
    tipos = await servicio.nombres_tipo(session)
    return [
        FilaPadronOut(
            unidad=_unidad(f.unidad, tipos),
            semaforo=f.resumen.semaforo,
            no_debe_salir=[t.value for t in f.resumen.no_debe_salir],
            documentos={t.value: e.value for t, e in f.resumen.estados.items()},
            ultima_lectura=_lectura(f.ultima_lectura) if f.ultima_lectura else None,
        )
        for f in filas
    ]


class OpcionesOut(BaseModel):
    sedes: list[str]
    areas: list[str]
    tipos: list[ItemOut]
    documentos: dict[str, str]
    estados: list[str]


@router.get("/opciones", response_model=OpcionesOut)
async def opciones(alcance: AlcanceDep, session: SessionDep) -> OpcionesOut:
    """Lo que ofrecen los formularios: solo los ítems activos de la configuración."""
    sedes = await _hacer(servicio.listar_catalogo(session, alcance, ClaseCatalogo.SEDE))
    areas = await servicio.listar_catalogo(session, alcance, ClaseCatalogo.AREA)
    tipos = await servicio.listar_catalogo(session, alcance, ClaseCatalogo.TIPO)
    return OpcionesOut(
        sedes=[it.nombre for it, _ in sedes if it.activo],
        areas=[it.nombre for it, _ in areas if it.activo],
        tipos=[_item(it, u) for it, u in tipos if it.activo],
        documentos={t.value: e for t, e in ETIQUETA_DOCUMENTO.items()},
        estados=[e.value for e in EstadoUnidad],
    )


# --- Alta y borradores -------------------------------------------------------------------------


class FotoIn(BaseModel):
    tipo: TipoEvidencia
    contenido_base64: str = Field(max_length=MAX_BASE64)


class AltaBody(BaseModel):
    clave: str = Field(min_length=8, max_length=80)
    dominio: str = Field(default="", max_length=20)
    tipo: str = Field(default="", max_length=120)
    sede: str = Field(default="", max_length=120)
    datos: dict[str, str] = Field(default_factory=dict)
    lectura: int | None = Field(default=None, ge=0, le=99_999_999)
    fotos: list[FotoIn] = Field(default_factory=list, max_length=8)


class AltaOut(BaseModel):
    unidad: UnidadOut
    creada: bool
    repetido: bool


@router.post("/alta", response_model=AltaOut)
async def alta(cuerpo: AltaBody, alcance: AlcanceDep, session: SessionDep) -> AltaOut:
    fotos = [(f.tipo, _bytes(f.contenido_base64) or b"") for f in cuerpo.fotos]
    envio = AltaIn(
        clave=cuerpo.clave,
        dominio=cuerpo.dominio,
        tipo=cuerpo.tipo,
        sede=cuerpo.sede,
        datos={k: str(v)[:120] for k, v in cuerpo.datos.items()},
        lectura=cuerpo.lectura,
        fotos=fotos,
    )
    r = await _hacer(servicio.alta(session, alcance, envio))
    return AltaOut(
        unidad=_unidad(r.unidad, await servicio.nombres_tipo(session)),
        creada=r.creada,
        repetido=r.repetido,
    )


class ProcedenciaOut(BaseModel):
    origen: str
    confianza: int
    confirmado: bool


class BorradorOut(BaseModel):
    unidad: UnidadOut
    procedencias: dict[str, ProcedenciaOut]
    fotos: int


def _procs(procs: dict[str, object]) -> dict[str, ProcedenciaOut]:
    return {c: ProcedenciaOut.model_validate(p, from_attributes=True) for c, p in procs.items()}


@router.get("/borradores", response_model=list[BorradorOut])
async def borradores(alcance: AlcanceDep, session: SessionDep) -> list[BorradorOut]:
    filas = await _hacer(servicio.borradores(session, alcance))
    tipos = await servicio.nombres_tipo(session)
    return [
        BorradorOut(unidad=_unidad(u, tipos), procedencias=_procs(dict(p)), fotos=n)
        for u, p, n in filas
    ]


class ConfirmarIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class ConfirmacionOut(BaseModel):
    id_unidad: uuid.UUID
    ok: bool
    codigo: str | None
    error: str


@router.post("/borradores/confirmar", response_model=list[ConfirmacionOut])
async def confirmar(
    cuerpo: ConfirmarIn, alcance: AlcanceDep, session: SessionDep
) -> list[ConfirmacionOut]:
    res = await _hacer(servicio.confirmar(session, alcance, cuerpo.ids))
    return [
        ConfirmacionOut(id_unidad=r.id_unidad, ok=r.ok, codigo=r.codigo, error=r.error) for r in res
    ]


# --- Ficha y legajo ----------------------------------------------------------------------------


class DocumentoOut(BaseModel):
    id: uuid.UUID
    tipo: str
    tipo_nombre: str
    emisor: str
    referencia: str
    fecha_vencimiento: date | None
    estado: str
    vigente: bool  # es el que manda para su tipo
    evidencia_id: uuid.UUID | None
    origen: str
    creado_en: datetime
    creado_por: str


class EvidenciaOut(BaseModel):
    id: uuid.UUID
    tipo: str
    content_type: str
    tamano: int
    fecha: datetime
    subida_por: str


class LegajoOut(BaseModel):
    id: uuid.UUID
    fecha: datetime
    tipo: str
    detalle: str
    por: str


class AsignacionOut(BaseModel):
    id: uuid.UUID
    nombre: str
    telefono: str
    desde: date
    hasta: date | None


class RefOut(BaseModel):
    id: uuid.UUID
    codigo: str | None
    dominio_visible: str
    estado: str


class PedidoOut(BaseModel):
    id: uuid.UUID
    numero: str
    unidad: RefOut
    descripcion: str
    origen: str
    prioridad: str
    estado: str
    reportado_por: str
    evidencias: list[str]
    creado_en: datetime
    actualizado_en: datetime | None
    actualizado_por: str


def _ref(u: UnidadModel) -> RefOut:
    return RefOut(
        id=u.id, codigo=u.codigo, dominio_visible=mostrar_dominio(u.dominio), estado=u.estado
    )


def _pedido(p: PedidoModel, u: UnidadModel) -> PedidoOut:
    return PedidoOut(
        id=p.id,
        numero=p.numero,
        unidad=_ref(u),
        descripcion=p.descripcion,
        origen=p.origen,
        prioridad=p.prioridad,
        estado=p.estado,
        reportado_por=p.reportado_por,
        evidencias=list(p.evidencias),
        creado_en=p.creado_en,
        actualizado_en=p.actualizado_en,
        actualizado_por=p.actualizado_por,
    )


class FichaOut(BaseModel):
    unidad: UnidadOut
    url_qr: str
    semaforo: str
    no_debe_salir: list[str]
    procedencias: dict[str, ProcedenciaOut]
    documentos: list[DocumentoOut]
    lecturas: list[LecturaOut]
    evidencias: list[EvidenciaOut]
    legajo: list[LegajoOut]
    asignaciones: list[AsignacionOut]
    padre: RefOut | None
    hijos: list[RefOut]
    pedidos: list[PedidoOut]


@router.get("/unidades/{id_unidad}", response_model=FichaOut)
async def ver_ficha(id_unidad: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> FichaOut:
    f = await _hacer(servicio.ficha(session, alcance, id_unidad))
    cfg = await servicio.configuracion(session)
    tipos = await servicio.nombres_tipo(session)
    hoy = servicio.hoy()

    def doc(d: object) -> DocumentoOut:
        tipo = TipoDocumento(d.tipo)  # type: ignore[attr-defined]
        return DocumentoOut(
            id=d.id,  # type: ignore[attr-defined]
            tipo=tipo.value,
            tipo_nombre=ETIQUETA_DOCUMENTO[tipo],
            emisor=d.emisor,  # type: ignore[attr-defined]
            referencia=d.referencia,  # type: ignore[attr-defined]
            fecha_vencimiento=d.fecha_vencimiento,  # type: ignore[attr-defined]
            estado=estado_documento(
                d.fecha_vencimiento,  # type: ignore[attr-defined]
                hoy=hoy,
                dias_aviso=int(cfg.dias_aviso.get(tipo.value, 30)),
            ).value,
            vigente=str(d.id) in f.resumen.vigentes,  # type: ignore[attr-defined]
            evidencia_id=d.evidencia_id,  # type: ignore[attr-defined]
            origen=d.origen,  # type: ignore[attr-defined]
            creado_en=d.creado_en,  # type: ignore[attr-defined]
            creado_por=d.creado_por,  # type: ignore[attr-defined]
        )

    return FichaOut(
        unidad=_unidad(f.unidad, tipos),
        url_qr=f"{get_settings().qr_flota_base}/{f.unidad.codigo_qr}",
        semaforo=f.resumen.semaforo,
        no_debe_salir=[t.value for t in f.resumen.no_debe_salir],
        procedencias=_procs(dict(f.procedencias)),
        documentos=[doc(d) for d in f.documentos],
        lecturas=[_lectura(x) for x in f.lecturas],
        evidencias=[EvidenciaOut.model_validate(e, from_attributes=True) for e in f.evidencias],
        legajo=[LegajoOut.model_validate(x, from_attributes=True) for x in f.legajo],
        asignaciones=[
            AsignacionOut.model_validate(x, from_attributes=True) for x in f.asignaciones
        ],
        padre=_ref(f.padre) if f.padre else None,
        hijos=[_ref(h) for h in f.hijos],
        pedidos=[_pedido(p, f.unidad) for p in f.pedidos],
    )


class CorreccionIn(BaseModel):
    cambios: dict[str, str] = Field(min_length=1, max_length=20)


@router.patch("/unidades/{id_unidad}", response_model=UnidadOut)
async def corregir(
    id_unidad: uuid.UUID, cuerpo: CorreccionIn, alcance: AlcanceDep, session: SessionDep
) -> UnidadOut:
    u = await _hacer(servicio.corregir(session, alcance, id_unidad, dict(cuerpo.cambios)))
    return _unidad(u, await servicio.nombres_tipo(session))


class EstadoIn(BaseModel):
    estado: EstadoUnidad
    motivo: str = Field(max_length=500)


@router.post("/unidades/{id_unidad}/estado", response_model=UnidadOut)
async def cambiar_estado(
    id_unidad: uuid.UUID, cuerpo: EstadoIn, alcance: AlcanceDep, session: SessionDep
) -> UnidadOut:
    u = await _hacer(
        servicio.cambiar_estado(session, alcance, id_unidad, cuerpo.estado, cuerpo.motivo)
    )
    return _unidad(u, await servicio.nombres_tipo(session))


class PadreIn(BaseModel):
    padre_id: uuid.UUID | None = None


@router.post("/unidades/{id_unidad}/padre", response_model=UnidadOut)
async def padre(
    id_unidad: uuid.UUID, cuerpo: PadreIn, alcance: AlcanceDep, session: SessionDep
) -> UnidadOut:
    u = await _hacer(servicio.asignar_padre(session, alcance, id_unidad, cuerpo.padre_id))
    return _unidad(u, await servicio.nombres_tipo(session))


class DocumentoIn(BaseModel):
    tipo: TipoDocumento
    emisor: str = Field(default="", max_length=120)
    referencia: str = Field(default="", max_length=120)
    fecha_vencimiento: date | None = None
    archivo_base64: str | None = Field(default=None, max_length=MAX_BASE64)


@router.post("/unidades/{id_unidad}/documentos", status_code=201)
async def agregar_documento(
    id_unidad: uuid.UUID, cuerpo: DocumentoIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    d = await _hacer(
        servicio.agregar_documento(
            session,
            alcance,
            id_unidad,
            tipo=cuerpo.tipo,
            emisor=cuerpo.emisor,
            referencia=cuerpo.referencia,
            vencimiento=cuerpo.fecha_vencimiento,
            archivo=_bytes(cuerpo.archivo_base64),
        )
    )
    return {"id": str(d.id)}


class LecturaIn(BaseModel):
    valor: int = Field(ge=0, le=99_999_999)
    foto_base64: str | None = Field(default=None, max_length=MAX_BASE64)


@router.post("/unidades/{id_unidad}/lecturas", status_code=201)
async def agregar_lectura(
    id_unidad: uuid.UUID, cuerpo: LecturaIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    lec = await _hacer(
        servicio.agregar_lectura(
            session, alcance, id_unidad, cuerpo.valor, _bytes(cuerpo.foto_base64)
        )
    )
    return {"id": str(lec.id)}


class FotoUnidadIn(BaseModel):
    tipo: TipoEvidencia = TipoEvidencia.GENERAL
    contenido_base64: str = Field(max_length=MAX_BASE64)
    principal: bool = False


@router.post("/unidades/{id_unidad}/fotos", status_code=201)
async def agregar_foto(
    id_unidad: uuid.UUID, cuerpo: FotoUnidadIn, alcance: AlcanceDep, session: SessionDep
) -> dict[str, str]:
    contenido = _bytes(cuerpo.contenido_base64) or b""
    ev = await _hacer(
        servicio.agregar_foto(session, alcance, id_unidad, cuerpo.tipo, contenido, cuerpo.principal)
    )
    return {"id": str(ev.id)}


class ChoferIn(BaseModel):
    nombre: str = Field(max_length=120)
    telefono: str = Field(max_length=30)


@router.post("/unidades/{id_unidad}/choferes", response_model=AsignacionOut, status_code=201)
async def asignar_chofer(
    id_unidad: uuid.UUID, cuerpo: ChoferIn, alcance: AlcanceDep, session: SessionDep
) -> AsignacionOut:
    a = await _hacer(
        servicio.asignar_chofer(session, alcance, id_unidad, cuerpo.nombre, cuerpo.telefono)
    )
    return AsignacionOut.model_validate(a, from_attributes=True)


@router.delete("/unidades/{id_unidad}/choferes/{id_asignacion}", status_code=204)
async def quitar_chofer(
    id_unidad: uuid.UUID, id_asignacion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(servicio.quitar_chofer(session, alcance, id_unidad, id_asignacion))
    return Response(status_code=204)


@router.get("/evidencias/{id_evidencia}")
async def ver_evidencia(
    id_evidencia: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    ev = await _hacer(servicio.evidencia(session, alcance, id_evidencia))
    return Response(
        content=ev.contenido,
        media_type=ev.content_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


# --- QR ----------------------------------------------------------------------------------------


class EtiquetaQrOut(BaseModel):
    id: uuid.UUID
    url: str
    dominio_visible: str
    codigo: str | None
    sede: str
    svg: str


def _svg(url: str) -> str:
    salida = io.BytesIO()
    segno.make(url, error="m").save(
        salida, kind="svg", scale=4, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return salida.getvalue().decode()


@router.get("/qr", response_model=list[EtiquetaQrOut])
async def etiquetas_qr(
    alcance: AlcanceDep,
    session: SessionDep,
    ids: Annotated[str, Query(min_length=1, max_length=8000)],
) -> list[EtiquetaQrOut]:
    """Los QR de las unidades pedidas (`ids` separados por coma), para la hoja de impresión. La
    dirección de cada QR no cambia nunca."""
    try:
        lista = [uuid.UUID(i.strip()) for i in ids.split(",") if i.strip()]
    except ValueError as exc:
        raise HTTPException(422, "Alguna de las unidades elegidas no es válida.") from exc
    unidades = await _hacer(servicio.unidades_qr(session, alcance, lista))
    base = get_settings().qr_flota_base
    return [
        EtiquetaQrOut(
            id=u.id,
            url=f"{base}/{u.codigo_qr}",
            dominio_visible=mostrar_dominio(u.dominio),
            codigo=u.codigo,
            sede=u.sede,
            svg=_svg(f"{base}/{u.codigo_qr}"),
        )
        for u in unidades
    ]


class FichaPublicaOut(BaseModel):
    dominio_visible: str
    codigo: str | None
    tipo_nombre: str
    sede: str
    telefono_contacto: str


@router_publico.get("/{codigo}", response_model=FichaPublicaOut)
async def ficha_publica(codigo: str, session: SessionDep) -> FichaPublicaOut:
    """Lo que abre el QR del parabrisas: patente, tipo, sede y a quién avisar. Nada más."""
    u, tipo, telefono = await _hacer(servicio.publica(session, codigo))
    return FichaPublicaOut(
        dominio_visible=mostrar_dominio(u.dominio),
        codigo=u.codigo,
        tipo_nombre=tipo,
        sede=u.sede,
        telefono_contacto=telefono,
    )


# --- Importaciones -----------------------------------------------------------------------------

_CAMPOS_IMPORTACION = {"patrimonial": CAMPOS_PATRIMONIAL, "poliza": CAMPOS_POLIZA}


class PlanillaIn(BaseModel):
    archivo_base64: str = Field(max_length=8_000_000)
    mapeo: dict[str, str] = Field(default_factory=dict)  # {campo: encabezado}
    confirmar: bool = False


class PreviaOut(BaseModel):
    encabezados: list[str]
    campos: dict[str, str]  # campo -> etiqueta
    mapeo_sugerido: dict[str, str]
    muestra: list[dict[str, str]]
    total_filas: int


class FilaResultadoOut(BaseModel):
    fila: int
    ok: bool
    accion: str
    dominio: str | None
    error: str


class ImportacionOut(BaseModel):
    confirmado: bool
    filas: list[FilaResultadoOut]
    ok: int
    con_error: int
    unidades_completadas: int


def _leer_planilla(b64: str) -> tuple[list[str], list[dict[str, str]]]:
    """Primera hoja de un .xlsx o .xls, o un CSV (separado por coma o punto y coma)."""
    datos = _bytes(b64) or b""
    if not datos:
        raise HTTPException(422, "Elegí la planilla.")
    if len(datos) > 5 * 1024 * 1024:
        raise HTTPException(422, "La planilla supera 5 MB.")
    try:
        if datos[:4] == b"PK\x03\x04" or datos[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            filas = leer_planilla(datos)
        else:
            filas = _leer_csv(datos)
    except BancoInvalido as exc:
        raise HTTPException(422, str(exc)) from exc
    filas = [f for f in filas if any(c.strip() for c in f)]
    if len(filas) < 2:
        raise HTTPException(422, "La planilla no tiene filas de datos debajo del encabezado.")
    encabezados = [c.strip() or f"Columna {i + 1}" for i, c in enumerate(filas[0])]
    cuerpo = [
        {encabezados[i]: (f[i].strip() if i < len(f) else "") for i in range(len(encabezados))}
        for f in filas[1:]
    ]
    return encabezados, cuerpo


def _leer_csv(datos: bytes) -> list[list[str]]:
    import csv

    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = datos.decode("latin-1")
    if "\x00" in texto:
        raise HTTPException(422, "No se pudo leer la planilla. Guardala como .xlsx o CSV.")
    separador = (
        ";" if texto.split("\n", 1)[0].count(";") > texto.split("\n", 1)[0].count(",") else ","
    )
    return [list(f) for f in csv.reader(io.StringIO(texto), delimiter=separador)][:5000]


@router.post("/importar/{tipo}/previsualizar", response_model=PreviaOut)
async def previsualizar(
    tipo: Literal["patrimonial", "poliza"],
    cuerpo: PlanillaIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> PreviaOut:
    await _hacer(servicio._exigir_opera(session, alcance))
    encabezados, filas = _leer_planilla(cuerpo.archivo_base64)
    campos = _CAMPOS_IMPORTACION[tipo]
    return PreviaOut(
        encabezados=encabezados,
        campos={c: ETIQUETA_CAMPO.get(c, c) for c in campos},
        mapeo_sugerido=sugerir_mapeo(encabezados, campos),
        muestra=filas[:5],
        total_filas=len(filas),
    )


@router.post("/importar/{tipo}", response_model=ImportacionOut)
async def importar(
    tipo: Literal["patrimonial", "poliza"],
    cuerpo: PlanillaIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> ImportacionOut:
    """Sin `confirmar` devuelve el resultado fila por fila sin guardar nada."""
    await _hacer(servicio._exigir_opera(session, alcance))
    encabezados, filas = _leer_planilla(cuerpo.archivo_base64)
    campos = _CAMPOS_IMPORTACION[tipo]
    mapeo = {c: h for c, h in cuerpo.mapeo.items() if c in campos and h in encabezados}
    if not mapeo:
        mapeo = sugerir_mapeo(encabezados, campos)
    if "dominio" not in mapeo and tipo == "poliza":
        raise HTTPException(422, "Elegí qué columna tiene la patente.")
    mapeadas = [fila_mapeada(f, mapeo) for f in filas]
    completadas = 0
    if tipo == "patrimonial":
        res = await _hacer(
            servicio.importar_patrimonial(session, alcance, mapeadas, confirmar=cuerpo.confirmar)
        )
    else:
        res, completadas = await _hacer(
            servicio.importar_poliza(session, alcance, mapeadas, confirmar=cuerpo.confirmar)
        )
    return ImportacionOut(
        confirmado=cuerpo.confirmar,
        filas=[
            FilaResultadoOut(
                fila=r.fila, ok=r.ok, accion=r.accion, dominio=r.dominio, error=r.error
            )
            for r in res
        ],
        ok=sum(1 for r in res if r.ok),
        con_error=sum(1 for r in res if not r.ok),
        unidades_completadas=completadas,
    )


# --- Pedidos de mantenimiento ------------------------------------------------------------------


@router.get("/pedidos", response_model=list[PedidoOut])
async def lista_pedidos(
    alcance: AlcanceDep,
    session: SessionDep,
    estado: Annotated[str, Query(pattern="^(|NUEVA|VISTA|RESUELTA|DESCARTADA)$")] = "",
) -> list[PedidoOut]:
    filas = await _hacer(
        servicio.pedidos(session, alcance, EstadoPedido(estado) if estado else None)
    )
    return [_pedido(p, u) for p, u in filas]


class PedidoIn(BaseModel):
    descripcion: str = Field(max_length=2000)
    prioridad: Prioridad | None = None
    reportado_por: str = Field(default="", max_length=120)
    foto_base64: str | None = Field(default=None, max_length=MAX_BASE64)


@router.post("/unidades/{id_unidad}/pedidos", response_model=PedidoOut, status_code=201)
async def crear_pedido(
    id_unidad: uuid.UUID, cuerpo: PedidoIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    p = await _hacer(
        servicio.crear_pedido(
            session,
            alcance,
            id_unidad,
            descripcion=cuerpo.descripcion,
            prioridad=cuerpo.prioridad,
            reportado_por=cuerpo.reportado_por,
            foto=_bytes(cuerpo.foto_base64),
        )
    )
    u = await session.get(UnidadModel, p.unidad_id)
    assert u is not None
    return _pedido(p, u)


class PedidoCambioIn(BaseModel):
    estado: EstadoPedido | None = None
    prioridad: Prioridad | None = None


@router.patch("/pedidos/{id_pedido}", response_model=PedidoOut)
async def actualizar_pedido(
    id_pedido: uuid.UUID, cuerpo: PedidoCambioIn, alcance: AlcanceDep, session: SessionDep
) -> PedidoOut:
    p, u = await _hacer(
        servicio.actualizar_pedido(
            session, alcance, id_pedido, estado=cuerpo.estado, prioridad=cuerpo.prioridad
        )
    )
    return _pedido(p, u)
