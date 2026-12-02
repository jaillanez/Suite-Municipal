"""Relevamiento de necesidades: el sector carga y envía; Hacienda aprueba o devuelve."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.presupuesto.application.comun import (
    Alcance,
    NoExiste,
    SinPermiso,
    ejercicio_abierto,
    evento,
    exigir_hacienda,
    exigir_sector,
    firma,
    obtener_ejercicio,
    partida_habilitada,
    sector_activo,
)
from municipal.modules.presupuesto.domain.reglas import (
    NECESIDAD_EDITABLE,
    Categoria,
    EstadoNecesidad,
    PresupuestoInvalido,
    Prioridad,
    calcular_costo,
    motivo_obligatorio,
    texto_corto,
    texto_largo,
)
from municipal.modules.presupuesto.infrastructure.models import CatalogoModel, NecesidadModel
from municipal.shared.domain.tiempo import ahora_utc


@dataclass(frozen=True, slots=True)
class DatosNecesidad:
    sector: str
    dependencia: str
    programa: str
    tipo: str
    rubro: str
    descripcion: str
    fundamentacion: str
    unidad: str
    cantidad: Decimal
    frecuencia: str
    prioridad: str
    costo_unitario: Decimal
    costo_total_manual: Decimal | None
    motivo_costo_manual: str
    fuente_costo: str
    ubicacion: str
    observaciones: str


async def _valor_activo(session: AsyncSession, categoria: Categoria, valor: str) -> CatalogoModel:
    fila = (
        await session.execute(
            select(CatalogoModel).where(
                CatalogoModel.categoria == categoria,
                CatalogoModel.valor == valor,
                CatalogoModel.activo.is_(True),
            )
        )
    ).scalar_one_or_none()
    if fila is None:
        nombres = {
            Categoria.TIPO: "el tipo de necesidad",
            Categoria.RUBRO: "el rubro",
            Categoria.UNIDAD: "la unidad de medida",
            Categoria.FRECUENCIA: "la frecuencia",
        }
        raise PresupuestoInvalido(f"Elegí {nombres[categoria]} de la lista.")
    return fila


async def _aplicar(session: AsyncSession, fila: NecesidadModel, d: DatosNecesidad) -> None:
    await sector_activo(session, d.sector)
    await _valor_activo(session, Categoria.TIPO, d.tipo)
    rubro = await _valor_activo(session, Categoria.RUBRO, d.rubro)
    if rubro.tipo_padre != d.tipo:
        raise PresupuestoInvalido("El rubro elegido no corresponde al tipo de necesidad.")
    await _valor_activo(session, Categoria.UNIDAD, d.unidad)
    frecuencia = await _valor_activo(session, Categoria.FRECUENCIA, d.frecuencia)
    try:
        prioridad = Prioridad(d.prioridad)
    except ValueError as exc:
        raise PresupuestoInvalido("Elegí la prioridad: alta, media o baja.") from exc
    descripcion = texto_largo(d.descripcion, "La descripción")
    if len(descripcion) < 3:
        raise PresupuestoInvalido("Describí qué se necesita.")
    costo = calcular_costo(
        d.cantidad,
        d.costo_unitario,
        frecuencia.multiplicador or Decimal(0),
        d.costo_total_manual,
        d.motivo_costo_manual,
    )
    fila.sector_codigo = d.sector
    fila.dependencia = texto_corto(d.dependencia, "La dependencia")
    fila.programa = texto_corto(d.programa, "El programa, actividad o proyecto")
    fila.tipo, fila.rubro, fila.unidad = d.tipo, d.rubro, d.unidad
    fila.descripcion = descripcion
    fila.fundamentacion = texto_largo(d.fundamentacion, "La fundamentación")
    fila.cantidad = d.cantidad.quantize(Decimal("0.01"))
    fila.frecuencia = d.frecuencia
    fila.multiplicador = frecuencia.multiplicador or Decimal(0)
    fila.cantidad_anual = costo.cantidad_anual
    fila.prioridad = prioridad
    fila.costo_unitario = d.costo_unitario.quantize(Decimal("0.01"))
    fila.costo_total = costo.total
    fila.costo_total_manual = d.costo_total_manual is not None
    fila.motivo_costo_manual = (
        texto_largo(d.motivo_costo_manual, "El motivo") if d.costo_total_manual is not None else ""
    )
    fila.fuente_costo = texto_corto(d.fuente_costo, "La fuente del precio")
    fila.ubicacion = texto_corto(d.ubicacion, "El lugar de entrega o ejecución")
    fila.observaciones = texto_largo(d.observaciones, "Las observaciones")


def _datos_auditoria(fila: NecesidadModel) -> dict[str, str]:
    return {
        "anio": str(fila.anio),
        "sector": fila.sector_codigo,
        "estado": fila.estado,
        "costo_total": str(fila.costo_total),
    }


async def listar(
    session: AsyncSession,
    alcance: Alcance,
    anio: int,
    sector: str | None,
    estado: str | None,
) -> list[NecesidadModel]:
    await obtener_ejercicio(session, anio)
    consulta = select(NecesidadModel).where(NecesidadModel.anio == anio)
    if sector:
        exigir_sector(alcance, sector)
        consulta = consulta.where(NecesidadModel.sector_codigo == sector)
    elif not alcance.hacienda:
        consulta = consulta.where(NecesidadModel.sector_codigo.in_(alcance.sectores))
    if estado:
        consulta = consulta.where(NecesidadModel.estado == estado)
    else:
        consulta = consulta.where(NecesidadModel.estado != EstadoNecesidad.ANULADA)
    orden_prioridad = case(
        (NecesidadModel.prioridad == Prioridad.ALTA, 1),
        (NecesidadModel.prioridad == Prioridad.MEDIA, 2),
        else_=3,
    )
    consulta = consulta.order_by(
        NecesidadModel.sector_codigo, orden_prioridad, NecesidadModel.creado_en
    )
    return list((await session.execute(consulta)).scalars().all())


async def obtener(
    session: AsyncSession, alcance: Alcance, id_necesidad: uuid.UUID, para_actualizar: bool = False
) -> NecesidadModel:
    fila = await session.get(NecesidadModel, id_necesidad, with_for_update=para_actualizar)
    if fila is None or not alcance.ve_sector(fila.sector_codigo):
        raise NoExiste("La necesidad no existe o no es de tu sector.")
    return fila


async def crear(
    session: AsyncSession, alcance: Alcance, anio: int, datos: DatosNecesidad
) -> NecesidadModel:
    await ejercicio_abierto(session, anio)
    exigir_sector(alcance, datos.sector)
    ahora = ahora_utc()
    fila = NecesidadModel(
        id=uuid.uuid7(),
        anio=anio,
        estado=EstadoNecesidad.BORRADOR,
        partida_codigo=None,
        observacion_hacienda="",
        creado_en=ahora,
        creado_por=firma(alcance.actor),
        actualizado_en=ahora,
        actualizado_por=firma(alcance.actor),
    )
    await _aplicar(session, fila, datos)
    session.add(fila)
    evento(
        session, alcance.actor, "crear_necesidad", "necesidad", str(fila.id), _datos_auditoria(fila)
    )
    await session.commit()
    return fila


async def modificar(
    session: AsyncSession, alcance: Alcance, id_necesidad: uuid.UUID, datos: DatosNecesidad
) -> NecesidadModel:
    fila = await obtener(session, alcance, id_necesidad, para_actualizar=True)
    await ejercicio_abierto(session, fila.anio)
    if fila.estado not in NECESIDAD_EDITABLE:
        raise PresupuestoInvalido(
            "Solo se modifica una necesidad en borrador o devuelta para corregir."
        )
    exigir_sector(alcance, datos.sector)
    anterior = _datos_auditoria(fila)
    await _aplicar(session, fila, datos)
    fila.actualizado_en, fila.actualizado_por = ahora_utc(), firma(alcance.actor)
    evento(
        session,
        alcance.actor,
        "modificar_necesidad",
        "necesidad",
        str(fila.id),
        {"anterior": anterior, "nuevo": _datos_auditoria(fila)},
    )
    await session.commit()
    return fila


async def _cambiar_estado(
    session: AsyncSession,
    alcance: Alcance,
    fila: NecesidadModel,
    destino: EstadoNecesidad,
    accion: str,
    extra: dict[str, str] | None = None,
) -> NecesidadModel:
    origen = fila.estado
    fila.estado = destino
    fila.actualizado_en, fila.actualizado_por = ahora_utc(), firma(alcance.actor)
    evento(
        session,
        alcance.actor,
        accion,
        "necesidad",
        str(fila.id),
        {**_datos_auditoria(fila), "origen": origen, **(extra or {})},
    )
    await session.commit()
    return fila


async def enviar(
    session: AsyncSession, alcance: Alcance, id_necesidad: uuid.UUID
) -> NecesidadModel:
    fila = await obtener(session, alcance, id_necesidad, para_actualizar=True)
    await ejercicio_abierto(session, fila.anio)
    if fila.estado not in NECESIDAD_EDITABLE:
        raise PresupuestoInvalido("Esta necesidad ya fue enviada.")
    if len(fila.fundamentacion.strip()) < 3:
        raise PresupuestoInvalido("Completá la fundamentación antes de enviar la necesidad.")
    return await _cambiar_estado(
        session, alcance, fila, EstadoNecesidad.ENVIADA, "enviar_necesidad"
    )


async def anular(
    session: AsyncSession, alcance: Alcance, id_necesidad: uuid.UUID
) -> NecesidadModel:
    """Baja controlada: la necesidad no se borra, queda anulada y registrada."""
    fila = await obtener(session, alcance, id_necesidad, para_actualizar=True)
    await ejercicio_abierto(session, fila.anio)
    if fila.estado not in NECESIDAD_EDITABLE:
        raise PresupuestoInvalido(
            "Solo se anula una necesidad en borrador o devuelta. Si ya fue enviada, pedile a "
            "Hacienda que la devuelva."
        )
    return await _cambiar_estado(
        session, alcance, fila, EstadoNecesidad.ANULADA, "anular_necesidad"
    )


async def aprobar(
    session: AsyncSession,
    alcance: Alcance,
    id_necesidad: uuid.UUID,
    partida_codigo: str,
    observacion: str,
) -> NecesidadModel:
    exigir_hacienda(alcance)
    fila = await obtener(session, alcance, id_necesidad, para_actualizar=True)
    await ejercicio_abierto(session, fila.anio)
    if fila.estado != EstadoNecesidad.ENVIADA:
        raise PresupuestoInvalido("La necesidad no está esperando revisión.")
    codigo = "".join(ch for ch in partida_codigo if ch.isdigit())
    if not codigo:
        raise PresupuestoInvalido("Elegí la partida a la que se imputa la necesidad.")
    if not await partida_habilitada(session, codigo, fila.sector_codigo):
        raise PresupuestoInvalido("Esa partida no está habilitada para el sector de la necesidad.")
    fila.partida_codigo = codigo
    fila.observacion_hacienda = texto_largo(observacion, "La observación", 1000)
    return await _cambiar_estado(
        session, alcance, fila, EstadoNecesidad.APROBADA, "aprobar_necesidad", {"partida": codigo}
    )


async def devolver(
    session: AsyncSession, alcance: Alcance, id_necesidad: uuid.UUID, observacion: str
) -> NecesidadModel:
    """Hacienda devuelve una necesidad enviada o aprobada, explicando qué corregir."""
    exigir_hacienda(alcance)
    fila = await obtener(session, alcance, id_necesidad, para_actualizar=True)
    await ejercicio_abierto(session, fila.anio)
    if fila.estado not in {EstadoNecesidad.ENVIADA, EstadoNecesidad.APROBADA}:
        raise PresupuestoInvalido("Solo se devuelve una necesidad enviada o aprobada.")
    fila.observacion_hacienda = motivo_obligatorio(observacion, "qué tiene que corregir el sector")
    fila.partida_codigo = None
    return await _cambiar_estado(
        session,
        alcance,
        fila,
        EstadoNecesidad.DEVUELTA,
        "devolver_necesidad",
        {"motivo": fila.observacion_hacienda},
    )


def puede_editar(alcance: Alcance, fila: NecesidadModel) -> bool:
    return alcance.ve_sector(fila.sector_codigo) and fila.estado in NECESIDAD_EDITABLE


__all__ = [
    "DatosNecesidad",
    "SinPermiso",
    "anular",
    "aprobar",
    "crear",
    "devolver",
    "enviar",
    "listar",
    "modificar",
    "obtener",
    "puede_editar",
]
