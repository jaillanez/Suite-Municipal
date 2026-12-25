"""API de lo que carga Rentas: contribuyentes, inmuebles, comercios y su documentación."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Base64Bytes, BaseModel, Field

from municipal.modules.habilitaciones.application.servicio import (
    FichaHabilitacion,
    etiqueta_habilitacion,
)
from municipal.modules.rentas.api.rutas import (
    AlcanceDep,
    IdOut,
    NomenclaturaPath,
    SessionDep,
    _documento,
    _hacer,
)
from municipal.modules.rentas.application import registro
from municipal.modules.rentas.application.registro import De, Registro
from municipal.modules.rentas.domain.contribuyente import es_empresa
from municipal.modules.rentas.domain.registro import (
    Anuncio,
    DatosComercio,
    DatosContribuyente,
    DatosInmueble,
    Domicilio,
)
from municipal.modules.rentas.infrastructure.models import (
    ComercioModel,
    ContribuyenteModel,
    InmuebleModel,
)

router = APIRouter(prefix="/api/v1/rentas/contribuyentes", tags=["rentas"])

MAX_BASE64 = 14_000_000  # 10 MB en base64

# --- Entradas ----------------------------------------------------------------------------------


class DomicilioIn(BaseModel):
    calle: str = Field(default="", max_length=300)
    numero: str = Field(default="", max_length=60)
    cardinal: str = Field(default="", max_length=1)
    piso: str = Field(default="", max_length=60)
    depto: str = Field(default="", max_length=60)
    barrio: str = Field(default="", max_length=300)
    manzana: str = Field(default="", max_length=60)
    casa: str = Field(default="", max_length=60)
    localidad: str = Field(default="", max_length=200)
    provincia: str = Field(default="", max_length=200)
    codigo_postal: str = Field(default="", max_length=20)

    def datos(self) -> Domicilio:
        return Domicilio(**self.model_dump())


def _campos(m: BaseModel, *aparte: str) -> dict[str, Any]:
    """Los campos simples, que se llaman igual en el dominio."""
    return {k: getattr(m, k) for k in type(m).model_fields if k not in {"version", *aparte}}


class ContribuyenteIn(BaseModel):
    """Alcanza con el documento y el nombre; lo demás se completa después."""

    documento: str = Field(max_length=20)
    apellido: str = Field(default="", max_length=200)
    nombres: str = Field(default="", max_length=200)
    razon_social: str = Field(default="", max_length=300)
    naturaleza: str = Field(default="", max_length=20)
    condicion_iva: str = Field(default="", max_length=25)
    categoria_monotributo: str = Field(default="", max_length=1)
    ingresos_brutos: str = Field(default="", max_length=60)
    riva: bool = False
    real: DomicilioIn = DomicilioIn()
    fiscal: DomicilioIn | None = None  # None: el mismo que el real
    avisos: DomicilioIn | None = None
    celular: str = Field(default="", max_length=60)
    telefono: str = Field(default="", max_length=60)
    correo: str = Field(default="", max_length=300)
    representante: str = Field(default="", max_length=300)
    representante_documento: str = Field(default="", max_length=20)
    representante_cargo: str = Field(default="", max_length=200)
    representante_celular: str = Field(default="", max_length=60)
    representante_correo: str = Field(default="", max_length=300)
    observaciones: str = Field(default="", max_length=2000)

    def datos(self) -> DatosContribuyente:
        return DatosContribuyente(
            **_campos(self, "real", "fiscal", "avisos"),
            real=self.real.datos(),
            fiscal=None if self.fiscal is None else self.fiscal.datos(),
            avisos=None if self.avisos is None else self.avisos.datos(),
        )


class ContribuyenteEditadoIn(ContribuyenteIn):
    version: int = Field(ge=0)


Metros = Annotated[Decimal | None, Field(gt=0, lt=1_000_000_000)]


class UbicacionIn(BaseModel):
    latitud: Decimal | None = Field(default=None, ge=-90, le=90)
    longitud: Decimal | None = Field(default=None, ge=-180, le=180)


class InmuebleDatosIn(UbicacionIn):
    partes: DomicilioIn = DomicilioIn()
    distrito: str = Field(default="", max_length=20)
    tipo: str = Field(default="", max_length=10)
    categoria: str = Field(default="", max_length=1)
    propiedad_horizontal: bool = False
    unidades_excedentes: int = Field(default=0, ge=0, le=1000)
    subdivision: str = Field(default="", max_length=10)
    unidades_resultantes: int | None = Field(default=None, ge=1, le=10000)
    consorcio: str = Field(default="", max_length=300)
    cloaca: bool | None = None
    superficie: Metros = None
    superficie_cubierta: Metros = None
    vivienda_unica: bool = False
    observaciones: str = Field(default="", max_length=2000)

    def con(self, nomenclatura: str) -> DatosInmueble:
        return DatosInmueble(
            **{
                **_campos(self, "partes"),
                "nomenclatura": nomenclatura,
                "partes": self.partes.datos(),
            }
        )


class InmuebleNuevoIn(InmuebleDatosIn):
    nomenclatura: str = Field(max_length=30)


class InmuebleEditadoIn(InmuebleDatosIn):
    version: int = Field(ge=0)


class AnuncioIn(BaseModel):
    tipo: str = Field(max_length=20)
    m2: Decimal = Field(gt=0, lt=1_000_000)
    cantidad: int = Field(default=1, ge=1, le=1000)


class ComercioIn(UbicacionIn):
    solicitud_id: uuid.UUID | None = None  # su trámite en Habilitaciones
    nombre: str = Field(default="", max_length=300)
    rubro: str = Field(default="", max_length=200)
    partes: DomicilioIn = DomicilioIn()
    nomenclatura: str = Field(default="", max_length=30)
    numero: str = Field(default="", max_length=30)
    modalidad: str = Field(default="local", max_length=20)
    regimen: str = Field(default="", max_length=20)
    zona: str = Field(default="", max_length=1)
    inicio_el: date | None = None
    inscripto_el: date | None = None
    superficie: Metros = None
    tenencia: str = Field(default="", max_length=10)
    galeria: str = Field(default="", max_length=300)
    ingresos: Decimal | None = Field(default=None, ge=0, lt=10**16)
    ingresos_mes: date | None = None
    declarado_el: date | None = None
    estacional: bool = False
    alumnos: int | None = Field(default=None, ge=1, le=100000)
    libreta_vence_el: date | None = None
    manipulacion_vence_el: date | None = None
    concesion_hasta: date | None = None
    mesas_m2: Metros = None
    boxes: int = Field(default=0, ge=0, le=1000)
    anuncios: list[AnuncioIn] = Field(default=[], max_length=30)
    celular: str = Field(default="", max_length=60)
    correo: str = Field(default="", max_length=300)
    observaciones: str = Field(default="", max_length=2000)

    def datos(self) -> DatosComercio:
        return DatosComercio(
            **_campos(self, "solicitud_id", "partes", "anuncios"),
            partes=self.partes.datos(),
            anuncios=tuple(Anuncio(a.tipo, a.m2, a.cantidad) for a in self.anuncios),
        )


class ComercioEditadoIn(ComercioIn):
    version: int = Field(ge=0)


class BajaIn(BaseModel):
    desde: date
    motivo: str = Field(max_length=400)


class DocumentoNuevoIn(BaseModel):
    descripcion: str = Field(max_length=200)
    nombre: str = Field(max_length=300)
    contenido: Annotated[Base64Bytes, Field(max_length=MAX_BASE64)]


# --- Salidas -----------------------------------------------------------------------------------


class DocumentoOut(BaseModel):
    id: uuid.UUID
    descripcion: str
    nombre_archivo: str
    tipo: str
    tamano: int
    subido_en: datetime
    subido_por: str


class CambioOut(BaseModel):
    en: datetime
    por: str
    que: str
    campos: dict[str, list[str]]


class _ConControl(BaseModel):
    observaciones: str
    baja_el: date | None
    motivo_baja: str
    version: int
    actualizado_en: datetime | None
    actualizado_por: str


class DomicilioOut(DomicilioIn):
    linea: str


class ContribuyenteDatosOut(_ConControl):
    documento: str
    empresa: bool
    nombre: str
    apellido: str
    nombres: str
    razon_social: str
    naturaleza: str
    condicion_iva: str
    categoria_monotributo: str
    ingresos_brutos: str
    riva: bool
    real: DomicilioOut
    fiscal: DomicilioOut | None
    avisos: DomicilioOut | None
    celular: str
    telefono: str
    correo: str
    representante: str
    representante_documento: str
    representante_cargo: str
    representante_celular: str
    representante_correo: str


class InmuebleDatosOut(_ConControl):
    partes: DomicilioOut
    distrito: str
    tipo: str
    categoria: str
    propiedad_horizontal: bool
    unidades_excedentes: int
    subdivision: str
    unidades_resultantes: int | None
    consorcio: str
    cloaca: bool | None
    superficie: Decimal | None
    superficie_cubierta: Decimal | None
    vivienda_unica: bool
    latitud: Decimal | None
    longitud: Decimal | None


class AnuncioOut(BaseModel):
    tipo: str
    m2: Decimal
    cantidad: int
    linea: str


class ComercioDatosOut(_ConControl):
    id: uuid.UUID
    titular_id: uuid.UUID
    titular: str
    titular_documento: str
    titular_condicion_iva: str
    solicitud_id: uuid.UUID | None
    nombre: str
    rubro: str
    partes: DomicilioOut
    nomenclatura: str
    numero: str
    modalidad: str
    regimen: str
    zona: str
    inicio_el: date | None
    inscripto_el: date | None
    superficie: Decimal | None
    tenencia: str
    galeria: str
    ingresos: Decimal | None
    ingresos_mes: date | None
    declarado_el: date | None
    estacional: bool
    alumnos: int | None
    libreta_vence_el: date | None
    manipulacion_vence_el: date | None
    concesion_hasta: date | None
    mesas_m2: Decimal | None
    boxes: int
    anuncios: list[AnuncioOut]
    celular: str
    correo: str
    latitud: Decimal | None
    longitud: Decimal | None


class PorUnirOut(BaseModel):
    id: uuid.UUID
    nombre: str
    domicilio: str


class _Registro(BaseModel):
    documentos: list[DocumentoOut]
    cambios: list[CambioOut]
    puede_editar: bool


class RegistroContribuyenteOut(_Registro):
    datos: ContribuyenteDatosOut
    falta: list[str]
    por_unir: list[PorUnirOut]  # sus trámites de Habilitaciones, sin comercio en Rentas


class RegistroInmuebleOut(_Registro):
    datos: InmuebleDatosOut | None  # None: solo está en los informes
    falta: list[str]


class PapelOut(BaseModel):
    nombre: str
    obligatorio: bool
    presentado: bool


class InspeccionOut(BaseModel):
    fecha: date
    inspector: str
    conforme: bool
    observaciones: str


class DecretoOut(BaseModel):
    tipo: str
    numero: int
    anio: int
    fecha: date


class HabilitacionOut(BaseModel):
    """Lo que lleva Habilitaciones, para verlo sin salir de la ficha."""

    id: uuid.UUID
    estado: str
    provisoria_en: date
    definitiva_en: date | None
    vence_el: date | None
    observaciones: str
    subsanar_hasta: date | None
    inspecciones: list[InspeccionOut]
    decretos: list[DecretoOut]


class RegistroComercioOut(_Registro):
    datos: ComercioDatosOut
    falta: list[str]
    por_unir: list[PorUnirOut]
    encuadre: str
    habilitacion: HabilitacionOut | None
    estado_solicitud: str
    papeles: list[PapelOut]
    requisitos: list[str]


class ListasOut(BaseModel):
    calles: list[str]
    barrios: list[str]
    rubros: list[str]
    papeles: list[str]


@dataclass(frozen=True, slots=True)
class _Comun:
    documentos: list[DocumentoOut]
    cambios: list[CambioOut]


def _comun[M](r: Registro[M]) -> _Comun:
    return _Comun(
        [DocumentoOut.model_validate(d, from_attributes=True) for d in r.documentos],
        [CambioOut.model_validate(c, from_attributes=True) for c in r.cambios],
    )


def _por_unir_out(filas: list[registro.PorUnir]) -> list[PorUnirOut]:
    return [PorUnirOut.model_validate(x, from_attributes=True) for x in filas]


def _domicilio_out(d: Domicilio | None) -> DomicilioOut | None:
    return None if d is None else DomicilioOut(**asdict(d), linea=d.linea())


def _planos(d: DatosContribuyente | DatosInmueble | DatosComercio) -> dict[str, Any]:
    """Los datos, con cada domicilio también en un renglón."""
    salida = {f.name: getattr(d, f.name) for f in fields(d)}
    return {k: _domicilio_out(v) if isinstance(v, Domicilio) else v for k, v in salida.items()}


def _control(m: ContribuyenteModel | InmuebleModel | ComercioModel) -> dict[str, Any]:
    return {
        k: getattr(m, k)
        for k in ("baja_el", "motivo_baja", "version", "actualizado_en", "actualizado_por")
    }


def _contribuyente_out(v: registro.ContribuyenteVisto) -> ContribuyenteDatosOut:
    c, d = v.contribuyente, v.datos
    return ContribuyenteDatosOut(
        **{
            **_planos(d),
            **_control(c),
            "documento": _documento(d.documento),
            "representante_documento": _documento(d.representante_documento),
            "empresa": es_empresa(c.documento),
            "nombre": c.nombre,
        }
    )


def _inmueble_out(v: registro.InmuebleVisto | None) -> InmuebleDatosOut | None:
    if v is None:
        return None
    datos = _planos(v.datos)
    del datos["nomenclatura"]
    return InmuebleDatosOut(**datos, **_control(v.inmueble))


def _comercio_out(v: registro.ComercioVisto) -> ComercioDatosOut:
    x, d, t = v.comercio, v.datos, v.titular
    return ComercioDatosOut(
        **{
            **_planos(d),
            **_control(x),
            "numero": x.numero or "",
            "anuncios": [
                AnuncioOut(tipo=a.tipo, m2=a.m2, cantidad=a.cantidad, linea=a.linea())
                for a in d.anuncios
            ],
        },
        id=x.id,
        titular_id=t.id,
        titular=t.nombre,
        titular_documento=_documento(t.cuit or t.documento),
        titular_condicion_iva=t.condicion_iva,
        solicitud_id=x.solicitud_id,
    )


def _habilitacion_out(f: FichaHabilitacion | None) -> HabilitacionOut | None:
    if f is None:
        return None
    h = f.habilitacion
    return HabilitacionOut(
        id=h.id,
        estado=etiqueta_habilitacion(f.estado),
        provisoria_en=h.provisoria_en,
        definitiva_en=h.definitiva_en,
        vence_el=h.vence_el,
        observaciones=h.observaciones,
        subsanar_hasta=h.subsanar_hasta,
        inspecciones=[
            InspeccionOut.model_validate(i, from_attributes=True) for i in f.inspecciones
        ],
        decretos=[
            DecretoOut.model_validate(d, from_attributes=True)
            for d in f.decretos
            if d.id not in f.anulados
        ],
    )


# --- Contribuyentes ----------------------------------------------------------------------------


@router.get("/listas", response_model=ListasOut)
async def listas(alcance: AlcanceDep, session: SessionDep) -> ListasOut:
    """Calles, barrios y rubros para elegir al cargar."""
    return ListasOut.model_validate(
        await _hacer(registro.listas(session, alcance)), from_attributes=True
    )


@router.post("/personas", response_model=IdOut, status_code=201)
async def crear_contribuyente(
    datos: ContribuyenteIn, alcance: AlcanceDep, session: SessionDep
) -> IdOut:
    return IdOut(id=await _hacer(registro.crear_contribuyente(session, alcance, datos.datos())))


@router.get("/personas/{id_persona}/registro", response_model=RegistroContribuyenteOut)
async def ver_contribuyente(
    id_persona: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> RegistroContribuyenteOut:
    r = await _hacer(registro.registro_de_contribuyente(session, alcance, id_persona))
    assert r.datos is not None
    c = _comun(r)
    return RegistroContribuyenteOut(
        datos=_contribuyente_out(r.datos),
        falta=r.datos.falta,
        por_unir=_por_unir_out(r.datos.por_unir),
        documentos=c.documentos,
        cambios=c.cambios,
        puede_editar=r.puede_editar,
    )


@router.put("/personas/{id_persona}/registro", status_code=204)
async def modificar_contribuyente(
    id_persona: uuid.UUID,
    datos: ContribuyenteEditadoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> Response:
    await _hacer(
        registro.modificar_contribuyente(session, alcance, id_persona, datos.datos(), datos.version)
    )
    return Response(status_code=204)


# --- Inmuebles ---------------------------------------------------------------------------------


@router.post("/personas/{id_persona}/inmuebles", status_code=204)
async def crear_inmueble(
    id_persona: uuid.UUID, datos: InmuebleNuevoIn, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(
        registro.crear_inmueble(session, alcance, id_persona, datos.con(datos.nomenclatura))
    )
    return Response(status_code=204)


@router.get("/inmuebles/{nomenclatura}/registro", response_model=RegistroInmuebleOut)
async def ver_inmueble(
    nomenclatura: NomenclaturaPath, alcance: AlcanceDep, session: SessionDep
) -> RegistroInmuebleOut:
    r = await _hacer(registro.registro_de_inmueble(session, alcance, nomenclatura))
    c = _comun(r)
    return RegistroInmuebleOut(
        datos=_inmueble_out(r.datos),
        falta=[] if r.datos is None else r.datos.falta,
        documentos=c.documentos,
        cambios=c.cambios,
        puede_editar=r.puede_editar,
    )


@router.put("/inmuebles/{nomenclatura}/registro", status_code=204)
async def modificar_inmueble(
    nomenclatura: NomenclaturaPath,
    datos: InmuebleEditadoIn,
    alcance: AlcanceDep,
    session: SessionDep,
) -> Response:
    await _hacer(
        registro.modificar_inmueble(session, alcance, datos.con(nomenclatura), datos.version)
    )
    return Response(status_code=204)


# --- Comercios ---------------------------------------------------------------------------------


@router.post("/personas/{id_persona}/comercios", response_model=IdOut, status_code=201)
async def crear_comercio(
    id_persona: uuid.UUID, datos: ComercioIn, alcance: AlcanceDep, session: SessionDep
) -> IdOut:
    return IdOut(
        id=await _hacer(
            registro.crear_comercio(session, alcance, id_persona, datos.datos(), datos.solicitud_id)
        )
    )


@router.get("/comercios/{id_comercio}/registro", response_model=RegistroComercioOut)
async def ver_comercio(
    id_comercio: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> RegistroComercioOut:
    r = await _hacer(registro.registro_de_comercio(session, alcance, id_comercio))
    assert r.datos is not None
    c = _comun(r)
    return RegistroComercioOut(
        datos=_comercio_out(r.datos),
        falta=r.datos.falta,
        encuadre=r.datos.encuadre,
        habilitacion=_habilitacion_out(r.datos.habilitacion),
        estado_solicitud=r.datos.estado_solicitud,
        papeles=[PapelOut.model_validate(p, from_attributes=True) for p in r.datos.papeles],
        requisitos=r.datos.requisitos,
        por_unir=_por_unir_out(r.datos.por_unir),
        documentos=c.documentos,
        cambios=c.cambios,
        puede_editar=r.puede_editar,
    )


@router.put("/comercios/{id_comercio}/registro", status_code=204)
async def modificar_comercio(
    id_comercio: uuid.UUID, datos: ComercioEditadoIn, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(
        registro.modificar_comercio(
            session, alcance, id_comercio, datos.datos(), datos.solicitud_id, datos.version
        )
    )
    return Response(status_code=204)


# --- Baja y documentos, igual para los tres ----------------------------------------------------


def _de_persona(id_persona: uuid.UUID) -> De:
    return De(contribuyente_id=id_persona)


def _de_inmueble(nomenclatura: NomenclaturaPath) -> De:
    return De(nomenclatura=nomenclatura)


def _de_comercio(id_comercio: uuid.UUID) -> De:
    return De(comercio_id=id_comercio)


def _rutas_comunes(base: str, quien: Callable[..., De]) -> None:
    async def dar_de_baja(
        datos: BajaIn,
        alcance: AlcanceDep,
        session: SessionDep,
        de: De = Depends(quien),  # noqa: B008
    ) -> Response:
        await _hacer(registro.dar_de_baja(session, alcance, de, datos.desde, datos.motivo))
        return Response(status_code=204)

    async def reactivar(
        alcance: AlcanceDep,
        session: SessionDep,
        de: De = Depends(quien),  # noqa: B008
    ) -> Response:
        await _hacer(registro.reactivar(session, alcance, de))
        return Response(status_code=204)

    async def subir_documento(
        datos: DocumentoNuevoIn,
        alcance: AlcanceDep,
        session: SessionDep,
        de: De = Depends(quien),  # noqa: B008
    ) -> IdOut:
        return IdOut(
            id=await _hacer(
                registro.subir_documento(
                    session, alcance, de, datos.descripcion, datos.nombre, datos.contenido
                )
            )
        )

    router.add_api_route(f"{base}/baja", dar_de_baja, methods=["POST"], status_code=204)
    router.add_api_route(f"{base}/baja", reactivar, methods=["DELETE"], status_code=204)
    router.add_api_route(
        f"{base}/documentos",
        subir_documento,
        methods=["POST"],
        status_code=201,
        response_model=IdOut,
    )


_rutas_comunes("/personas/{id_persona}", _de_persona)
_rutas_comunes("/inmuebles/{nomenclatura}", _de_inmueble)
_rutas_comunes("/comercios/{id_comercio}", _de_comercio)


@router.get("/documentos/{id_documento}")
async def bajar_documento(
    id_documento: uuid.UUID,
    alcance: AlcanceDep,
    session: SessionDep,
    ver: Annotated[bool, Query()] = False,
) -> Response:
    """Para bajar, o para verlo en la pantalla (``?ver=true``, solo PDF e imágenes)."""
    d, contenido, a_la_vista = await _hacer(registro.documento(session, alcance, id_documento))
    simple = re.sub(r"[^A-Za-z0-9._-]", "_", d.nombre_archivo)
    return Response(
        content=contenido,
        media_type=d.tipo,
        headers={
            "Content-Disposition": (
                f"{'inline' if ver and a_la_vista else 'attachment'}; "
                f"filename=\"{simple}\"; filename*=UTF-8''{quote(d.nombre_archivo)}"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documentos/{id_documento}", status_code=204)
async def quitar_documento(
    id_documento: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> Response:
    await _hacer(registro.quitar_documento(session, alcance, id_documento))
    return Response(status_code=204)
