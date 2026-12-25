"""El trámite como lo hace el sitio comercio.rivadavia.gob.ar.

Mismos pasos que tenía en suite-tarjeta: primero se presenta la solicitud y se recibe un código
SOL-XXXX-XXXX; después se suben los papeles de a uno; con el código se consulta cuando se quiera.
La solicitud queda en la misma bandeja que las demás.
"""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import Float, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.habilitaciones.application import padron, servicio
from municipal.modules.habilitaciones.application.servicio import ArchivoRecibido
from municipal.modules.habilitaciones.domain import callejero
from municipal.modules.habilitaciones.domain.reglas import (
    ALFABETO_CODIGO,
    DatoInvalido,
    DatosSolicitud,
)
from municipal.modules.habilitaciones.domain.texto import normalizar
from municipal.modules.habilitaciones.infrastructure.models import (
    CalleModel,
    DocumentoRequeridoModel,
    PadronModel,
    SolicitudModel,
)
from municipal.shared.domain.tiempo import ahora_utc
from municipal.shared.infrastructure.correo import Mensaje

MAX_SUGERENCIAS = 8
MAX_CALLES = 12
UMBRAL_CALLE = 0.35
VIGENCIA_CODIGO = timedelta(days=365)


# --- Código -------------------------------------------------------------------------------------


def nuevo_codigo() -> str:
    cuerpo = "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(8))
    return f"SOL-{cuerpo[:4]}-{cuerpo[4:]}"


def normalizar_codigo(codigo: str) -> str:
    """Lo que tipea la persona: sin guiones, en minúsculas, con o sin «SOL»."""
    limpio = re.sub(r"[^A-Za-z0-9]", "", codigo).upper()
    if limpio.startswith("SOL") and len(limpio) == 11:
        limpio = limpio[3:]
    if len(limpio) == 8:
        return f"SOL-{limpio[:4]}-{limpio[4:]}"
    return codigo.strip().upper()


# --- Ayudas del formulario ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Sugerencia:
    id: uuid.UUID
    nombre: str
    domicilio: str
    rubro: str
    inscripto: bool


async def sugerencias(session: AsyncSession, q: str) -> list[Sugerencia]:
    """Comercios conocidos, para no volver a tipear. Es público: nunca el titular ni el CUIT."""
    if len(normalizar(q)) < 3 and not q.strip().isdigit():
        return []
    consulta = await padron.buscando(session, select(PadronModel), q)
    return [
        Sugerencia(
            c.id,
            c.nombre_fantasia or c.razon_social or "(sin nombre)",
            padron.domicilio_de(c),
            c.rubro,
            not c.posible_nuevo,
        )
        for c in await session.scalars(consulta.limit(MAX_SUGERENCIAS))
    ]


async def calles(session: AsyncSession, q: str) -> list[CalleModel]:
    limpio = normalizar(q)
    if len(limpio) < 3:
        return []
    await session.execute(text(f"SET LOCAL pg_trgm.word_similarity_threshold = {UMBRAL_CALLE}"))
    parecido = func.word_similarity(limpio, CalleModel.nombre_normalizado, type_=Float)
    return list(
        await session.scalars(
            select(CalleModel)
            .where(
                CalleModel.activa.is_(True),
                literal(limpio).op("<%")(CalleModel.nombre_normalizado),
            )
            .order_by(parecido.desc(), CalleModel.nombre, CalleModel.cardinal)
            .limit(MAX_CALLES)
        )
    )


def calle_con_cardinal(calle: str, cardinal: str) -> str:
    calle, cardinal = calle.strip(), cardinal.strip().upper()
    return callejero.etiqueta(calle, cardinal) if calle else ""


# --- Trámite ------------------------------------------------------------------------------------


async def presentar(
    session: AsyncSession, cfg: Settings, datos: DatosSolicitud, id_comercio: str | None
) -> tuple[SolicitudModel, str, Mensaje]:
    """Entra «recibida», sin papeles: se suben después con el código que devuelve."""
    s, _ = await servicio.crear_solicitud(
        session,
        cfg,
        datos,
        [],
        origen="WEB",
        por=servicio.POR_TITULAR,
        exigir_obligatorios=False,
        exigir_listas=False,  # el sitio deja escribir el rubro
    )
    codigo = nuevo_codigo()
    s.codigo_hash = servicio.huella(codigo)
    s.codigo_vence_en = ahora_utc() + VIGENCIA_CODIGO
    if comercio := _uuid(id_comercio):
        s.padron_id = await session.scalar(select(PadronModel.id).where(PadronModel.id == comercio))
    _evento(session, s, "habilitaciones.solicitud_presentada", {"rubro": s.rubro})
    await session.commit()
    cuerpo = (
        f"Hola, {s.titular_nombre}.\n\nTu solicitud de habilitación comercial fue registrada.\n\n"
        f"Código de seguimiento: {codigo}\n\n"
        "Conservá este código para consultar el estado y adjuntar documentación"
    )
    if cfg.sitio_comercio_url:
        cuerpo += f":\n{cfg.sitio_comercio_url.rstrip('/')}/seguimiento?codigo={codigo}"
    cuerpo += "\n\nEste correo se envió automáticamente; no lo respondas."
    asunto = f"Código de seguimiento de tu habilitación: {codigo}"
    return s, codigo, Mensaje(s.email, asunto, cuerpo)


async def documento_por_nombre(session: AsyncSession, nombre: str) -> DocumentoRequeridoModel:
    """El sitio nombra el papel por su título, tal como se lo dio ``/solicitudes/documentos``."""
    buscado = nombre.strip().lower()
    for d in await servicio.documentos(session, solo_activos=True):
        if d.nombre.strip().lower() == buscado:
            return d
    raise DatoInvalido("tipo", "Uno de los papeles ya no se pide: recargá la página.")


async def adjuntar(
    session: AsyncSession, cfg: Settings, codigo: str, recibido: ArchivoRecibido
) -> str:
    """Un papel. Si faltaba documentación y con este se completa, vuelve a revisión."""
    s = await servicio.por_enlace(session, normalizar_codigo(codigo), para_modificar=True)
    nombre = await servicio.agregar_papel(session, cfg, s, recibido)
    _evento(session, s, "habilitaciones.solicitud_papel", {"documento": str(recibido.documento_id)})
    await session.commit()
    return nombre


def _evento(session: AsyncSession, s: SolicitudModel, accion: str, datos: dict[str, str]) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=servicio.ACTOR_PORTAL,
            accion=accion,
            entidad="solicitud",
            entidad_id=str(s.id),
            datos=datos,
        ),
    )


def _uuid(valor: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(valor) if valor else None
    except ValueError:
        return None
