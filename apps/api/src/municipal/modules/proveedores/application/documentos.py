"""Alta, modificación y consulta de la documentación exigida, con auditoría."""

from __future__ import annotations

import uuid
from dataclasses import asdict

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.identidad.domain.actor import Actor
from municipal.modules.proveedores.domain.documentos import DatosDocumento, DocumentoInvalido
from municipal.modules.proveedores.infrastructure.models import DocumentoRequeridoModel
from municipal.shared.domain.tiempo import ahora_utc

ENTIDAD = "documento_requerido"


class DocumentoInexistente(LookupError):
    pass


def _datos(fila: DocumentoRequeridoModel) -> dict[str, object]:
    return {
        "nombre": fila.nombre,
        "descripcion": fila.descripcion,
        "obligatorio": fila.obligatorio,
        "exige_vencimiento": fila.exige_vencimiento,
        "activo": fila.activo,
    }


async def _nombre_repetido(
    session: AsyncSession, nombre: str, excepto: uuid.UUID | None = None
) -> bool:
    consulta = select(DocumentoRequeridoModel.id).where(
        func.lower(DocumentoRequeridoModel.nombre) == nombre.lower()
    )
    if excepto is not None:
        consulta = consulta.where(DocumentoRequeridoModel.id != excepto)
    return (await session.execute(consulta)).first() is not None


async def listar(
    session: AsyncSession, solo_activos: bool = False
) -> list[DocumentoRequeridoModel]:
    consulta = select(DocumentoRequeridoModel).order_by(
        DocumentoRequeridoModel.activo.desc(), func.lower(DocumentoRequeridoModel.nombre)
    )
    if solo_activos:
        consulta = consulta.where(DocumentoRequeridoModel.activo.is_(True))
    return list((await session.execute(consulta)).scalars().all())


async def crear(
    session: AsyncSession, actor: Actor, datos: DatosDocumento
) -> DocumentoRequeridoModel:
    if await _nombre_repetido(session, datos.nombre):
        raise DocumentoInvalido("Ya existe un documento con ese nombre.")
    momento = ahora_utc()
    fila = DocumentoRequeridoModel(
        id=uuid.uuid7(),
        **asdict(datos),
        actualizado_en=momento,
        actualizado_por=actor.nombre or actor.id,
    )
    session.add(fila)
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=momento,
            actor_id=actor.id,
            accion="crear_documento_requerido",
            entidad=ENTIDAD,
            entidad_id=str(fila.id),
            datos={"nuevo": asdict(datos), "actor_nombre": actor.nombre},
        ),
    )
    await session.commit()
    return fila


async def modificar(
    session: AsyncSession, actor: Actor, id_documento: uuid.UUID, datos: DatosDocumento
) -> DocumentoRequeridoModel:
    fila = (
        await session.execute(
            select(DocumentoRequeridoModel)
            .where(DocumentoRequeridoModel.id == id_documento)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if fila is None:
        raise DocumentoInexistente(str(id_documento))
    if await _nombre_repetido(session, datos.nombre, excepto=id_documento):
        raise DocumentoInvalido("Ya existe un documento con ese nombre.")
    anterior = _datos(fila)
    nuevo = asdict(datos)
    if anterior != nuevo:
        momento = ahora_utc()
        for campo, valor in nuevo.items():
            setattr(fila, campo, valor)
        fila.actualizado_en = momento
        fila.actualizado_por = actor.nombre or actor.id
        registrar_evento(
            session,
            EventoAuditoria(
                ocurrido_en=momento,
                actor_id=actor.id,
                accion="modificar_documento_requerido",
                entidad=ENTIDAD,
                entidad_id=str(fila.id),
                datos={"anterior": anterior, "nuevo": nuevo, "actor_nombre": actor.nombre},
            ),
        )
    await session.commit()
    return fila
