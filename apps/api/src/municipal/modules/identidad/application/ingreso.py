"""Ingresar con DNI y contraseña de Riva+, renovar la sesión y administrar usuarios de 1908."""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.identidad.domain.actor import Actor, Rol, roles_conocidos
from municipal.modules.identidad.domain.ingreso import (
    IdentidadNoDisponible,
    IngresoInvalido,
    IngresoLimitado,
    PersonaVerificada,
    UsuarioInactivo,
    VerificadorCredenciales,
    enmascarar_dni,
    es_dni_prueba,
    normalizar_dni,
)
from municipal.modules.identidad.infrastructure.models import IntentoFallidoModel, UsuarioModel
from municipal.modules.identidad.infrastructure.verificador import (
    TokenInvalido,
    decodificar,
    emitir_acceso,
    emitir_renovacion,
)
from municipal.modules.identidad.infrastructure.verificadores import (
    VerificadorPrueba,
    VerificadorRivaplus,
)

ACTOR_SISTEMA = "ingreso"


@dataclass(frozen=True, slots=True)
class Tokens:
    acceso: str
    renovacion: str
    vence_en: int


def _ahora() -> datetime:
    return datetime.now(UTC)


def _hash_dni(dni: str) -> str:
    return hashlib.sha256(dni.encode()).hexdigest()


def verificador_para(
    settings: Settings, session: AsyncSession, dni: str
) -> VerificadorCredenciales:
    """Los DNI 99xxxxxx van a la tabla de prueba solo si está habilitada; el resto, a Riva+."""
    if settings.usuarios_prueba and es_dni_prueba(dni):
        return VerificadorPrueba(session)
    return VerificadorRivaplus(settings)


async def _controlar_intentos(settings: Settings, session: AsyncSession, dni_hash: str) -> None:
    desde = _ahora() - timedelta(minutes=settings.ingreso_ventana_minutos)
    fallidos = await session.scalar(
        select(func.count())
        .select_from(IntentoFallidoModel)
        .where(IntentoFallidoModel.dni_hash == dni_hash, IntentoFallidoModel.ocurrido_en >= desde)
    )
    if (fallidos or 0) >= settings.ingreso_intentos:
        raise IngresoLimitado(settings.ingreso_ventana_minutos * 60)


def _roles_efectivos(settings: Settings, fila: UsuarioModel) -> list[str]:
    roles = set(roles_conocidos(fila.roles))
    if fila.dni in settings.administradores_dni:
        roles.add(Rol.ADMINISTRADOR)
    return sorted(roles)


def _tokens(settings: Settings, fila: UsuarioModel, sesion_inicio: int) -> Tokens:
    acceso, vence = emitir_acceso(
        settings,
        usuario_id=str(fila.id),
        nombre=fila.nombre,
        email=fila.email,
        email_verificado=fila.email_verificado,
        roles=_roles_efectivos(settings, fila),
        sesion_inicio=sesion_inicio,
    )
    renovacion = emitir_renovacion(settings, usuario_id=str(fila.id), sesion_inicio=sesion_inicio)
    return Tokens(acceso=acceso, renovacion=renovacion, vence_en=vence)


async def _guardar_persona(
    session: AsyncSession, dni: str, persona: PersonaVerificada, ahora: datetime
) -> UsuarioModel:
    fila = await session.scalar(select(UsuarioModel).where(UsuarioModel.dni == dni))
    if fila is None:
        fila = UsuarioModel(
            id=uuid.uuid7(),
            dni=dni,
            roles=[],
            activo=True,
            creado_en=ahora,
            actualizado_por=ACTOR_SISTEMA,
        )
        session.add(fila)
    # Si Riva+ cambió de persona para ese DNI (no debería), el id nuevo reemplaza al anterior.
    fila.id_externo = persona.id_externo
    fila.nombre = (persona.nombre_completo or f"DNI {enmascarar_dni(dni)}")[:160]
    fila.email = persona.email[:254]
    fila.email_verificado = persona.email_verificado
    fila.actualizado_en = ahora
    fila.ultimo_ingreso = ahora
    return fila


async def ingresar(
    settings: Settings,
    session: AsyncSession,
    dni_texto: str,
    password: str,
    verificador: VerificadorCredenciales | None = None,
) -> Tokens:
    try:
        dni = normalizar_dni(dni_texto)
    except ValueError:
        raise IngresoInvalido from None
    dni_hash = _hash_dni(dni)
    await _controlar_intentos(settings, session, dni_hash)
    v = verificador or verificador_para(settings, session, dni)
    persona = await v.verificar(dni, password)  # IdentidadNoDisponible / IngresoLimitado suben
    ahora = _ahora()
    if persona is None:
        session.add(IntentoFallidoModel(id=uuid.uuid7(), dni_hash=dni_hash, ocurrido_en=ahora))
        registrar_evento(
            session,
            EventoAuditoria(
                ocurrido_en=ahora,
                actor_id=ACTOR_SISTEMA,
                accion="ingreso_rechazado",
                entidad="usuario",
                datos={"dni_hash": dni_hash},
            ),
        )
        await session.commit()
        raise IngresoInvalido
    fila = await _guardar_persona(session, dni, persona, ahora)
    if not fila.activo:
        await session.commit()
        raise UsuarioInactivo
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora,
            actor_id=str(fila.id),
            accion="ingreso",
            entidad="usuario",
            entidad_id=str(fila.id),
            datos={"origen": fila.id_externo.split(":")[0] if fila.id_externo else ""},
        ),
    )
    await session.commit()
    return _tokens(settings, fila, int(time.time()))


async def renovar(settings: Settings, session: AsyncSession, token: str) -> Tokens:
    datos = decodificar(settings, token, "renovacion")
    try:
        usuario_id = uuid.UUID(str(datos["sub"]))
    except ValueError:
        raise TokenInvalido from None
    fila = await session.get(UsuarioModel, usuario_id)
    if fila is None or not fila.activo:
        raise TokenInvalido
    return _tokens(settings, fila, int(datos["sesion_inicio"]))


# --------------------------------------------------------------------------- administración
class UsuarioNoEncontrado(LookupError):
    pass


class UsuarioInvalido(ValueError):
    pass


async def listar(session: AsyncSession) -> list[UsuarioModel]:
    return list((await session.scalars(select(UsuarioModel).order_by(UsuarioModel.nombre))).all())


def _nombre_actor(actor: Actor) -> str:
    return (actor.nombre or actor.id)[:120]


def _validar_roles(roles: list[str]) -> list[str]:
    validos = {r.value for r in Rol}
    desconocidos = [r for r in roles if r not in validos]
    if desconocidos:
        raise UsuarioInvalido("Hay roles que 1908 no conoce.")
    return sorted(set(roles))


async def agregar(
    session: AsyncSession, actor: Actor, dni_texto: str, nombre: str, roles: list[str]
) -> UsuarioModel:
    """Un administrador da de alta a alguien por DNI antes de su primer ingreso."""
    try:
        dni = normalizar_dni(dni_texto)
    except ValueError as exc:
        raise UsuarioInvalido(str(exc)) from None
    if await session.scalar(select(UsuarioModel.id).where(UsuarioModel.dni == dni)):
        raise UsuarioInvalido("Ese DNI ya está en la lista de usuarios.")
    nombre = nombre.strip()
    if not nombre:
        raise UsuarioInvalido("Escribí el nombre y apellido.")
    ahora = _ahora()
    fila = UsuarioModel(
        id=uuid.uuid7(),
        dni=dni,
        id_externo=None,
        nombre=nombre[:160],
        email="",
        email_verificado=False,
        roles=_validar_roles(roles),
        activo=True,
        creado_en=ahora,
        actualizado_en=ahora,
        actualizado_por=_nombre_actor(actor),
        ultimo_ingreso=None,
    )
    session.add(fila)
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora,
            actor_id=actor.id,
            accion="usuario_agregado",
            entidad="usuario",
            entidad_id=str(fila.id),
            datos={"roles": fila.roles},
        ),
    )
    await session.commit()
    return fila


async def modificar(
    settings: Settings,
    session: AsyncSession,
    actor: Actor,
    usuario_id: uuid.UUID,
    roles: list[str],
    activo: bool,
) -> UsuarioModel:
    fila = await session.get(UsuarioModel, usuario_id)
    if fila is None:
        raise UsuarioNoEncontrado("No encontramos ese usuario.")
    nuevos = _validar_roles(roles)
    se_quita_admin = not activo or Rol.ADMINISTRADOR not in nuevos
    if str(fila.id) == actor.id and se_quita_admin and not es_administrador_fijo(settings, fila):
        raise UsuarioInvalido(
            "No podés quitarte el rol de administrador ni desactivarte a vos mismo."
        )
    antes = {"roles": list(fila.roles), "activo": fila.activo}
    fila.roles = nuevos
    fila.activo = activo
    fila.actualizado_en = _ahora()
    fila.actualizado_por = _nombre_actor(actor)
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=fila.actualizado_en,
            actor_id=actor.id,
            accion="usuario_modificado",
            entidad="usuario",
            entidad_id=str(fila.id),
            datos={"antes": antes, "despues": {"roles": nuevos, "activo": activo}},
        ),
    )
    await session.commit()
    return fila


def es_administrador_fijo(settings: Settings, fila: UsuarioModel) -> bool:
    return fila.dni in settings.administradores_dni


__all__ = [
    "IdentidadNoDisponible",
    "IngresoInvalido",
    "IngresoLimitado",
    "Tokens",
    "UsuarioInactivo",
    "UsuarioInvalido",
    "UsuarioNoEncontrado",
    "agregar",
    "ingresar",
    "listar",
    "modificar",
    "renovar",
]
