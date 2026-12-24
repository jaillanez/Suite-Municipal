"""Alta, edición y baja de contribuyentes, inmuebles y comercios, con su documentación.

Quién: carga la oficina de Rentas o un administrador; lo ven además las oficinas de consulta.

- Lo cargado acá no se mezcla con los informes del sistema actual: subir o borrar un Excel no lo
  cambia, y manda sobre el padrón al mostrarse.
- Nada se borra: la baja lleva fecha y motivo, y un archivo quitado queda guardado.
- Un comercio que ya está en Habilitaciones se une a su trámite; el nombre, el rubro y el domicilio
  salen de ahí.
- Cada cambio queda en ``rentas.cambio`` con lo anterior y lo nuevo. A la auditoría general va solo
  qué campos cambiaron, sin los datos.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal
from enum import Enum

from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.habilitaciones.infrastructure.models import SolicitudModel
from municipal.modules.rentas.application.fichas import (
    _confirmar,
    _contribuyente,
    _id_de,
    _que_exista,
)
from municipal.modules.rentas.application.informes import _exigir_ve_todas
from municipal.modules.rentas.application.liquidaciones import _de_la_persona
from municipal.modules.rentas.application.servicio import NoExiste, Repetido, _exigir_opera
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.domain.contribuyente import clave
from municipal.modules.rentas.domain.registro import (
    A_LA_VISTA,
    DatosComercio,
    DatosContribuyente,
    DatosInmueble,
    validar_archivo,
    validar_comercio,
    validar_contribuyente,
    validar_inmueble,
)
from municipal.modules.rentas.infrastructure.models import (
    CambioModel,
    ComercioModel,
    ContribuyenteModel,
    DocumentoModel,
    InmuebleModel,
)
from municipal.shared.domain.tiempo import ahora_utc

MAXIMO_CAMBIOS = 100
OTRO_LO_CAMBIO = "Otra persona cambió estos datos mientras los editabas. Volvé a abrir la ficha."

ETIQUETAS = {
    "documento": "DNI o CUIT",
    "cuit": "CUIT",
    "nombre": "Nombre",
    "domicilio": "Domicilio",
    "celular": "Celular",
    "telefono": "Otro teléfono",
    "correo": "Correo",
    "representante": "Representante",
    "observaciones": "Observaciones",
    "barrio": "Barrio",
    "tipo": "Edificado o baldío",
    "categoria": "Categoría",
    "propiedad_horizontal": "Propiedad horizontal",
    "superficie": "Superficie",
    "latitud": "Latitud",
    "longitud": "Longitud",
    "numero": "Número de comercio",
    "rubro": "Rubro",
    "nomenclatura": "Nomenclatura",
    "condicion": "Condición ante ARCA",
    "inicio_el": "Inicio de actividades",
}
VALORES = {
    "edificado": "Edificado",
    "baldio": "Baldío",
    "monotributo": "Monotributo",
    "general": "Régimen general",
    "sin_inscripcion": "Sin inscripción",
}


@dataclass(frozen=True, slots=True)
class De:
    """De quién es un archivo o un cambio: de uno solo de los tres."""

    contribuyente_id: uuid.UUID | None = None
    nomenclatura: str | None = None
    comercio_id: uuid.UUID | None = None

    @property
    def entidad(self) -> tuple[str, str]:
        if self.contribuyente_id is not None:
            return "contribuyente", str(self.contribuyente_id)
        if self.comercio_id is not None:
            return "comercio", str(self.comercio_id)
        return "inmueble", self.nomenclatura or ""


@dataclass(frozen=True, slots=True)
class Registro[M]:
    datos: M | None
    documentos: Sequence[DocumentoModel]
    cambios: Sequence[CambioModel]
    puede_editar: bool


@dataclass(frozen=True, slots=True)
class PorUnir:
    """Un trámite de Habilitaciones que todavía no está unido a un comercio de Rentas."""

    id: uuid.UUID
    nombre: str
    domicilio: str


@dataclass(frozen=True, slots=True)
class ContribuyenteVisto:
    contribuyente: ContribuyenteModel
    por_unir: list[PorUnir]


@dataclass(frozen=True, slots=True)
class ComercioVisto:
    comercio: ComercioModel
    solicitud: SolicitudModel | None
    titular: ContribuyenteModel
    por_unir: list[PorUnir]


# --- Cambios -----------------------------------------------------------------------------------


def _visible(campo: str, valor: object) -> str:
    if valor is None or valor == "":
        return ""
    if isinstance(valor, bool):
        return "Sí" if valor else "No"
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, Decimal):
        return f"{valor:f}".replace(".", ",")
    texto = str(valor)
    return VALORES.get(texto, texto) if campo in ("tipo", "condicion") else texto


def _anotar(
    session: AsyncSession, alcance: Alcance, de: De, que: str, campos: dict[str, list[str]]
) -> None:
    session.add(
        CambioModel(
            id=uuid.uuid4(),
            contribuyente_id=de.contribuyente_id,
            nomenclatura=de.nomenclatura,
            comercio_id=de.comercio_id,
            en=ahora_utc(),
            por=_firma(alcance.actor),
            que=que,
            campos=campos,
        )
    )
    entidad, id_ = de.entidad
    _evento(
        session,
        alcance.actor,
        "rentas.registro_cambiado",
        entidad,
        id_,
        {"campos": sorted(campos)},
    )


type Editable = ContribuyenteModel | InmuebleModel | ComercioModel


def _aplicar(modelo: Editable, nuevos: dict[str, object], alcance: Alcance) -> dict[str, list[str]]:
    """Copia lo nuevo y devuelve lo que cambió: {etiqueta: [antes, después]}."""
    cambios: dict[str, list[str]] = {}
    for campo, valor in nuevos.items():
        if isinstance(valor, Enum):
            valor = valor.value
        antes = _visible(campo, getattr(modelo, campo))
        despues = _visible(campo, valor)
        if antes != despues:
            cambios[ETIQUETAS[campo]] = [antes, despues]
        setattr(modelo, campo, valor)
    if cambios:
        _tocar(modelo, alcance)
    return cambios


def _tocar(modelo: Editable, alcance: Alcance) -> None:
    modelo.version = (modelo.version or 0) + 1
    modelo.actualizado_en = ahora_utc()
    modelo.actualizado_por = _firma(alcance.actor)


def _misma_version(modelo: Editable, version: int) -> None:
    if modelo.version != version:
        raise Repetido(OTRO_LO_CAMBIO)


def _campos(d: DatosContribuyente | DatosInmueble | DatosComercio) -> dict[str, object]:
    return {f.name: getattr(d, f.name) for f in fields(d)}


async def _guardar(session: AsyncSession, repetido: str) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(repetido) from exc


# --- Contribuyentes ----------------------------------------------------------------------------

YA_ESTA = "Ya hay un contribuyente con ese DNI o CUIT."


def _de_contribuyente(d: DatosContribuyente, cuit_anterior: str) -> dict[str, object]:
    campos = _campos(d)
    campos["documento"] = clave(d.documento)
    # Con el DNI solo no se pierde el CUIT que ya se había cargado de la misma persona.
    if len(d.documento) == 11:
        campos["cuit"] = d.documento
    elif cuit_anterior and clave(cuit_anterior) != campos["documento"]:
        campos["cuit"] = ""
    return campos


async def crear_contribuyente(
    session: AsyncSession, alcance: Alcance, datos: DatosContribuyente
) -> uuid.UUID:
    await _exigir_opera(session, alcance)
    d = validar_contribuyente(datos)
    id_ = await _id_de(session, d.documento)
    c = await _para_editar(session, id_)
    if c.version:
        raise Repetido(YA_ESTA)
    campos = _aplicar(c, _de_contribuyente(d, c.cuit), alcance)
    _anotar(session, alcance, De(contribuyente_id=id_), "Alta", campos)
    await _guardar(session, YA_ESTA)
    return id_


async def _para_editar(session: AsyncSession, id_: uuid.UUID) -> ContribuyenteModel:
    c = await session.get(ContribuyenteModel, id_, with_for_update=True, populate_existing=True)
    if c is None:
        raise NoExiste("Esa ficha no existe.")
    return c


async def modificar_contribuyente(
    session: AsyncSession,
    alcance: Alcance,
    id_: uuid.UUID,
    datos: DatosContribuyente,
    version: int,
) -> None:
    await _exigir_opera(session, alcance)
    d = validar_contribuyente(datos)
    c = await _para_editar(session, id_)
    _misma_version(c, version)
    que = "Modificación" if c.version else "Alta"
    if campos := _aplicar(c, _de_contribuyente(d, c.cuit), alcance):
        _anotar(session, alcance, De(contribuyente_id=id_), que, campos)
    await _guardar(session, YA_ESTA)


# --- Inmuebles ---------------------------------------------------------------------------------


async def crear_inmueble(
    session: AsyncSession, alcance: Alcance, titular: uuid.UUID, datos: DatosInmueble
) -> str:
    await _exigir_opera(session, alcance)
    d = validar_inmueble(datos)
    await _contribuyente(session, titular)
    ya_esta = (
        "Esa nomenclatura ya está cargada. Si es de esta persona, usá «Vincular uno ya cargado»."
    )
    try:
        await _que_exista(session, d.nomenclatura)
    except NoExiste:
        pass
    else:
        raise Repetido(ya_esta)
    await _poner_inmueble(session, alcance, d, None)
    await session.flush()
    await _confirmar(session, alcance, titular, d.nomenclatura)
    await _guardar(session, ya_esta)
    return d.nomenclatura


async def modificar_inmueble(
    session: AsyncSession, alcance: Alcance, datos: DatosInmueble, version: int
) -> None:
    """Corrige o completa. De un inmueble que solo estaba en un informe guarda lo cargado aparte."""
    await _exigir_opera(session, alcance)
    d = validar_inmueble(datos)
    await _que_exista(session, d.nomenclatura)
    i = await session.get(
        InmuebleModel, d.nomenclatura, with_for_update=True, populate_existing=True
    )
    if (0 if i is None else i.version) != version:
        raise Repetido(OTRO_LO_CAMBIO)
    await _poner_inmueble(session, alcance, d, i)
    await _guardar(session, OTRO_LO_CAMBIO)


async def _poner_inmueble(
    session: AsyncSession, alcance: Alcance, d: DatosInmueble, i: InmuebleModel | None
) -> None:
    que = "Modificación"
    if i is None:
        que = "Alta"
        i = InmuebleModel(nomenclatura=d.nomenclatura, motivo_baja="", version=0)
        session.add(i)
    campos = _campos(d)
    del campos["nomenclatura"]
    if cambios := _aplicar(i, campos, alcance):
        _anotar(session, alcance, De(nomenclatura=d.nomenclatura), que, cambios)


# --- Comercios ---------------------------------------------------------------------------------


async def _solicitud_de(
    session: AsyncSession, titular: ContribuyenteModel, id_: uuid.UUID
) -> SolicitudModel:
    s = await session.get(SolicitudModel, id_)
    if s is None or not s.dni or clave(s.dni) != titular.documento:
        raise RentasInvalida("Esa habilitación no es de este contribuyente.")
    return s


def _de_habilitaciones(s: SolicitudModel, d: DatosComercio) -> DatosComercio:
    """Completa lo que ya dice el trámite, para validar; no se guarda dos veces."""
    return DatosComercio(
        **{
            **{f.name: getattr(d, f.name) for f in fields(d)},
            "nombre": s.nombre_fantasia or s.razon_social,
            "rubro": s.rubro,
            "domicilio": f"{s.calle} {s.numero_puerta}".strip(),
            "nomenclatura": "",
        }
    )


async def _comercio(
    session: AsyncSession,
    titular: ContribuyenteModel,
    datos: DatosComercio,
    solicitud_id: uuid.UUID | None,
) -> dict[str, object]:
    if solicitud_id is None:
        return _campos(validar_comercio(datos, _hoy()))
    s = await _solicitud_de(session, titular, solicitud_id)
    campos = _campos(validar_comercio(_de_habilitaciones(s, datos), _hoy()))
    for repetido in ("nombre", "rubro", "domicilio", "nomenclatura"):
        campos[repetido] = ""
    return campos


COMERCIO_REPETIDO = "Ese número de comercio o esa habilitación ya están en otro comercio cargado."


async def crear_comercio(
    session: AsyncSession,
    alcance: Alcance,
    titular: uuid.UUID,
    datos: DatosComercio,
    solicitud_id: uuid.UUID | None,
) -> uuid.UUID:
    await _exigir_opera(session, alcance)
    c = await _contribuyente(session, titular)
    campos = await _comercio(session, c, datos, solicitud_id)
    nuevo = ComercioModel(
        id=uuid.uuid4(),
        contribuyente_id=titular,
        solicitud_id=solicitud_id,
        motivo_baja="",
        version=0,
    )
    cambios = _aplicar(nuevo, campos, alcance)
    session.add(nuevo)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(COMERCIO_REPETIDO) from exc
    _anotar(session, alcance, De(comercio_id=nuevo.id), "Alta", cambios)
    id_ = nuevo.id
    await session.commit()
    return id_


async def modificar_comercio(
    session: AsyncSession,
    alcance: Alcance,
    id_: uuid.UUID,
    datos: DatosComercio,
    solicitud_id: uuid.UUID | None,
    version: int,
) -> None:
    await _exigir_opera(session, alcance)
    x = await _comercio_para_editar(session, id_)
    _misma_version(x, version)
    titular = await _contribuyente(session, x.contribuyente_id)
    campos = await _comercio(session, titular, datos, solicitud_id)
    cambios = _aplicar(x, campos, alcance)
    if x.solicitud_id != solicitud_id:
        cambios["Habilitación"] = [
            "Unida" if x.solicitud_id else "",
            "Unida" if solicitud_id else "",
        ]
        x.solicitud_id = solicitud_id
        _tocar(x, alcance)
    if cambios:
        _anotar(session, alcance, De(comercio_id=id_), "Modificación", cambios)
    await _guardar(session, COMERCIO_REPETIDO)


async def _comercio_para_editar(session: AsyncSession, id_: uuid.UUID) -> ComercioModel:
    x = await session.get(ComercioModel, id_, with_for_update=True, populate_existing=True)
    if x is None:
        raise NoExiste("Ese comercio no existe.")
    return x


# --- Baja --------------------------------------------------------------------------------------


async def _editable(session: AsyncSession, de: De) -> Editable:
    if de.contribuyente_id is not None:
        return await _para_editar(session, de.contribuyente_id)
    if de.comercio_id is not None:
        return await _comercio_para_editar(session, de.comercio_id)
    i = await session.get(
        InmuebleModel, de.nomenclatura, with_for_update=True, populate_existing=True
    )
    if i is None:
        raise RentasInvalida("Primero completá los datos del inmueble con «Modificar».")
    return i


async def dar_de_baja(
    session: AsyncSession, alcance: Alcance, de: De, desde: date, motivo: str
) -> None:
    await _exigir_opera(session, alcance)
    limpio = " ".join(motivo.split())
    if not 3 <= len(limpio) <= 300:
        raise RentasInvalida("Escribí el motivo de la baja, con hasta 300 letras.")
    if desde > _hoy():
        raise RentasInvalida("La fecha de la baja no puede ser futura.")
    m = await _editable(session, de)
    if not m.version:
        raise RentasInvalida("Primero completá sus datos con «Modificar».")
    if m.baja_el is not None:
        raise RentasInvalida("Ya está dado de baja.")
    if isinstance(m, ComercioModel) and desde < m.inicio_el:
        raise RentasInvalida("La baja no puede ser anterior al inicio de actividades.")
    m.baja_el, m.motivo_baja = desde, limpio
    _tocar(m, alcance)
    _anotar(
        session,
        alcance,
        de,
        "Baja",
        {"Desde": ["", _visible("", desde)], "Motivo": ["", limpio]},
    )
    await session.commit()


async def reactivar(session: AsyncSession, alcance: Alcance, de: De) -> None:
    await _exigir_opera(session, alcance)
    m = await _editable(session, de)
    if m.baja_el is None:
        raise RentasInvalida("No está dado de baja.")
    m.baja_el, m.motivo_baja = None, ""
    _tocar(m, alcance)
    _anotar(session, alcance, de, "Se volvió a dar de alta", {})
    await session.commit()


# --- Documentación -----------------------------------------------------------------------------


async def _que_haya(session: AsyncSession, de: De) -> None:
    if de.contribuyente_id is not None:
        await _contribuyente(session, de.contribuyente_id)
    elif de.comercio_id is not None:
        if await session.get(ComercioModel, de.comercio_id) is None:
            raise NoExiste("Ese comercio no existe.")
    else:
        await _que_exista(session, de.nomenclatura or "")


async def subir_documento(
    session: AsyncSession,
    alcance: Alcance,
    de: De,
    descripcion: str,
    nombre: str,
    contenido: bytes,
) -> uuid.UUID:
    await _exigir_opera(session, alcance)
    que_es = " ".join(descripcion.split())
    if not 2 <= len(que_es) <= 120:
        raise RentasInvalida("Escribí qué es el documento, por ejemplo «Escritura».")
    a = validar_archivo(nombre, contenido, get_settings().rentas_archivo_max_mb)
    await _que_haya(session, de)
    d = DocumentoModel(
        id=uuid.uuid4(),
        contribuyente_id=de.contribuyente_id,
        nomenclatura=de.nomenclatura,
        comercio_id=de.comercio_id,
        descripcion=que_es,
        nombre_archivo=a.nombre,
        tipo=a.tipo,
        tamano=len(a.contenido),
        contenido=a.contenido,
        subido_en=ahora_utc(),
        subido_por=_firma(alcance.actor),
        quitado_por="",
    )
    id_ = d.id
    session.add(d)
    _anotar(session, alcance, de, f"Subió el documento «{que_es}»", {})
    await session.commit()
    return id_


async def documento(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID
) -> tuple[DocumentoModel, bytes, bool]:
    """El archivo, su contenido y si el navegador lo puede mostrar."""
    await _exigir_ve_todas(session, alcance)
    d = await session.get(DocumentoModel, id_)
    if d is None or d.quitado_en is not None:
        raise NoExiste("Ese documento no existe.")
    contenido = await session.scalar(
        select(DocumentoModel.contenido).where(DocumentoModel.id == id_)
    )
    return d, contenido or b"", d.tipo in A_LA_VISTA


async def quitar_documento(session: AsyncSession, alcance: Alcance, id_: uuid.UUID) -> None:
    await _exigir_opera(session, alcance)
    d = await session.get(DocumentoModel, id_, with_for_update=True)
    if d is None or d.quitado_en is not None:
        raise NoExiste("Ese documento no existe.")
    d.quitado_en, d.quitado_por = ahora_utc(), _firma(alcance.actor)
    de = De(d.contribuyente_id, d.nomenclatura, d.comercio_id)
    _anotar(session, alcance, de, f"Quitó el documento «{d.descripcion}»", {})
    await session.commit()


# --- Ver ---------------------------------------------------------------------------------------


def _suyo(modelo: type[DocumentoModel] | type[CambioModel], de: De) -> ColumnElement[bool]:
    if de.contribuyente_id is not None:
        return modelo.contribuyente_id == de.contribuyente_id
    if de.comercio_id is not None:
        return modelo.comercio_id == de.comercio_id
    return modelo.nomenclatura == de.nomenclatura


async def _registro[M](session: AsyncSession, datos: M | None, de: De, edita: bool) -> Registro[M]:
    documentos = await session.scalars(
        select(DocumentoModel)
        .where(_suyo(DocumentoModel, de), DocumentoModel.quitado_en.is_(None))
        .order_by(DocumentoModel.subido_en.desc())
    )
    cambios = await session.scalars(
        select(CambioModel)
        .where(_suyo(CambioModel, de))
        .order_by(CambioModel.en.desc())
        .limit(MAXIMO_CAMBIOS)
    )
    return Registro(datos, documentos.all(), cambios.all(), edita)


async def _por_unir(session: AsyncSession, titular: ContribuyenteModel) -> list[PorUnir]:
    """Se le ofrecen a quien carga, aunque no entre a Habilitaciones: si no los ve, los repite."""
    unidos = select(ComercioModel.solicitud_id).where(ComercioModel.solicitud_id.is_not(None))
    filas = await session.scalars(
        select(SolicitudModel)
        .where(
            _de_la_persona(SolicitudModel.dni, titular.documento),
            SolicitudModel.id.not_in(unidos),
        )
        .order_by(SolicitudModel.presentada_en.desc())
    )
    return [
        PorUnir(s.id, s.nombre_fantasia or s.razon_social, f"{s.calle} {s.numero_puerta}".strip())
        for s in filas
    ]


async def registro_de_contribuyente(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID
) -> Registro[ContribuyenteVisto]:
    a = await _exigir_ve_todas(session, alcance)
    c = await _contribuyente(session, id_)
    visto = ContribuyenteVisto(c, await _por_unir(session, c) if a.opera else [])
    return await _registro(session, visto, De(contribuyente_id=id_), a.opera)


async def registro_de_inmueble(
    session: AsyncSession, alcance: Alcance, nomenclatura: str
) -> Registro[InmuebleModel]:
    a = await _exigir_ve_todas(session, alcance)
    i = await session.get(InmuebleModel, nomenclatura)
    return await _registro(session, i, De(nomenclatura=nomenclatura), a.opera)


async def registro_de_comercio(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID
) -> Registro[ComercioVisto]:
    a = await _exigir_ve_todas(session, alcance)
    x = await session.get(ComercioModel, id_)
    if x is None:
        raise NoExiste("Ese comercio no existe.")
    s = None if x.solicitud_id is None else await session.get(SolicitudModel, x.solicitud_id)
    titular = await _contribuyente(session, x.contribuyente_id)
    visto = ComercioVisto(x, s, titular, await _por_unir(session, titular) if a.opera else [])
    return await _registro(session, visto, De(comercio_id=id_), a.opera)
