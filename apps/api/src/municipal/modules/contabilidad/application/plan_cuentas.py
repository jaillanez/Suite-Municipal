"""Plan de cuentas: consulta, alta, modificación e importación desde CSV, con auditoría."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.contabilidad.domain.plan_cuentas import (
    CuentaInvalida,
    ResultadoImportacion,
    clave_orden,
    leer_csv,
    normalizar_codigo_cuenta,
    planificar_importacion,
    validar_nombre_cuenta,
)
from municipal.modules.contabilidad.infrastructure.models import CuentaModel
from municipal.modules.identidad.domain.actor import Actor
from municipal.shared.domain.tiempo import ahora_utc


class CuentaInexistente(LookupError):
    pass


class CuentaRepetida(CuentaInvalida):
    pass


def _firma(actor: Actor) -> str:
    return actor.nombre or actor.id


def _evento(actor: Actor, accion: str, clave: str, datos: dict[str, object]) -> EventoAuditoria:
    return EventoAuditoria(
        ocurrido_en=ahora_utc(),
        actor_id=actor.id,
        accion=accion,
        entidad="cuenta",
        entidad_id=clave,
        datos={**datos, "actor_nombre": actor.nombre},
    )


async def listar(session: AsyncSession) -> list[CuentaModel]:
    """Todas las cuentas, en orden natural de código (1.2 antes que 1.10)."""
    filas = list((await session.execute(select(CuentaModel))).scalars().all())
    return sorted(filas, key=lambda c: clave_orden(c.codigo))


async def crear(
    session: AsyncSession,
    actor: Actor,
    codigo: str,
    nombre: str,
    padre_id: uuid.UUID | None,
    imputable: bool,
) -> CuentaModel:
    cod = normalizar_codigo_cuenta(codigo)
    nom = validar_nombre_cuenta(nombre)
    repetida = await session.scalar(select(CuentaModel.id).where(CuentaModel.codigo == cod))
    if repetida is not None:
        raise CuentaRepetida(f"Ya existe la cuenta {cod}.")
    padre_codigo: str | None = None
    if padre_id is not None:
        padre = await session.get(CuentaModel, padre_id, with_for_update=True)
        if padre is None or not padre.activo:
            raise CuentaInvalida("La cuenta superior no existe o no está activa.")
        if padre.imputable:
            raise CuentaInvalida(
                f"La cuenta {padre.codigo} es imputable: no puede tener cuentas debajo."
            )
        padre_codigo = padre.codigo
    fila = CuentaModel(
        id=uuid.uuid7(),
        codigo=cod,
        nombre=nom,
        padre_id=padre_id,
        imputable=imputable,
        activo=True,
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(actor),
    )
    session.add(fila)
    registrar_evento(
        session,
        _evento(
            actor,
            "crear_cuenta",
            str(fila.id),
            {"codigo": cod, "nombre": nom, "padre": padre_codigo, "imputable": imputable},
        ),
    )
    await session.commit()
    return fila


async def _hijas_activas(session: AsyncSession, id_cuenta: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(CuentaModel)
            .where(CuentaModel.padre_id == id_cuenta, CuentaModel.activo.is_(True))
        )
        or 0
    )


async def modificar(
    session: AsyncSession,
    actor: Actor,
    id_cuenta: uuid.UUID,
    nombre: str,
    imputable: bool,
    activo: bool,
) -> CuentaModel:
    fila = await session.get(CuentaModel, id_cuenta, with_for_update=True)
    if fila is None:
        raise CuentaInexistente(str(id_cuenta))
    nom = validar_nombre_cuenta(nombre)
    if imputable and not fila.imputable:
        hijas = int(
            await session.scalar(
                select(func.count()).select_from(CuentaModel).where(CuentaModel.padre_id == fila.id)
            )
            or 0
        )
        if hijas:
            raise CuentaInvalida("La cuenta tiene cuentas debajo: no puede ser imputable.")
    if fila.activo and not activo and await _hijas_activas(session, fila.id):
        raise CuentaInvalida("La cuenta tiene cuentas activas debajo. Desactivalas antes.")
    if activo and not fila.activo and fila.padre_id is not None:
        padre = await session.get(CuentaModel, fila.padre_id)
        if padre is not None and not padre.activo:
            raise CuentaInvalida(f"Activá antes la cuenta superior {padre.codigo}.")
    anterior = {"nombre": fila.nombre, "imputable": fila.imputable, "activo": fila.activo}
    nuevo = {"nombre": nom, "imputable": imputable, "activo": activo}
    if anterior != nuevo:
        fila.nombre, fila.imputable, fila.activo = nom, imputable, activo
        fila.actualizado_en, fila.actualizado_por = ahora_utc(), _firma(actor)
        registrar_evento(
            session,
            _evento(
                actor,
                "modificar_cuenta",
                str(fila.id),
                {"codigo": fila.codigo, "anterior": anterior, "nuevo": nuevo},
            ),
        )
    await session.commit()
    return fila


async def importar(
    session: AsyncSession, actor: Actor, contenido: str, confirmar: bool
) -> ResultadoImportacion:
    """Valida la planilla completa. Con ``confirmar`` y sin errores, crea todas las cuentas
    en una sola transacción; si hay un error no se crea ninguna."""
    existentes_filas = (
        await session.execute(select(CuentaModel.codigo, CuentaModel.imputable, CuentaModel.id))
    ).all()
    existentes = {f.codigo: f.imputable for f in existentes_filas}
    ids = {f.codigo: f.id for f in existentes_filas}
    plan = planificar_importacion(leer_csv(contenido), existentes)
    if plan.errores or not confirmar:
        return plan
    ahora = ahora_utc()
    for f in plan.filas:
        nueva = CuentaModel(
            id=uuid.uuid7(),
            codigo=f.codigo,
            nombre=f.nombre,
            padre_id=ids[f.codigo_padre] if f.codigo_padre else None,
            imputable=f.imputable,
            activo=True,
            actualizado_en=ahora,
            actualizado_por=_firma(actor),
        )
        ids[f.codigo] = nueva.id
        session.add(nueva)
    # Con la FK al padre, los superiores tienen que insertarse antes: el plan ya viene ordenado.
    await session.flush()
    registrar_evento(
        session,
        _evento(
            actor,
            "importar_plan_cuentas",
            "importacion",
            {"cuentas_creadas": len(plan.filas), "codigos": [f.codigo for f in plan.filas][:50]},
        ),
    )
    await session.commit()
    return plan
