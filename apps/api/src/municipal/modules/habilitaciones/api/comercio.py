"""Oficina de Comercio: resumen, padrón, callejero, rutas de inspección e inspectores."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from municipal.modules.habilitaciones.api.rutas import (
    MAX_BASE64,
    AlcanceDep,
    SessionDep,
    _bytes,
    _hacer,
)
from municipal.modules.habilitaciones.application import (
    callejero,
    inspector,
    padron,
    panel,
    rutas,
    servicio,
)
from municipal.modules.habilitaciones.domain.callejero import etiqueta
from municipal.modules.habilitaciones.domain.padron import CAMPOS
from municipal.modules.habilitaciones.domain.relevamiento import (
    ETIQUETA_FIRMA,
    FirmaEstado,
    TipoFoto,
)
from municipal.modules.habilitaciones.domain.ruta import (
    ETIQUETA_RESULTADO,
    ETIQUETA_RUTA,
    EstadoRuta,
    ResultadoParada,
)
from municipal.modules.habilitaciones.infrastructure.models import (
    CalleModel,
    InspectorModel,
    PadronModel,
    ParadaModel,
    VarianteCalleModel,
)

router = APIRouter(prefix="/api/v1/habilitaciones", tags=["comercio"])

Pagina = Annotated[int, Query(ge=1, le=10_000)]


def imagen(contenido: bytes, tipo: str) -> Response:
    return Response(
        contenido,
        media_type=tipo,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


# --- Resumen -------------------------------------------------------------------------------------


class CantidadOut(BaseModel):
    estado: str
    etiqueta: str
    cantidad: int


class PanelOut(BaseModel):
    solicitudes: list[CantidadOut]
    solicitudes_abiertas: int
    inspecciones_pendientes: int
    por_vencer: int
    vencidas: int
    vigentes: int
    listas_definitiva: int
    inspecciones_mes: int
    padron: int
    a_investigar: int


@router.get("/panel", response_model=PanelOut)
async def ver_panel(alcance: AlcanceDep, session: SessionDep) -> PanelOut:
    p = await _hacer(panel.panel(session, alcance))
    return PanelOut(
        solicitudes=[CantidadOut(estado=e, etiqueta=t, cantidad=n) for e, t, n in p.solicitudes],
        solicitudes_abiertas=p.solicitudes_abiertas,
        inspecciones_pendientes=p.inspecciones_pendientes,
        por_vencer=p.por_vencer,
        vencidas=p.vencidas,
        vigentes=p.vigentes,
        listas_definitiva=p.listas_definitiva,
        inspecciones_mes=p.inspecciones_mes,
        padron=p.padron,
        a_investigar=p.a_investigar,
    )


# --- Padrón --------------------------------------------------------------------------------------


class ComercioFilaOut(BaseModel):
    id: uuid.UUID
    inscripcion: str
    nombre: str
    titular: str
    rubro: str
    domicilio: str
    localidad: str
    investigado: bool
    revisar_domicilio: bool
    posible_nuevo: bool
    en_mapa: bool


def _comercio(c: PadronModel) -> ComercioFilaOut:
    return ComercioFilaOut(
        id=c.id,
        inscripcion=c.inscripcion_visible,
        nombre=padron.nombre_de(c),
        titular=c.nombre_titular,
        rubro=c.rubro,
        domicilio=padron.domicilio_de(c),
        localidad=c.localidad,
        investigado=c.investigado,
        revisar_domicilio=c.revisar_domicilio,
        posible_nuevo=c.posible_nuevo,
        en_mapa=c.lat is not None,
    )


class TotalesOut(BaseModel):
    todos: int
    investigados: int
    revisar_domicilio: int
    posibles: int


class PaginaPadronOut(BaseModel):
    comercios: list[ComercioFilaOut]
    total: int
    por_pagina: int
    totales: TotalesOut


class BuscarPadronIn(BaseModel):
    q: str = Field(default="", max_length=120)
    rubro: str = Field(default="", max_length=120)
    localidad: str = Field(default="", max_length=80)
    revisar_domicilio: bool = False
    investigado: bool | None = None
    posibles: bool | None = None  # verdadero: solo los no inscriptos; falso: solo los inscriptos
    pagina: int = Field(default=1, ge=1, le=10_000)


@router.post("/padron/buscar", response_model=PaginaPadronOut)
async def lista_padron(
    cuerpo: BuscarPadronIn, alcance: AlcanceDep, session: SessionDep
) -> PaginaPadronOut:
    """Es un POST para que un nombre o un CUIT no quede en la dirección ni en los registros."""
    filtros = padron.Filtros(
        cuerpo.q,
        cuerpo.rubro,
        cuerpo.localidad,
        cuerpo.revisar_domicilio,
        cuerpo.investigado,
        cuerpo.posibles,
    )
    r = await _hacer(padron.listar(session, alcance, filtros, cuerpo.pagina))
    t = r.totales
    return PaginaPadronOut(
        comercios=[_comercio(c) for c in r.comercios],
        total=r.total,
        por_pagina=padron.POR_PAGINA,
        totales=TotalesOut(
            todos=t.todos,
            investigados=t.investigados,
            revisar_domicilio=t.revisar_domicilio,
            posibles=t.posibles,
        ),
    )


class OpcionesPadronOut(BaseModel):
    rubros: list[str]
    localidades: list[str]


@router.get("/padron/opciones", response_model=OpcionesPadronOut)
async def opciones_padron(alcance: AlcanceDep, session: SessionDep) -> OpcionesPadronOut:
    rubros, localidades = await _hacer(padron.opciones(session, alcance))
    return OpcionesPadronOut(rubros=rubros, localidades=localidades)


class HechoOut(BaseModel):
    detalle: str
    por: str
    fecha: datetime


class FotoOut(BaseModel):
    id: uuid.UUID
    por: str
    fecha: datetime


class TramiteOut(BaseModel):
    id: uuid.UUID
    codigo: str
    estado: str
    fecha: datetime


class VisitaFilaOut(BaseModel):
    id: uuid.UUID
    fecha: datetime
    inspector: str
    firma: str


class CampoOut(BaseModel):
    campo: str
    etiqueta: str
    valor: str
    fuente: str


class FichaPadronOut(BaseModel):
    fila: ComercioFilaOut
    version: int
    campos: list[CampoOut]
    nomenclatura: str
    lat: float | None
    lon: float | None
    actualizado_en: datetime
    notas: list[HechoOut]
    fotos: list[FotoOut]
    cambios: list[HechoOut]
    solicitudes: list[TramiteOut]
    habilitaciones: list[TramiteOut]
    visitas: list[VisitaFilaOut]


@router.get("/padron/{id_padron}", response_model=FichaPadronOut)
async def ficha_padron(
    id_padron: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> FichaPadronOut:
    f = await _hacer(padron.ficha(session, alcance, id_padron))
    c = f.comercio
    p = servicio.parametros(await servicio.configuracion(session))
    return FichaPadronOut(
        fila=_comercio(c),
        version=c.version,
        campos=[
            CampoOut(
                campo=k,
                etiqueta=etiqueta_campo,
                valor=getattr(c, k),
                fuente=str((c.procedencia.get(k) or {}).get("fuente", "")),
            )
            for k, (etiqueta_campo, _) in CAMPOS.items()
        ],
        nomenclatura=c.nomenclatura,
        lat=c.lat,
        lon=c.lon,
        actualizado_en=c.actualizado_en,
        notas=[HechoOut(detalle=n.texto, por=n.por, fecha=n.fecha) for n in f.notas],
        fotos=[FotoOut(id=x.id, por=x.por, fecha=x.fecha) for x in f.fotos],
        cambios=[
            HechoOut(
                detalle=x.accion.capitalize() + (f": {x.detalle}" if x.detalle else ""),
                por=x.por,
                fecha=x.fecha,
            )
            for x in f.cambios
        ],
        solicitudes=[
            TramiteOut(
                id=s.id,
                codigo=servicio.numero_solicitud(s),
                estado=servicio.etiqueta_solicitud(s.estado),
                fecha=s.presentada_en,
            )
            for s in f.solicitudes
        ],
        habilitaciones=[
            TramiteOut(
                id=h.id,
                codigo=h.codigo,
                estado=servicio.etiqueta_habilitacion(servicio.fila(h, p).estado),
                fecha=h.creada_en,
            )
            for h in f.habilitaciones
        ],
        visitas=[
            VisitaFilaOut(
                id=v.id,
                fecha=v.fecha_visita,
                inspector=nombre,
                firma=ETIQUETA_FIRMA[FirmaEstado(v.firma_estado)],
            )
            for v, nombre in f.visitas
        ],
    )


class EditarPadronIn(BaseModel):
    version: int
    datos: dict[str, str] = Field(max_length=len(CAMPOS))
    lat: float | None = None
    lon: float | None = None


@router.put("/padron/{id_padron}", status_code=204)
async def editar_padron(
    id_padron: uuid.UUID, cuerpo: EditarPadronIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(
        padron.editar(
            session,
            alcance,
            id_padron,
            version=cuerpo.version,
            datos=cuerpo.datos,
            lat=cuerpo.lat,
            lon=cuerpo.lon,
        )
    )


class TextoIn(BaseModel):
    texto: str = Field(max_length=5000)


@router.post("/padron/{id_padron}/notas", status_code=204)
async def anotar_padron(
    id_padron: uuid.UUID, cuerpo: TextoIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(padron.agregar_nota(session, alcance, id_padron, cuerpo.texto))


class ImagenIn(BaseModel):
    contenido_base64: str = Field(max_length=MAX_BASE64)


@router.post("/padron/{id_padron}/fotos", status_code=204)
async def subir_foto_padron(
    id_padron: uuid.UUID, cuerpo: ImagenIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    contenido = _bytes(cuerpo.contenido_base64)
    await _hacer(padron.agregar_foto(session, alcance, id_padron, contenido))


@router.delete("/padron/{id_padron}/fotos/{id_foto}", status_code=204)
async def quitar_foto_padron(
    id_padron: uuid.UUID, id_foto: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(padron.quitar_foto(session, alcance, id_padron, id_foto))


@router.get("/fotos/{id_foto}")
async def ver_foto_padron(id_foto: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> Response:
    f = await _hacer(padron.foto(session, alcance, id_foto))
    return imagen(f.contenido, f.tipo)


class VincularIn(BaseModel):
    padron_id: uuid.UUID | None


@router.put("/solicitudes/{id_solicitud}/comercio", status_code=204)
async def vincular(
    id_solicitud: uuid.UUID, cuerpo: VincularIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(padron.vincular_solicitud(session, alcance, id_solicitud, cuerpo.padron_id))


@router.post("/{id_habilitacion}/pedir-inspeccion", status_code=204)
async def pedir_inspeccion(
    id_habilitacion: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(servicio.pedir_inspeccion(session, alcance, id_habilitacion))


# --- Callejero -----------------------------------------------------------------------------------


class CalleFilaOut(BaseModel):
    id: uuid.UUID
    nombre: str
    etiqueta: str
    cardinal: str
    tipo_via: str
    activa: bool
    numero_min: int | None
    numero_max: int | None
    en_mapa: bool


def _calle(c: CalleModel) -> CalleFilaOut:
    return CalleFilaOut(
        id=c.id,
        nombre=c.nombre,
        etiqueta=etiqueta(c.nombre, c.cardinal),
        cardinal=c.cardinal,
        tipo_via=c.tipo_via,
        activa=c.activa,
        numero_min=c.numero_min,
        numero_max=c.numero_max,
        en_mapa=c.lat is not None,
    )


class VarianteOut(BaseModel):
    id: uuid.UUID
    texto: str
    calle: str
    justificacion: str
    impacto: int
    confirmada_por: str | None
    confirmada_en: datetime | None


def _variante(v: VarianteCalleModel, calle: str) -> VarianteOut:
    return VarianteOut(
        id=v.id,
        texto=v.original,
        calle=calle,
        justificacion=v.justificacion,
        impacto=v.impacto,
        confirmada_por=v.confirmada_por,
        confirmada_en=v.confirmada_en,
    )


class CallejeroOut(BaseModel):
    calles: list[CalleFilaOut]
    total: int
    por_pagina: int
    todas: int
    variantes: int
    por_confirmar: int


@router.get("/callejero", response_model=CallejeroOut)
async def ver_callejero(
    alcance: AlcanceDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=120)] = "",
    pagina: Pagina = 1,
) -> CallejeroOut:
    r = await _hacer(callejero.listar(session, alcance, q, pagina))
    return CallejeroOut(
        calles=[_calle(c) for c in r.calles],
        total=r.total,
        por_pagina=callejero.POR_PAGINA,
        todas=r.todas,
        variantes=r.variantes,
        por_confirmar=r.por_confirmar,
    )


@router.get("/callejero/por-confirmar", response_model=list[VarianteOut])
async def variantes_por_confirmar(alcance: AlcanceDep, session: SessionDep) -> list[VarianteOut]:
    filas = await _hacer(callejero.por_confirmar(session, alcance))
    return [_variante(v, etiqueta(c.nombre, c.cardinal)) for v, c in filas]


class CalleFichaOut(BaseModel):
    calle: CalleFilaOut
    variantes: list[VarianteOut]


@router.get("/callejero/{id_calle}", response_model=CalleFichaOut)
async def ver_calle(id_calle: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> CalleFichaOut:
    c, variantes = await _hacer(callejero.ficha(session, alcance, id_calle))
    nombre = etiqueta(c.nombre, c.cardinal)
    return CalleFichaOut(calle=_calle(c), variantes=[_variante(v, nombre) for v in variantes])


class CalleGuardarIn(BaseModel):
    nombre: str = Field(max_length=200)
    cardinal: str = Field(default="SIN", max_length=10)
    activa: bool = True


@router.post("/callejero", response_model=CalleFilaOut, status_code=201)
async def agregar_calle(
    cuerpo: CalleGuardarIn, alcance: AlcanceDep, session: SessionDep
) -> CalleFilaOut:
    return _calle(
        await _hacer(
            servicio.guardar_calle(
                session, alcance, None, cuerpo.nombre, cuerpo.activa, cardinal=cuerpo.cardinal
            )
        )
    )


@router.put("/callejero/{id_calle}", response_model=CalleFilaOut)
async def cambiar_calle(
    id_calle: uuid.UUID, cuerpo: CalleGuardarIn, alcance: AlcanceDep, session: SessionDep
) -> CalleFilaOut:
    return _calle(
        await _hacer(
            servicio.guardar_calle(
                session, alcance, id_calle, cuerpo.nombre, cuerpo.activa, cardinal=cuerpo.cardinal
            )
        )
    )


@router.post("/callejero/{id_calle}/variantes", status_code=204)
async def agregar_variante(
    id_calle: uuid.UUID, cuerpo: TextoIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(callejero.agregar_variante(session, alcance, id_calle, cuerpo.texto))


@router.post("/callejero/variantes/{id_variante}/confirmar", status_code=204)
async def confirmar_variante(
    id_variante: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(callejero.confirmar(session, alcance, id_variante))


# --- Rutas ---------------------------------------------------------------------------------------


class ParadaOut(BaseModel):
    id: uuid.UUID
    orden: int
    nombre: str
    domicilio: str
    inscripcion: str
    lat: float | None
    lon: float | None
    precision: str
    motivo: str
    padron_id: uuid.UUID | None
    habilitacion_id: uuid.UUID | None
    es_reclamo: bool
    resultado: str | None
    resultado_etiqueta: str
    conforme: bool | None
    observaciones: str
    relevamiento_id: uuid.UUID | None
    marcada_en: datetime | None


def parada_out(p: ParadaModel) -> ParadaOut:
    return ParadaOut(
        id=p.id,
        orden=p.orden,
        nombre=p.nombre,
        domicilio=p.domicilio,
        inscripcion=p.inscripcion,
        lat=p.lat,
        lon=p.lon,
        precision=p.precision,
        motivo=p.motivo,
        padron_id=p.padron_id,
        habilitacion_id=p.habilitacion_id,
        es_reclamo=p.derivacion_id is not None,
        resultado=p.resultado,
        resultado_etiqueta=(
            ETIQUETA_RESULTADO[ResultadoParada(p.resultado)] if p.resultado else "Pendiente"
        ),
        conforme=p.conforme,
        observaciones=p.observaciones,
        relevamiento_id=p.relevamiento_id,
        marcada_en=p.marcada_en,
    )


class RutaFilaOut(BaseModel):
    id: uuid.UUID
    nombre: str
    fecha: date
    estado: str
    estado_etiqueta: str
    inspector_id: uuid.UUID | None
    inspector: str
    paradas: int
    marcadas: int


class RutaOut(BaseModel):
    fila: RutaFilaOut
    creada_por: str
    creada_en: datetime
    cerrada_en: datetime | None
    resumen: dict[str, Any] | None
    paradas: list[ParadaOut]


def _ruta_fila(r: rutas.Ruta) -> RutaFilaOut:
    return RutaFilaOut(
        id=r.ruta.id,
        nombre=r.ruta.nombre,
        fecha=r.ruta.fecha,
        estado=r.ruta.estado,
        estado_etiqueta=ETIQUETA_RUTA[EstadoRuta(r.ruta.estado)],
        inspector_id=r.ruta.inspector_id,
        inspector=r.inspector,
        paradas=len(r.paradas),
        marcadas=sum(p.resultado is not None for p in r.paradas),
    )


def ruta_out(r: rutas.Ruta) -> RutaOut:
    return RutaOut(
        fila=_ruta_fila(r),
        creada_por=r.ruta.creada_por,
        creada_en=r.ruta.creada_en,
        cerrada_en=r.ruta.cerrada_en,
        resumen=r.ruta.resumen,
        paradas=[parada_out(p) for p in r.paradas],
    )


class CandidataOut(BaseModel):
    id: uuid.UUID
    codigo: str
    nombre: str
    domicilio: str
    detalle: str
    desde: datetime


class CandidatasOut(BaseModel):
    habilitaciones: list[CandidataOut]
    reclamos: list[CandidataOut]


@router.get("/rutas/candidatas", response_model=CandidatasOut)
async def candidatas(alcance: AlcanceDep, session: SessionDep) -> CandidatasOut:
    habs, derivaciones = await _hacer(rutas.candidatas(session, alcance))
    return CandidatasOut(
        habilitaciones=[
            CandidataOut(
                id=h.id,
                codigo=h.codigo,
                nombre=h.nombre,
                domicilio=h.domicilio,
                detalle=h.observaciones,
                desde=h.inspeccion_pedida_en,
            )
            for h in habs
            if h.inspeccion_pedida_en
        ],
        reclamos=[
            CandidataOut(
                id=d.id,
                codigo=d.codigo,
                nombre=d.referencia,
                domicilio=d.domicilio,
                detalle=d.detalle,
                desde=d.recibida_en,
            )
            for d in derivaciones
        ],
    )


@router.get("/rutas/comercios", response_model=list[ComercioFilaOut])
async def comercios_para_ruta(
    alcance: AlcanceDep,
    session: SessionDep,
    rubro: Annotated[str, Query(max_length=120)] = "",
    localidad: Annotated[str, Query(max_length=80)] = "",
    investigado: bool | None = None,
    sin_visita_meses: Annotated[int | None, Query(ge=1, le=120)] = None,
) -> list[ComercioFilaOut]:
    f = rutas.FiltroCandidatos(rubro, localidad, investigado, sin_visita_meses)
    return [_comercio(c) for c in await _hacer(rutas.candidatos_padron(session, alcance, f))]


class EnTramoOut(BaseModel):
    comercio: ComercioFilaOut
    sobre_la_calle: bool
    distancia_m: int | None


class TramoOut(BaseModel):
    comercios: list[EnTramoOut]
    aviso: str


@router.get("/rutas/tramo", response_model=TramoOut)
async def tramo(
    alcance: AlcanceDep,
    session: SessionDep,
    calle: Annotated[str, Query(max_length=200)],
    desde: Annotated[int, Query(ge=0, le=99_999)],
    hasta: Annotated[int, Query(ge=0, le=99_999)],
    radio_m: Annotated[int, Query(ge=0, le=2000)] = 0,
) -> TramoOut:
    t = await _hacer(rutas.tramo(session, alcance, calle, desde, hasta, radio_m))
    return TramoOut(
        comercios=[
            EnTramoOut(
                comercio=_comercio(x.comercio),
                sobre_la_calle=x.sobre_la_calle,
                distancia_m=x.distancia_m,
            )
            for x in t.comercios
        ],
        aviso=t.aviso,
    )


class PorInspectorOut(BaseModel):
    nombre: str
    rutas: int
    cerradas: int
    paradas: int
    marcadas: int
    visitadas: int


class RepetidaOut(BaseModel):
    comercio: str
    fecha: date
    inspectores: int


class ResultadosOut(BaseModel):
    rutas: list[RutaFilaOut]
    paradas: int
    marcadas: int
    por_resultado: list[CantidadOut]
    inspectores: list[PorInspectorOut]
    repetidas: list[RepetidaOut]


@router.get("/rutas/resultados", response_model=ResultadosOut)
async def ver_resultados(
    alcance: AlcanceDep, session: SessionDep, desde: date, hasta: date
) -> ResultadosOut:
    r = await _hacer(rutas.resultados(session, alcance, desde, hasta))
    return ResultadosOut(
        rutas=[_ruta_fila(x) for x in r.rutas],
        paradas=r.paradas,
        marcadas=r.marcadas,
        por_resultado=[
            CantidadOut(estado=e.value, etiqueta=t, cantidad=r.por_resultado.get(e.value, 0))
            for e, t in ETIQUETA_RESULTADO.items()
        ],
        inspectores=[
            PorInspectorOut(
                nombre=i.nombre,
                rutas=i.rutas,
                cerradas=i.cerradas,
                paradas=i.paradas,
                marcadas=i.marcadas,
                visitadas=i.visitadas,
            )
            for i in r.inspectores
        ],
        repetidas=[RepetidaOut(comercio=c, fecha=d, inspectores=n) for c, d, n in r.repetidas],
    )


@router.get("/rutas", response_model=list[RutaFilaOut])
async def lista_rutas(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: date,
    hasta: date,
    inspector_id: uuid.UUID | None = None,
) -> list[RutaFilaOut]:
    filas = await _hacer(rutas.listar(session, alcance, desde, hasta, inspector_id))
    return [_ruta_fila(r) for r in filas]


Ids = Annotated[list[uuid.UUID], Field(max_length=rutas.MAX_PARADAS)]


class RutaIn(BaseModel):
    fecha: date
    nombre: str = Field(default="", max_length=160)
    inspector_id: uuid.UUID | None = None
    comercios: Ids = Field(default_factory=list)
    habilitaciones: Ids = Field(default_factory=list)
    reclamos: Ids = Field(default_factory=list)


@router.post("/rutas", response_model=RutaOut, status_code=201)
async def crear_ruta(cuerpo: RutaIn, alcance: AlcanceDep, session: SessionDep) -> RutaOut:
    return ruta_out(
        await _hacer(
            rutas.crear(
                session,
                alcance,
                fecha=cuerpo.fecha,
                nombre=cuerpo.nombre,
                inspector_id=cuerpo.inspector_id,
                comercios=cuerpo.comercios,
                habilitaciones=cuerpo.habilitaciones,
                derivaciones=cuerpo.reclamos,
            )
        )
    )


@router.get("/rutas/{id_ruta}", response_model=RutaOut)
async def ver_ruta(id_ruta: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> RutaOut:
    return ruta_out(await _hacer(rutas.una(session, alcance, id_ruta)))


class OrdenIn(BaseModel):
    paradas: Ids


@router.put("/rutas/{id_ruta}/orden", response_model=RutaOut)
async def ordenar_ruta(
    id_ruta: uuid.UUID, cuerpo: OrdenIn, alcance: AlcanceDep, session: SessionDep
) -> RutaOut:
    return ruta_out(await _hacer(rutas.reordenar(session, alcance, id_ruta, cuerpo.paradas)))


class AsignarIn(BaseModel):
    inspector_id: uuid.UUID


@router.put("/rutas/{id_ruta}/inspector", response_model=RutaOut)
async def asignar_ruta(
    id_ruta: uuid.UUID, cuerpo: AsignarIn, alcance: AlcanceDep, session: SessionDep
) -> RutaOut:
    return ruta_out(await _hacer(rutas.asignar(session, alcance, id_ruta, cuerpo.inspector_id)))


@router.post("/rutas/{id_ruta}/cerrar", response_model=RutaOut)
async def cerrar_ruta(id_ruta: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> RutaOut:
    return ruta_out(await _hacer(rutas.cerrar(session, alcance, id_ruta)))


@router.post("/rutas/{id_ruta}/reabrir", response_model=RutaOut)
async def reabrir_ruta(id_ruta: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> RutaOut:
    return ruta_out(await _hacer(rutas.reabrir(session, alcance, id_ruta)))


# --- Visitas -------------------------------------------------------------------------------------


class VisitaOut(BaseModel):
    id: uuid.UUID
    padron_id: uuid.UUID | None
    inscripcion: str
    inspector: str
    fecha: datetime
    recibida_en: datetime
    lat: float | None
    lon: float | None
    datos: dict[str, Any]
    firma: str
    firma_texto: str
    firmante_nombre: str
    firmante_dni: str
    firma_motivo: str
    firmado_en: datetime | None
    fotos: list[str]


@router.get("/visitas/{id_visita}", response_model=VisitaOut)
async def ver_visita(id_visita: uuid.UUID, alcance: AlcanceDep, session: SessionDep) -> VisitaOut:
    r = await _hacer(inspector.visita(session, alcance, id_visita))
    v = r.visita
    return VisitaOut(
        id=v.id,
        padron_id=v.padron_id,
        inscripcion=v.inscripcion,
        inspector=r.inspector,
        fecha=v.fecha_visita,
        recibida_en=v.recibido_en,
        lat=v.lat,
        lon=v.lon,
        datos=v.datos,
        firma=ETIQUETA_FIRMA[FirmaEstado(v.firma_estado)],
        firma_texto=v.firma_texto,
        firmante_nombre=v.firmante_nombre,
        firmante_dni=v.firmante_dni,
        firma_motivo=v.firma_motivo,
        firmado_en=v.firmado_en,
        fotos=r.fotos,
    )


@router.get("/visitas/{id_visita}/fotos/{tipo}")
async def ver_foto_visita(
    id_visita: uuid.UUID, tipo: TipoFoto, alcance: AlcanceDep, session: SessionDep
) -> Response:
    f = await _hacer(inspector.foto_visita(session, alcance, id_visita, tipo))
    return imagen(f.contenido, f.tipo)


# --- Inspectores, lista de control y descargo ----------------------------------------------------


class InspectorOut(BaseModel):
    id: uuid.UUID
    nombre: str
    email: str
    activo: bool
    credencial_vence_en: datetime | None
    tiene_foto: bool


def inspector_out(i: InspectorModel) -> InspectorOut:
    return InspectorOut(
        id=i.id,
        nombre=i.nombre,
        email=i.email,
        activo=i.activo,
        credencial_vence_en=i.credencial_vence_en if i.credencial_codigo else None,
        tiene_foto=bool(i.foto_tipo),
    )


@router.get("/inspectores", response_model=list[InspectorOut])
async def lista_inspectores(alcance: AlcanceDep, session: SessionDep) -> list[InspectorOut]:
    return [inspector_out(i) for i in await _hacer(inspector.listar(session, alcance))]


class InspectorIn(BaseModel):
    nombre: str = Field(max_length=120)
    email: str = Field(default="", max_length=254)
    activo: bool = True


@router.post("/inspectores", response_model=InspectorOut, status_code=201)
async def crear_inspector(
    cuerpo: InspectorIn, alcance: AlcanceDep, session: SessionDep
) -> InspectorOut:
    return inspector_out(
        await _hacer(inspector.guardar(session, alcance, None, **cuerpo.model_dump()))
    )


@router.put("/inspectores/{id_inspector}", response_model=InspectorOut)
async def editar_inspector(
    id_inspector: uuid.UUID, cuerpo: InspectorIn, alcance: AlcanceDep, session: SessionDep
) -> InspectorOut:
    return inspector_out(
        await _hacer(inspector.guardar(session, alcance, id_inspector, **cuerpo.model_dump()))
    )


@router.delete("/inspectores/{id_inspector}/credencial", status_code=204)
async def anular_credencial(
    id_inspector: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(inspector.revocar_credencial(session, alcance, id_inspector))


class ItemOut(BaseModel):
    id: uuid.UUID
    texto: str
    orden: int
    activo: bool


class ItemIn(BaseModel):
    texto: str = Field(max_length=200)
    orden: int = 0
    activo: bool = True


@router.get("/control", response_model=list[ItemOut])
async def lista_control(alcance: AlcanceDep, session: SessionDep) -> list[ItemOut]:
    await _hacer(servicio.exigir_ve(session, alcance))
    return [
        ItemOut(id=i.id, texto=i.texto, orden=i.orden, activo=i.activo)
        for i in await inspector.items_control(session)
    ]


@router.post("/control", status_code=204)
async def crear_control(cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep) -> None:
    await _hacer(inspector.guardar_item(session, alcance, None, **cuerpo.model_dump()))


@router.put("/control/{id_item}", status_code=204)
async def editar_control(
    id_item: uuid.UUID, cuerpo: ItemIn, alcance: AlcanceDep, session: SessionDep
) -> None:
    await _hacer(inspector.guardar_item(session, alcance, id_item, **cuerpo.model_dump()))


class DescargoIO(BaseModel):
    oficina: str = Field(max_length=200)
    horario: str = Field(max_length=200)
    contacto: str = Field(max_length=200)
    sin_senal_horas: int


@router.get("/descargo", response_model=DescargoIO)
async def ver_descargo(alcance: AlcanceDep, session: SessionDep) -> DescargoIO:
    cfg = (await _hacer(servicio.exigir_ve(session, alcance))).config
    return DescargoIO(
        oficina=cfg.descargo_oficina,
        horario=cfg.descargo_horario,
        contacto=cfg.descargo_contacto,
        sin_senal_horas=cfg.inspector_sin_senal_horas,
    )


@router.put("/descargo", status_code=204)
async def guardar_descargo(cuerpo: DescargoIO, alcance: AlcanceDep, session: SessionDep) -> None:
    await _hacer(inspector.guardar_descargo(session, alcance, **cuerpo.model_dump()))
