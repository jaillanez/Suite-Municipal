"""API de lo que carga Rentas: contribuyentes, inmuebles, comercios y su documentación."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Base64Bytes, BaseModel, Field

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
from municipal.modules.rentas.domain.registro import (
    Condicion,
    DatosComercio,
    DatosContribuyente,
    DatosInmueble,
    TipoInmueble,
)
from municipal.modules.rentas.infrastructure.models import ContribuyenteModel, InmuebleModel

router = APIRouter(prefix="/api/v1/rentas/contribuyentes", tags=["rentas"])

MAX_BASE64 = 14_000_000  # 10 MB en base64

# --- Entradas ----------------------------------------------------------------------------------


class ContribuyenteIn(BaseModel):
    documento: str = Field(max_length=20)
    nombre: str = Field(max_length=300)
    domicilio: str = Field(default="", max_length=300)
    celular: str = Field(default="", max_length=60)
    telefono: str = Field(default="", max_length=60)
    correo: str = Field(default="", max_length=300)
    representante: str = Field(default="", max_length=300)
    observaciones: str = Field(default="", max_length=2000)

    def datos(self) -> DatosContribuyente:
        return DatosContribuyente(
            documento=self.documento,
            nombre=self.nombre,
            domicilio=self.domicilio,
            celular=self.celular,
            telefono=self.telefono,
            correo=self.correo,
            representante=self.representante,
            observaciones=self.observaciones,
        )


class ContribuyenteEditadoIn(ContribuyenteIn):
    version: int = Field(ge=0)


class UbicacionIn(BaseModel):
    latitud: Decimal | None = Field(default=None, ge=-90, le=90)
    longitud: Decimal | None = Field(default=None, ge=-180, le=180)


class InmuebleDatosIn(UbicacionIn):
    domicilio: str = Field(max_length=300)
    tipo: TipoInmueble
    barrio: str = Field(default="", max_length=200)
    categoria: str = Field(default="", max_length=1)
    propiedad_horizontal: bool = False
    superficie: Decimal | None = Field(default=None, gt=0, lt=1_000_000_000)
    observaciones: str = Field(default="", max_length=2000)

    def datos(self, nomenclatura: str) -> DatosInmueble:
        return DatosInmueble(
            nomenclatura=nomenclatura,
            domicilio=self.domicilio,
            tipo=self.tipo,
            barrio=self.barrio,
            categoria=self.categoria,
            propiedad_horizontal=self.propiedad_horizontal,
            superficie=self.superficie,
            latitud=self.latitud,
            longitud=self.longitud,
            observaciones=self.observaciones,
        )


class InmuebleNuevoIn(InmuebleDatosIn):
    nomenclatura: str = Field(max_length=30)


class InmuebleEditadoIn(InmuebleDatosIn):
    version: int = Field(ge=0)


class ComercioIn(UbicacionIn):
    solicitud_id: uuid.UUID | None = None  # su trámite en Habilitaciones
    nombre: str = Field(default="", max_length=300)
    rubro: str = Field(default="", max_length=200)
    domicilio: str = Field(default="", max_length=300)
    nomenclatura: str = Field(default="", max_length=30)
    numero: str = Field(default="", max_length=30)
    condicion: Condicion
    inicio_el: date
    celular: str = Field(default="", max_length=60)
    correo: str = Field(default="", max_length=300)
    observaciones: str = Field(default="", max_length=2000)

    def datos(self) -> DatosComercio:
        return DatosComercio(
            nombre=self.nombre,
            rubro=self.rubro,
            domicilio=self.domicilio,
            condicion=self.condicion,
            inicio_el=self.inicio_el,
            numero=self.numero,
            nomenclatura=self.nomenclatura,
            celular=self.celular,
            correo=self.correo,
            latitud=self.latitud,
            longitud=self.longitud,
            observaciones=self.observaciones,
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


class ContribuyenteDatosOut(_ConControl):
    documento: str
    nombre: str
    domicilio: str
    celular: str
    telefono: str
    correo: str
    representante: str


class InmuebleDatosOut(_ConControl):
    domicilio: str
    barrio: str
    tipo: TipoInmueble
    categoria: str
    propiedad_horizontal: bool
    superficie: Decimal | None
    latitud: Decimal | None
    longitud: Decimal | None


class ComercioDatosOut(_ConControl):
    id: uuid.UUID
    titular_id: uuid.UUID
    titular: str
    titular_documento: str
    solicitud_id: uuid.UUID | None
    nombre: str
    rubro: str
    domicilio: str
    nomenclatura: str
    numero: str
    condicion: Condicion
    inicio_el: date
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
    por_unir: list[PorUnirOut]  # sus trámites de Habilitaciones, sin comercio en Rentas


class RegistroInmuebleOut(_Registro):
    datos: InmuebleDatosOut | None  # None: solo está en los informes


class RegistroComercioOut(_Registro):
    datos: ComercioDatosOut
    por_unir: list[PorUnirOut]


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


def _contribuyente_out(c: ContribuyenteModel) -> ContribuyenteDatosOut:
    return ContribuyenteDatosOut(
        documento=_documento(c.cuit or c.documento),
        nombre=c.nombre,
        domicilio=c.domicilio,
        celular=c.celular,
        telefono=c.telefono,
        correo=c.correo,
        representante=c.representante,
        observaciones=c.observaciones,
        baja_el=c.baja_el,
        motivo_baja=c.motivo_baja,
        version=c.version,
        actualizado_en=c.actualizado_en,
        actualizado_por=c.actualizado_por,
    )


def _inmueble_out(i: InmuebleModel | None) -> InmuebleDatosOut | None:
    return None if i is None else InmuebleDatosOut.model_validate(i, from_attributes=True)


def _comercio_out(v: registro.ComercioVisto) -> ComercioDatosOut:
    x, s, t = v.comercio, v.solicitud, v.titular
    return ComercioDatosOut(
        id=x.id,
        titular_id=t.id,
        titular=t.nombre,
        titular_documento=_documento(t.cuit or t.documento),
        solicitud_id=x.solicitud_id,
        nombre=x.nombre if s is None else s.nombre_fantasia or s.razon_social,
        rubro=x.rubro if s is None else s.rubro,
        domicilio=x.domicilio if s is None else f"{s.calle} {s.numero_puerta}".strip(),
        nomenclatura=x.nomenclatura if s is None else s.nomenclatura_catastral,
        numero=x.numero or "",
        condicion=Condicion(x.condicion),
        inicio_el=x.inicio_el,
        celular=x.celular,
        correo=x.correo,
        latitud=x.latitud,
        longitud=x.longitud,
        observaciones=x.observaciones,
        baja_el=x.baja_el,
        motivo_baja=x.motivo_baja,
        version=x.version,
        actualizado_en=x.actualizado_en,
        actualizado_por=x.actualizado_por,
    )


# --- Contribuyentes ----------------------------------------------------------------------------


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
        datos=_contribuyente_out(r.datos.contribuyente),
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
        registro.crear_inmueble(session, alcance, id_persona, datos.datos(datos.nomenclatura))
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
        registro.modificar_inmueble(session, alcance, datos.datos(nomenclatura), datos.version)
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
