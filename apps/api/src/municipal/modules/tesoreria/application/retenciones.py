"""Retenciones que practica Tesorería y sus versiones por vigencia.

La legislación cambia seguido (Ingresos Brutos de la DGR de San Juan; Ganancias, IVA y otras de
ARCA): por eso la alícuota, el mínimo mensual y la base de cálculo no están en la retención sino
en sus **versiones**, cada una con su período de vigencia y la norma que la respalda.

- Agregar una versión desde una fecha cierra la última el día anterior (si seguía vigente).
- Una versión que ya se usó en algún pago no cambia alícuota, mínimo, base ni fecha de inicio:
  solo se le puede poner o mover la fecha de fin (sin dejar afuera sus pagos), la norma y las
  observaciones. Una versión sin uso se corrige o se borra.
- Dos versiones de la misma retención nunca valen el mismo día.

Quién: cargan y cambian Tesorería o un administrador; ven (sin cambiar) también Contaduría y
Auditoría. Todo queda en `auditoria.evento`, que es el historial de cambios.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.infrastructure.models import EventoModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.tesoreria.application.servicio import (
    NoExiste,
    Repetido,
    SinPermisoTesoreria,
    acceso,
)
from municipal.modules.tesoreria.domain.reglas import (
    Periodo,
    TesoreriaInvalida,
    cierre_de_la_anterior,
    exigir_cubre_pagos,
    exigir_sin_superposicion,
    leer_alicuota,
    leer_base,
    leer_monto,
    texto_periodo,
    validar_nombre_retencion,
    validar_norma,
    validar_observacion,
    validar_organismo,
    validar_vigencia,
)
from municipal.modules.tesoreria.infrastructure.models import (
    PagoModel,
    RetencionModel,
    TipoRetencionModel,
    VersionRetencionModel,
)
from municipal.shared.domain.tiempo import ahora_utc

ENTIDAD_TIPO = "tipo_retencion"
ENTIDAD_VERSION = "retencion_version"


async def _exigir_ve(session: AsyncSession, alcance: Alcance) -> None:
    a = await acceso(session, alcance)
    if not a.ve_retenciones:
        raise SinPermisoTesoreria(
            "Las retenciones las ven Tesorería, Contaduría, Auditoría y los administradores."
        )


async def _exigir_administra(session: AsyncSession, alcance: Alcance) -> None:
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoTesoreria("Las retenciones las carga Tesorería o un administrador.")


# --- Lectura -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Uso:
    """Retenciones practicadas con una versión (aunque el pago se haya anulado después)."""

    cantidad: int
    primer_pago: date | None
    ultimo_pago: date | None


@dataclass(frozen=True, slots=True)
class VersionConUso:
    version: VersionRetencionModel
    uso: Uso


@dataclass(frozen=True, slots=True)
class TipoConVersiones:
    tipo: TipoRetencionModel
    versiones: list[VersionConUso]  # de la más nueva a la más vieja

    def vigente(self, fecha: date) -> VersionRetencionModel | None:
        return next(
            (
                v.version
                for v in self.versiones
                if v.version.desde <= fecha
                and (v.version.hasta is None or fecha <= v.version.hasta)
            ),
            None,
        )


async def _usos(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Uso]:
    if not ids:
        return {}
    filas = (
        await session.execute(
            select(
                RetencionModel.version_id,
                func.count(RetencionModel.id),
                func.min(PagoModel.fecha),
                func.max(PagoModel.fecha),
            )
            .join(PagoModel, PagoModel.id == RetencionModel.pago_id)
            .where(RetencionModel.version_id.in_(ids))
            .group_by(RetencionModel.version_id)
        )
    ).all()
    return {v: Uso(int(n), d, h) for v, n, d, h in filas}


async def _versiones(
    session: AsyncSession, tipos: list[uuid.UUID]
) -> dict[uuid.UUID, list[VersionConUso]]:
    versiones = list(
        (
            await session.execute(
                select(VersionRetencionModel)
                .where(VersionRetencionModel.tipo_id.in_(tipos))
                .order_by(VersionRetencionModel.desde.desc())
            )
        ).scalars()
    )
    usos = await _usos(session, [v.id for v in versiones])
    salida: dict[uuid.UUID, list[VersionConUso]] = {t: [] for t in tipos}
    for v in versiones:
        salida[v.tipo_id].append(VersionConUso(v, usos.get(v.id, Uso(0, None, None))))
    return salida


async def listar(session: AsyncSession, alcance: Alcance) -> list[TipoConVersiones]:
    await _exigir_ve(session, alcance)
    tipos = list(
        (
            await session.execute(select(TipoRetencionModel).order_by(TipoRetencionModel.nombre))
        ).scalars()
    )
    versiones = await _versiones(session, [t.id for t in tipos])
    return [TipoConVersiones(t, versiones[t.id]) for t in tipos]


async def detalle(session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID) -> TipoConVersiones:
    await _exigir_ve(session, alcance)
    tipo = await session.get(TipoRetencionModel, id_tipo)
    if tipo is None:
        raise NoExiste("La retención no existe.")
    return TipoConVersiones(tipo, (await _versiones(session, [tipo.id]))[tipo.id])


@dataclass(frozen=True, slots=True)
class Cambio:
    ocurrido_en: datetime
    quien: str
    accion: str
    datos: dict[str, Any]


async def historial(session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID) -> list[Cambio]:
    """Los cambios de la retención y de sus versiones, del más nuevo al más viejo."""
    await _exigir_ve(session, alcance)
    if await session.get(TipoRetencionModel, id_tipo) is None:
        raise NoExiste("La retención no existe.")
    clave = str(id_tipo)
    eventos = (
        await session.execute(
            select(EventoModel)
            .where(
                or_(
                    (EventoModel.entidad == ENTIDAD_TIPO) & (EventoModel.entidad_id == clave),
                    (EventoModel.entidad == ENTIDAD_VERSION)
                    & (cast(EventoModel.datos["tipo_id"].astext, String) == clave),
                )
            )
            .order_by(EventoModel.ocurrido_en.desc())
            .limit(500)
        )
    ).scalars()
    return [
        Cambio(
            e.ocurrido_en,
            str(e.datos.get("actor_nombre") or e.actor_id),
            e.accion,
            {k: v for k, v in e.datos.items() if k != "actor_nombre"},
        )
        for e in eventos
    ]


# --- Retención ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosVersion:
    desde: date
    hasta: date | None
    alicuota: str
    minimo_mensual: str
    base: str
    norma: str
    observaciones: str


def _leer_version(d: DatosVersion) -> dict[str, Any]:
    validar_vigencia(d.desde, d.hasta)
    if not 2000 <= d.desde.year <= 2100 or (d.hasta is not None and d.hasta.year > 2100):
        raise TesoreriaInvalida("Fecha no válida.")
    return {
        "desde": d.desde,
        "hasta": d.hasta,
        "alicuota": leer_alicuota(d.alicuota),
        "minimo_mensual": leer_monto(d.minimo_mensual or "0", "el mínimo mensual"),
        "base": leer_base(d.base).value,
        "norma": validar_norma(d.norma),
        "observaciones": validar_observacion(d.observaciones),
    }


def _para_evento(datos: dict[str, Any]) -> dict[str, Any]:
    return {k: (None if v is None else str(v)) for k, v in datos.items()}


async def crear(
    session: AsyncSession,
    alcance: Alcance,
    *,
    nombre: str,
    organismo: str,
    version: DatosVersion,
) -> TipoRetencionModel:
    """Una retención nueva con su primera versión."""
    await _exigir_administra(session, alcance)
    datos_tipo = {
        "nombre": validar_nombre_retencion(nombre),
        "organismo": validar_organismo(organismo),
    }
    datos_version = _leer_version(version)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    tipo = TipoRetencionModel(
        id=uuid.uuid4(), **datos_tipo, activa=True, actualizado_en=ahora, actualizado_por=firma
    )
    session.add(tipo)
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.tipo",
        ENTIDAD_TIPO,
        str(tipo.id),
        {"anterior": {}, "nueva": {**datos_tipo, "activa": "True"}},
    )
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe una retención con ese nombre.") from exc
    _nueva_version(session, alcance, tipo, datos_version, firma, ahora)
    await session.commit()
    return tipo


async def modificar(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID,
    *,
    nombre: str,
    organismo: str,
    activa: bool,
) -> TipoRetencionModel:
    """Nombre, organismo y estado. Los valores se cambian con versiones."""
    await _exigir_administra(session, alcance)
    tipo = await session.get(TipoRetencionModel, id_tipo, with_for_update=True)
    if tipo is None:
        raise NoExiste("La retención no existe.")
    datos = {
        "nombre": validar_nombre_retencion(nombre),
        "organismo": validar_organismo(organismo),
        "activa": activa,
    }
    anterior = {k: str(getattr(tipo, k)) for k in datos}
    for k, v in datos.items():
        setattr(tipo, k, v)
    tipo.actualizado_en = ahora_utc()
    tipo.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.tipo",
        ENTIDAD_TIPO,
        str(tipo.id),
        {"anterior": anterior, "nueva": {k: str(v) for k, v in datos.items()}},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe una retención con ese nombre.") from exc
    return tipo


# --- Versiones ---------------------------------------------------------------------------------


def _nueva_version(
    session: AsyncSession,
    alcance: Alcance,
    tipo: TipoRetencionModel,
    datos: dict[str, Any],
    firma: str,
    ahora: datetime,
) -> VersionRetencionModel:
    v = VersionRetencionModel(
        id=uuid.uuid4(),
        tipo_id=tipo.id,
        **datos,
        creada_por=firma,
        creada_en=ahora,
        actualizada_por=firma,
        actualizada_en=ahora,
    )
    session.add(v)
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.version.agregar",
        ENTIDAD_VERSION,
        str(v.id),
        {"tipo_id": str(tipo.id), "anterior": {}, "nueva": _para_evento(datos)},
    )
    return v


async def _tomar_tipo(session: AsyncSession, id_tipo: uuid.UUID) -> TipoConVersiones:
    """Bloquea la retención: dos cambios de versiones a la vez no pueden superponerse."""
    tipo = await session.get(
        TipoRetencionModel, id_tipo, with_for_update=True, populate_existing=True
    )
    if tipo is None:
        raise NoExiste("La retención no existe.")
    return TipoConVersiones(tipo, (await _versiones(session, [tipo.id]))[tipo.id])


def _exigir_coherencia(versiones: list[VersionConUso]) -> None:
    exigir_sin_superposicion(
        [Periodo(str(v.version.id), v.version.desde, v.version.hasta) for v in versiones]
    )
    for v in versiones:
        periodo = Periodo(str(v.version.id), v.version.desde, v.version.hasta)
        exigir_cubre_pagos(periodo, v.uso.primer_pago, v.uso.ultimo_pago)


async def agregar_version(
    session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID, version: DatosVersion
) -> VersionRetencionModel:
    """Versión nueva desde una fecha: la última se cierra el día anterior si seguía vigente."""
    await _exigir_administra(session, alcance)
    datos = _leer_version(version)
    t = await _tomar_tipo(session, id_tipo)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    if t.versiones:
        ultima = t.versiones[0]
        u = ultima.version
        cierre = cierre_de_la_anterior(Periodo(str(u.id), u.desde, u.hasta), datos["desde"])
        if cierre is not None:
            exigir_cubre_pagos(
                Periodo(str(u.id), u.desde, cierre), ultima.uso.primer_pago, ultima.uso.ultimo_pago
            )
            anterior = u.hasta
            u.hasta = cierre
            u.actualizada_por = firma
            u.actualizada_en = ahora
            _evento(
                session,
                alcance.actor,
                "tesoreria.retencion.version.cerrar",
                ENTIDAD_VERSION,
                str(u.id),
                {
                    "tipo_id": str(t.tipo.id),
                    "anterior": {"hasta": None if anterior is None else str(anterior)},
                    "nueva": {"hasta": str(cierre)},
                    "motivo": f"Nueva versión {texto_periodo(datos['desde'], datos['hasta'])}",
                },
            )
    v = _nueva_version(session, alcance, t.tipo, datos, firma, ahora)
    await session.flush()
    _exigir_coherencia((await _versiones(session, [t.tipo.id]))[t.tipo.id])
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya hay una versión que empieza ese día.") from exc
    return v


async def _version(
    session: AsyncSession, id_tipo: uuid.UUID, id_version: uuid.UUID
) -> tuple[TipoConVersiones, VersionConUso]:
    t = await _tomar_tipo(session, id_tipo)
    v = next((x for x in t.versiones if x.version.id == id_version), None)
    if v is None:
        raise NoExiste("La versión no existe.")
    return t, v


FIJOS_SI_SE_USO = ("desde", "alicuota", "minimo_mensual", "base")


async def modificar_version(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID,
    id_version: uuid.UUID,
    version: DatosVersion,
) -> VersionRetencionModel:
    await _exigir_administra(session, alcance)
    datos = _leer_version(version)
    t, vu = await _version(session, id_tipo, id_version)
    v = vu.version
    anterior = {k: getattr(v, k) for k in datos}
    if vu.uso.cantidad:
        cambiados = [k for k in FIJOS_SI_SE_USO if datos[k] != anterior[k]]
        if cambiados:
            raise TesoreriaInvalida(
                f"Esta versión ya se usó en {vu.uso.cantidad} retención(es): no cambian la "
                "alícuota, el mínimo, la base ni la fecha de inicio. Si cambió la norma, agregá "
                "una versión nueva desde la fecha en que rige."
            )
    for k, valor in datos.items():
        setattr(v, k, valor)
    v.actualizada_por = _firma(alcance.actor)
    v.actualizada_en = ahora_utc()
    await session.flush()
    _exigir_coherencia((await _versiones(session, [t.tipo.id]))[t.tipo.id])
    cambios = {k: valor for k, valor in datos.items() if valor != anterior[k]}
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.version.modificar",
        ENTIDAD_VERSION,
        str(v.id),
        {
            "tipo_id": str(t.tipo.id),
            "anterior": _para_evento({k: anterior[k] for k in cambios}),
            "nueva": _para_evento(cambios),
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya hay una versión que empieza ese día.") from exc
    return v


async def borrar_version(
    session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID, id_version: uuid.UUID
) -> None:
    """Solo una versión sin uso (por ejemplo, cargada por error)."""
    await _exigir_administra(session, alcance)
    t, vu = await _version(session, id_tipo, id_version)
    if vu.uso.cantidad:
        raise TesoreriaInvalida(
            f"Esta versión ya se usó en {vu.uso.cantidad} retención(es): no se borra. Podés "
            "ponerle fecha de fin."
        )
    v = vu.version
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.version.borrar",
        ENTIDAD_VERSION,
        str(v.id),
        {
            "tipo_id": str(t.tipo.id),
            "anterior": _para_evento(
                {
                    k: getattr(v, k)
                    for k in (
                        "desde",
                        "hasta",
                        "alicuota",
                        "minimo_mensual",
                        "base",
                        "norma",
                        "observaciones",
                    )
                }
            ),
            "nueva": {},
        },
    )
    await session.delete(v)
    await session.commit()


__all__ = [
    "Cambio",
    "DatosVersion",
    "TipoConVersiones",
    "VersionConUso",
    "agregar_version",
    "borrar_version",
    "crear",
    "detalle",
    "historial",
    "listar",
    "modificar",
    "modificar_version",
]
