"""Casos de uso de la inscripción de proveedores: presentación pública, seguimiento con enlace,
corrección, revisión interna y consulta de habilitación para vender.

Los correos se arman acá y se mandan DESPUÉS del commit (quien llama recibe los mensajes): si el
correo falla, la inscripción igual queda registrada y el error va al log.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import ColumnElement, Select, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import Settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.identidad.domain.actor import Actor
from municipal.modules.proveedores.domain.cuit import formatear_cuit
from municipal.modules.proveedores.domain.inscripcion import (
    ADMITE_NUEVA_PRESENTACION,
    EDITABLE_POR_PROVEEDOR,
    ETIQUETAS_ESTADO,
    Adjunto,
    DatosInvalidos,
    DatosProveedor,
    EstadoInscripcion,
    validar_adjunto,
    validar_paso,
)
from municipal.modules.proveedores.infrastructure.models import (
    ArchivoProveedorModel,
    DocumentoRequeridoModel,
    ProveedorModel,
    ProveedorRubroModel,
    RubroModel,
)
from municipal.shared.domain.tiempo import ahora_utc, hoy_local
from municipal.shared.infrastructure.correo import Mensaje

ACTOR_PORTAL = "portal-proveedores"


class EnlaceInvalido(LookupError):
    """El enlace de seguimiento no existe o venció."""


class ProveedorInexistente(LookupError):
    pass


class NoEditable(ValueError):
    """La inscripción no está en un estado que el proveedor pueda corregir."""


@dataclass(frozen=True, slots=True)
class AdjuntoRecibido:
    """Un papel tal como llega del formulario, antes de validarlo."""

    documento_id: uuid.UUID
    nombre_archivo: str
    contenido: bytes
    vencimiento: date | None


@dataclass(frozen=True, slots=True)
class Resultado:
    proveedor: ProveedorModel | None
    mensajes: list[Mensaje]


# --- Enlace de seguimiento -------------------------------------------------------------------


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _nuevo_enlace(fila: ProveedorModel, cfg: Settings, momento: datetime) -> str:
    """Genera un token nuevo (el anterior deja de servir) y devuelve la URL completa."""
    token = secrets.token_urlsafe(32)
    fila.enlace_hash = _hash(token)
    fila.enlace_vence_en = momento + timedelta(days=cfg.proveedores_enlace_dias)
    return f"{cfg.web_url}/proveedores/seguimiento/{token}"


def _pie(cfg: Settings) -> str:
    return (
        f"\n\nEl enlace es personal y vence a los {cfg.proveedores_enlace_dias} días. "
        "No lo compartas.\n\nEste correo se envió automáticamente; no lo respondas."
    )


def _mensaje_estado(fila: ProveedorModel, enlace: str, cfg: Settings) -> Mensaje:
    estado = EstadoInscripcion(fila.estado)
    textos = {
        EstadoInscripcion.PRESENTADA: (
            "Recibimos tu solicitud de inscripción en el registro de proveedores. "
            "La vamos a revisar y te avisamos por este medio."
        ),
        EstadoInscripcion.OBSERVADA: (
            "Revisamos tu solicitud y necesitamos que corrijas lo siguiente:\n\n"
            f"{fila.motivo_estado}\n\nEntrá al enlace, corregí y volvé a presentarla."
        ),
        EstadoInscripcion.INSCRIPTO: (
            "Tu inscripción en el registro de proveedores fue aprobada. "
            "Ya podés venderle al municipio y ser invitado a cotizar."
        ),
        EstadoInscripcion.RECHAZADA: (
            f"Tu solicitud de inscripción fue rechazada. Motivo:\n\n{fila.motivo_estado}\n\n"
            "Podés presentar una solicitud nueva desde el formulario público."
        ),
        EstadoInscripcion.SUSPENDIDO: (
            f"Tu inscripción en el registro de proveedores fue suspendida. Motivo:\n\n"
            f"{fila.motivo_estado}"
        ),
    }
    texto = (
        f"Hola, {fila.razon_social} (CUIT {formatear_cuit(fila.cuit)}).\n\n"
        f"{textos[estado]}\n\nPodés ver el estado del trámite en este enlace:\n{enlace}"
        f"{_pie(cfg)}"
    )
    return Mensaje(
        fila.email, f"Registro de proveedores: {ETIQUETAS_ESTADO[estado].lower()}", texto
    )


# --- Validaciones contra la configuración ----------------------------------------------------


async def requisitos(
    session: AsyncSession,
) -> tuple[list[DocumentoRequeridoModel], list[RubroModel]]:
    docs = (
        (
            await session.execute(
                select(DocumentoRequeridoModel)
                .where(DocumentoRequeridoModel.activo.is_(True))
                .order_by(
                    DocumentoRequeridoModel.obligatorio.desc(),
                    func.lower(DocumentoRequeridoModel.nombre),
                )
            )
        )
        .scalars()
        .all()
    )
    rubros = (
        (
            await session.execute(
                select(RubroModel)
                .where(RubroModel.activo.is_(True))
                .order_by(func.lower(RubroModel.nombre))
            )
        )
        .scalars()
        .all()
    )
    return list(docs), list(rubros)


async def _validar_rubros(session: AsyncSession, ids: Sequence[uuid.UUID]) -> list[uuid.UUID]:
    unicos = list(dict.fromkeys(ids))
    if not unicos:
        raise DatosInvalidos("rubros", "Elegí al menos un rubro.")
    activos = set(
        (
            await session.execute(
                select(RubroModel.id).where(RubroModel.id.in_(unicos), RubroModel.activo.is_(True))
            )
        ).scalars()
    )
    if len(activos) != len(unicos):
        raise DatosInvalidos("rubros", "Uno de los rubros elegidos ya no está disponible.")
    return unicos


async def _validar_adjuntos(
    session: AsyncSession,
    cfg: Settings,
    recibidos: Sequence[AdjuntoRecibido],
    ya_presentados: set[uuid.UUID],
) -> list[Adjunto]:
    """Valida los archivos y que estén todos los obligatorios (nuevos o ya presentados)."""
    docs, _ = await requisitos(session)
    por_id = {d.id: d for d in docs}
    hoy = hoy_local(cfg.municipio_timezone)
    adjuntos: list[Adjunto] = []
    vistos: set[uuid.UUID] = set()
    for r in recibidos:
        doc = por_id.get(r.documento_id)
        if doc is None:
            raise DatosInvalidos(
                f"documento:{r.documento_id}",
                "Uno de los papeles ya no se pide: recargá la página.",
            )
        if r.documento_id in vistos:
            raise DatosInvalidos(f"documento:{doc.id}", f"{doc.nombre}: adjuntá un solo archivo.")
        vistos.add(r.documento_id)
        adjuntos.append(
            validar_adjunto(
                documento_id=str(doc.id),
                nombre_documento=doc.nombre,
                exige_vencimiento=doc.exige_vencimiento,
                nombre_archivo=r.nombre_archivo,
                contenido=r.contenido,
                vencimiento=r.vencimiento,
                hoy=hoy,
                tamano_maximo=cfg.proveedores_archivo_max_mb * 1024 * 1024,
            )
        )
    for doc in docs:
        if doc.obligatorio and doc.id not in vistos and doc.id not in ya_presentados:
            raise DatosInvalidos(f"documento:{doc.id}", f"{doc.nombre}: adjuntá este papel.")
    return adjuntos


def _guardar_adjuntos(
    session: AsyncSession, proveedor_id: uuid.UUID, adjuntos: Sequence[Adjunto], momento: datetime
) -> None:
    for a in adjuntos:
        session.add(
            ArchivoProveedorModel(
                id=uuid.uuid7(),
                proveedor_id=proveedor_id,
                documento_id=uuid.UUID(a.documento_id),
                nombre_archivo=a.nombre_archivo,
                tipo=a.tipo,
                tamano=len(a.contenido),
                contenido=a.contenido,
                vencimiento=a.vencimiento,
                vigente=True,
                subido_en=momento,
            )
        )


async def _reemplazar_vigentes(
    session: AsyncSession, proveedor_id: uuid.UUID, documentos: Sequence[str]
) -> None:
    """El archivo anterior de cada papel reemplazado queda como historial (no vigente)."""
    if documentos:
        await session.execute(
            update(ArchivoProveedorModel)
            .where(
                ArchivoProveedorModel.proveedor_id == proveedor_id,
                ArchivoProveedorModel.documento_id.in_([uuid.UUID(d) for d in documentos]),
                ArchivoProveedorModel.vigente.is_(True),
            )
            .values(vigente=False)
        )


async def _reemplazar_rubros(
    session: AsyncSession, proveedor_id: uuid.UUID, rubros: Sequence[uuid.UUID]
) -> None:
    await session.execute(
        delete(ProveedorRubroModel).where(ProveedorRubroModel.proveedor_id == proveedor_id)
    )
    for r in rubros:
        session.add(ProveedorRubroModel(proveedor_id=proveedor_id, rubro_id=r))


def _datos_auditables(datos: DatosProveedor) -> dict[str, object]:
    # El CUIT y los datos de contacto no van a la auditoría: ya están en la fila del proveedor.
    d = asdict(datos)
    return {k: str(v) for k, v in d.items() if k not in {"cuit", "email", "telefono"}}


def _asignar(fila: ProveedorModel, datos: DatosProveedor) -> None:
    for campo, valor in asdict(datos).items():
        setattr(fila, campo, str(valor))


# --- Portal público --------------------------------------------------------------------------


async def presentar(
    session: AsyncSession,
    cfg: Settings,
    datos: DatosProveedor,
    rubros: Sequence[uuid.UUID],
    recibidos: Sequence[AdjuntoRecibido],
) -> Resultado:
    """Presenta una inscripción desde el formulario público.

    Si el CUIT ya tiene una inscripción en curso o vigente, no se modifica nada: se manda un enlace
    nuevo al correo YA registrado (no al que se escribió ahora). La respuesta al formulario es la
    misma en los dos casos, para no revelar qué CUIT están inscriptos.
    """
    # Se valida todo antes de mirar si el CUIT existe: la respuesta no tiene que cambiar.
    rubros_ok = await _validar_rubros(session, rubros)
    adjuntos = await _validar_adjuntos(session, cfg, recibidos, ya_presentados=set())
    momento = ahora_utc()
    existente = (
        await session.execute(
            select(ProveedorModel).where(ProveedorModel.cuit == datos.cuit).with_for_update()
        )
    ).scalar_one_or_none()

    if existente is not None and existente.estado not in ADMITE_NUEVA_PRESENTACION:
        enlace = _nuevo_enlace(existente, cfg, momento)
        registrar_evento(
            session,
            EventoAuditoria(
                ocurrido_en=momento,
                actor_id=ACTOR_PORTAL,
                accion="reenviar_enlace_proveedor",
                entidad="proveedor",
                entidad_id=str(existente.id),
                datos={"motivo": "presentación repetida del mismo CUIT"},
            ),
        )
        await session.commit()
        texto = (
            f"Hola, {existente.razon_social}.\n\nAlguien intentó presentar una solicitud nueva "
            f"de inscripción con el CUIT {formatear_cuit(existente.cuit)}, que ya tiene un "
            f"trámite en el registro de proveedores (estado: "
            f"{ETIQUETAS_ESTADO[EstadoInscripcion(existente.estado)].lower()}). No se cambió nada."
            f"\n\nPodés ver y seguir tu trámite en este enlace:\n{enlace}{_pie(cfg)}"
        )
        return Resultado(
            None, [Mensaje(existente.email, "Registro de proveedores: tu trámite", texto)]
        )

    if existente is None:
        fila = ProveedorModel(
            id=uuid.uuid7(),
            estado=EstadoInscripcion.PRESENTADA.value,
            motivo_estado="",
            presentada_en=momento,
            actualizado_en=momento,
        )
        _asignar(fila, datos)
        enlace = _nuevo_enlace(fila, cfg, momento)
        session.add(fila)
        await session.flush()
        accion = "presentar_inscripcion_proveedor"
    else:
        # Una inscripción rechazada se vuelve a presentar sobre el mismo registro (un CUIT, una
        # fila); los papeles anteriores quedan como historial.
        fila = existente
        _asignar(fila, datos)
        fila.estado = EstadoInscripcion.PRESENTADA.value
        fila.motivo_estado = ""
        fila.presentada_en = momento
        fila.actualizado_en = momento
        enlace = _nuevo_enlace(fila, cfg, momento)
        await session.execute(
            update(ArchivoProveedorModel)
            .where(ArchivoProveedorModel.proveedor_id == fila.id)
            .values(vigente=False)
        )
        accion = "representar_inscripcion_proveedor"

    await _reemplazar_rubros(session, fila.id, rubros_ok)
    _guardar_adjuntos(session, fila.id, adjuntos, momento)
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=momento,
            actor_id=ACTOR_PORTAL,
            accion=accion,
            entidad="proveedor",
            entidad_id=str(fila.id),
            datos={
                **_datos_auditables(datos),
                "rubros": [str(r) for r in rubros_ok],
                "papeles": [a.documento_id for a in adjuntos],
            },
        ),
    )
    await session.commit()
    return Resultado(fila, [_mensaje_estado(fila, enlace, cfg)])


async def por_enlace(
    session: AsyncSession, token: str, para_modificar: bool = False
) -> ProveedorModel:
    consulta = select(ProveedorModel).where(ProveedorModel.enlace_hash == _hash(token))
    if para_modificar:
        consulta = consulta.with_for_update()
    fila = (await session.execute(consulta)).scalar_one_or_none()
    if fila is None or fila.enlace_vence_en <= ahora_utc():
        raise EnlaceInvalido()
    return fila


async def corregir(
    session: AsyncSession,
    cfg: Settings,
    token: str,
    datos: DatosProveedor,
    rubros: Sequence[uuid.UUID],
    recibidos: Sequence[AdjuntoRecibido],
) -> Resultado:
    """El proveedor corrige una inscripción observada y la vuelve a presentar."""
    fila = await por_enlace(session, token, para_modificar=True)
    if EstadoInscripcion(fila.estado) not in EDITABLE_POR_PROVEEDOR:
        raise NoEditable("Tu inscripción no tiene observaciones para corregir.")
    if datos.cuit != fila.cuit:
        raise DatosInvalidos("cuit", "El CUIT no se puede cambiar.")
    rubros_ok = await _validar_rubros(session, rubros)
    vigentes = await archivos_vigentes(session, fila.id)
    adjuntos = await _validar_adjuntos(
        session, cfg, recibidos, ya_presentados={a.documento_id for a in vigentes}
    )
    momento = ahora_utc()
    _asignar(fila, datos)
    fila.estado = EstadoInscripcion.PRESENTADA.value
    fila.motivo_estado = ""
    fila.actualizado_en = momento
    await _reemplazar_vigentes(session, fila.id, [a.documento_id for a in adjuntos])
    await _reemplazar_rubros(session, fila.id, rubros_ok)
    _guardar_adjuntos(session, fila.id, adjuntos, momento)
    enlace = _nuevo_enlace(fila, cfg, momento)
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=momento,
            actor_id=ACTOR_PORTAL,
            accion="corregir_inscripcion_proveedor",
            entidad="proveedor",
            entidad_id=str(fila.id),
            datos={
                **_datos_auditables(datos),
                "rubros": [str(r) for r in rubros_ok],
                "papeles_reemplazados": [a.documento_id for a in adjuntos],
            },
        ),
    )
    await session.commit()
    return Resultado(fila, [_mensaje_estado(fila, enlace, cfg)])


# --- Consultas ------------------------------------------------------------------------------


async def rubros_de(session: AsyncSession, proveedor_id: uuid.UUID) -> list[RubroModel]:
    return list(
        (
            await session.execute(
                select(RubroModel)
                .join(ProveedorRubroModel, ProveedorRubroModel.rubro_id == RubroModel.id)
                .where(ProveedorRubroModel.proveedor_id == proveedor_id)
                .order_by(func.lower(RubroModel.nombre))
            )
        )
        .scalars()
        .all()
    )


async def archivos_vigentes(
    session: AsyncSession, proveedor_id: uuid.UUID
) -> list[ArchivoProveedorModel]:
    return list(
        (
            await session.execute(
                select(ArchivoProveedorModel)
                .where(
                    ArchivoProveedorModel.proveedor_id == proveedor_id,
                    ArchivoProveedorModel.vigente.is_(True),
                )
                .order_by(ArchivoProveedorModel.subido_en)
            )
        )
        .scalars()
        .all()
    )


async def nombres_documentos(session: AsyncSession) -> dict[uuid.UUID, str]:
    filas = (
        await session.execute(select(DocumentoRequeridoModel.id, DocumentoRequeridoModel.nombre))
    ).all()
    return {f[0]: f[1] for f in filas}


async def listar(
    session: AsyncSession, estado: EstadoInscripcion | None, texto: str
) -> list[ProveedorModel]:
    consulta: Select[tuple[ProveedorModel]] = select(ProveedorModel)
    if estado is not None:
        consulta = consulta.where(ProveedorModel.estado == estado.value)
    buscado = texto.strip()
    if buscado:
        digitos = "".join(c for c in buscado if c.isdigit())
        condiciones: list[ColumnElement[bool]] = [
            ProveedorModel.razon_social.ilike(f"%{buscado}%"),
            ProveedorModel.nombre_fantasia.ilike(f"%{buscado}%"),
        ]
        if len(digitos) >= 3:
            condiciones.append(ProveedorModel.cuit.contains(digitos))
        consulta = consulta.where(or_(*condiciones))
    consulta = consulta.order_by(ProveedorModel.actualizado_en.desc()).limit(200)
    return list((await session.execute(consulta)).scalars().all())


async def contar_por_estado(session: AsyncSession) -> dict[str, int]:
    filas = (
        await session.execute(
            select(ProveedorModel.estado, func.count()).group_by(ProveedorModel.estado)
        )
    ).all()
    return {e.value: 0 for e in EstadoInscripcion} | {f[0]: int(f[1]) for f in filas}


async def obtener(session: AsyncSession, proveedor_id: uuid.UUID) -> ProveedorModel:
    fila = await session.get(ProveedorModel, proveedor_id)
    if fila is None:
        raise ProveedorInexistente(str(proveedor_id))
    return fila


async def archivo(
    session: AsyncSession, proveedor_id: uuid.UUID, archivo_id: uuid.UUID
) -> ArchivoProveedorModel:
    fila = (
        await session.execute(
            select(ArchivoProveedorModel)
            .where(
                ArchivoProveedorModel.id == archivo_id,
                ArchivoProveedorModel.proveedor_id == proveedor_id,
            )
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if fila is None:
        raise ProveedorInexistente(str(archivo_id))
    await session.refresh(fila, ["contenido"])
    return fila


async def esta_habilitado(session: AsyncSession, cuit: str) -> bool:
    """Regla del registro: solo un proveedor INSCRIPTO puede venderle al municipio o ser invitado.

    La usan compras y tesorería antes de invitar, adjudicar o pagar.
    """
    estado = (
        await session.execute(select(ProveedorModel.estado).where(ProveedorModel.cuit == cuit))
    ).scalar_one_or_none()
    return estado == EstadoInscripcion.INSCRIPTO.value


# --- Revisión interna -----------------------------------------------------------------------


async def cambiar_estado(
    session: AsyncSession,
    cfg: Settings,
    actor: Actor,
    proveedor_id: uuid.UUID,
    hacia: EstadoInscripcion,
    motivo: str,
) -> Resultado:
    fila = (
        await session.execute(
            select(ProveedorModel).where(ProveedorModel.id == proveedor_id).with_for_update()
        )
    ).scalar_one_or_none()
    if fila is None:
        raise ProveedorInexistente(str(proveedor_id))
    desde = EstadoInscripcion(fila.estado)
    motivo_ok = validar_paso(desde, hacia, motivo)
    momento = ahora_utc()
    fila.estado = hacia.value
    fila.motivo_estado = motivo_ok
    fila.actualizado_en = momento
    enlace = _nuevo_enlace(fila, cfg, momento)
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=momento,
            actor_id=actor.id,
            accion="cambiar_estado_proveedor",
            entidad="proveedor",
            entidad_id=str(fila.id),
            datos={
                "anterior": desde.value,
                "nuevo": hacia.value,
                "motivo": motivo_ok,
                "actor_nombre": actor.nombre,
            },
        ),
    )
    await session.commit()
    return Resultado(fila, [_mensaje_estado(fila, enlace, cfg)])
