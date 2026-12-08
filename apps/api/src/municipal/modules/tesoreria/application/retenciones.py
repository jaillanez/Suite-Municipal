"""Retenciones que practica Tesorería: versiones por vigencia, conceptos, condiciones y reglas.

La legislación cambia seguido (Ingresos Brutos de la DGR de San Juan; Ganancias, IVA y otras de
ARCA) y no se calcula igual para todos: depende del **concepto** del pago (en Ganancias, el
código de régimen de la RG 830) y de la **condición del proveedor** (inscripto, no inscripto,
Convenio Multilateral, exento…). Por eso cada retención tiene:

- sus conceptos y sus condiciones (se desactivan, no se borran, porque quedan en los pagos);
- **versiones** con período de vigencia y la norma que las respalda;
- en cada versión, una **regla** por concepto y condición: alícuota o escala por tramos (o «no
  se retiene»), monto no sujeto mensual, importe mínimo de retención, tope por pago y base
  (total, sin IVA o solo el IVA).

Reglas de cambio:
- Agregar una versión desde una fecha cierra la última el día anterior (si seguía vigente) y
  copia sus reglas, para cambiar solo lo que cambió la norma.
- Una versión que ya se usó en algún pago no cambia sus reglas ni su fecha de inicio: solo se le
  puede poner o mover la fecha de fin (sin dejar afuera sus pagos), la norma y las observaciones.
  Una versión sin uso se corrige o se borra.
- Dos versiones de la misma retención nunca valen el mismo día.

Por proveedor: su **ficha** (condición y concepto habitual en cada retención, para no elegirlos en
cada pago) y sus **certificados de exclusión** (número, porcentaje y vigencia).

Quién: cargan y cambian Tesorería o un administrador; ven (sin cambiar) también Contaduría y
Auditoría. Todo queda en `auditoria.evento`, que es el historial de cambios.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import String, cast, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.infrastructure.models import EventoModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.proveedores.infrastructure.models import ProveedorModel
from municipal.modules.tesoreria.application.servicio import (
    NoExiste,
    Repetido,
    SinPermisoTesoreria,
    acceso,
    reglas_de_versiones,
)
from municipal.modules.tesoreria.domain.reglas import (
    Periodo,
    TesoreriaInvalida,
    cierre_de_la_anterior,
    exigir_cubre_pagos,
    exigir_sin_superposicion,
    leer_base,
    texto_periodo,
    validar_nombre_retencion,
    validar_norma,
    validar_observacion,
    validar_organismo,
    validar_vigencia,
)
from municipal.modules.tesoreria.domain.reglas_retencion import (
    Regla,
    armar_regla,
    leer_porcentaje,
    validar_codigo,
    validar_nombre_item,
    validar_numero_certificado,
)
from municipal.modules.tesoreria.infrastructure.models import (
    ConceptoRetencionModel,
    CondicionRetencionModel,
    ExclusionRetencionModel,
    PagoModel,
    ProveedorRetencionModel,
    ReglaRetencionModel,
    RetencionModel,
    TipoRetencionModel,
    TramoRetencionModel,
    VersionRetencionModel,
)
from municipal.shared.domain.tiempo import ahora_utc

ENTIDAD_TIPO = "tipo_retencion"
ENTIDAD_VERSION = "retencion_version"
ENTIDAD_REGLA = "retencion_regla"
ENTIDAD_CONDICION = "retencion_condicion"
ENTIDAD_CONCEPTO = "retencion_concepto"
ENTIDAD_FICHA = "proveedor_retencion"
ENTIDAD_EXCLUSION = "retencion_exclusion"
_DEL_TIPO = (
    ENTIDAD_VERSION,
    ENTIDAD_REGLA,
    ENTIDAD_CONDICION,
    ENTIDAD_CONCEPTO,
    ENTIDAD_FICHA,
    ENTIDAD_EXCLUSION,
)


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


def _para_evento(datos: dict[str, Any]) -> dict[str, Any]:
    return {k: (None if v is None else str(v)) for k, v in datos.items()}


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
    reglas: list[tuple[ReglaRetencionModel, Regla]]


@dataclass(frozen=True, slots=True)
class TipoConVersiones:
    tipo: TipoRetencionModel
    versiones: list[VersionConUso]  # de la más nueva a la más vieja
    conceptos: list[ConceptoRetencionModel]
    condiciones: list[CondicionRetencionModel]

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
    ids = [v.id for v in versiones]
    usos = await _usos(session, ids)
    reglas = await reglas_de_versiones(session, ids)
    salida: dict[uuid.UUID, list[VersionConUso]] = {t: [] for t in tipos}
    for v in versiones:
        salida[v.tipo_id].append(
            VersionConUso(v, usos.get(v.id, Uso(0, None, None)), reglas.get(v.id, []))
        )
    return salida


async def _items[M: (ConceptoRetencionModel, CondicionRetencionModel)](
    session: AsyncSession, modelo: type[M], tipos: list[uuid.UUID]
) -> dict[uuid.UUID, list[M]]:
    orden = (
        (ConceptoRetencionModel.codigo, ConceptoRetencionModel.nombre)
        if modelo is ConceptoRetencionModel
        else (CondicionRetencionModel.nombre,)
    )
    salida: dict[uuid.UUID, list[M]] = {t: [] for t in tipos}
    for x in (
        await session.execute(select(modelo).where(modelo.tipo_id.in_(tipos)).order_by(*orden))
    ).scalars():
        salida[x.tipo_id].append(x)
    return salida


async def _armar(session: AsyncSession, tipos: list[TipoRetencionModel]) -> list[TipoConVersiones]:
    ids = [t.id for t in tipos]
    versiones = await _versiones(session, ids)
    conceptos = await _items(session, ConceptoRetencionModel, ids)
    condiciones = await _items(session, CondicionRetencionModel, ids)
    return [TipoConVersiones(t, versiones[t.id], conceptos[t.id], condiciones[t.id]) for t in tipos]


async def listar(session: AsyncSession, alcance: Alcance) -> list[TipoConVersiones]:
    await _exigir_ve(session, alcance)
    tipos = list(
        (
            await session.execute(select(TipoRetencionModel).order_by(TipoRetencionModel.nombre))
        ).scalars()
    )
    return await _armar(session, tipos)


async def detalle(session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID) -> TipoConVersiones:
    await _exigir_ve(session, alcance)
    tipo = await session.get(TipoRetencionModel, id_tipo)
    if tipo is None:
        raise NoExiste("La retención no existe.")
    return (await _armar(session, [tipo]))[0]


@dataclass(frozen=True, slots=True)
class Cambio:
    ocurrido_en: datetime
    quien: str
    accion: str
    datos: dict[str, Any]


async def historial(session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID) -> list[Cambio]:
    """Los cambios de la retención, sus versiones, reglas, conceptos, condiciones, fichas de
    proveedores y certificados de exclusión, del más nuevo al más viejo."""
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
                    EventoModel.entidad.in_(_DEL_TIPO)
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
    norma: str
    observaciones: str


def _leer_version(d: DatosVersion) -> dict[str, Any]:
    validar_vigencia(d.desde, d.hasta)
    if not 2000 <= d.desde.year <= 2100 or (d.hasta is not None and d.hasta.year > 2100):
        raise TesoreriaInvalida("Fecha no válida.")
    return {
        "desde": d.desde,
        "hasta": d.hasta,
        "norma": validar_norma(d.norma),
        "observaciones": validar_observacion(d.observaciones),
    }


async def crear(
    session: AsyncSession,
    alcance: Alcance,
    *,
    nombre: str,
    organismo: str,
    version: DatosVersion,
) -> TipoRetencionModel:
    """Una retención nueva con su primera versión (todavía sin reglas: hasta que se carguen, no
    se retiene)."""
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


# --- Conceptos y condiciones -------------------------------------------------------------------


async def _guardar_item[M: (ConceptoRetencionModel, CondicionRetencionModel)](
    session: AsyncSession,
    alcance: Alcance,
    modelo: type[M],
    entidad: str,
    id_tipo: uuid.UUID,
    id_item: uuid.UUID | None,
    datos: dict[str, Any],
    repetido: str,
) -> M:
    await _exigir_administra(session, alcance)
    if await session.get(TipoRetencionModel, id_tipo) is None:
        raise NoExiste("La retención no existe.")
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    if id_item is None:
        item = modelo(
            id=uuid.uuid4(),
            tipo_id=id_tipo,
            **datos,
            actualizado_por=firma,
            actualizado_en=ahora,
        )
        session.add(item)
        anterior: dict[str, Any] = {}
    else:
        encontrado = await session.get(modelo, id_item, with_for_update=True)
        if encontrado is None or encontrado.tipo_id != id_tipo:
            raise NoExiste("No existe.")
        item = encontrado
        anterior = {k: getattr(item, k) for k in datos}
        for k, v in datos.items():
            setattr(item, k, v)
        item.actualizado_por = firma
        item.actualizado_en = ahora
    _evento(
        session,
        alcance.actor,
        f"tesoreria.retencion.{entidad.removeprefix('retencion_')}",
        entidad,
        str(item.id),
        {"tipo_id": str(id_tipo), "anterior": _para_evento(anterior), "nueva": _para_evento(datos)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(repetido) from exc
    return item


async def guardar_condicion(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID,
    id_condicion: uuid.UUID | None,
    *,
    nombre: str,
    activo: bool,
) -> CondicionRetencionModel:
    """Condición del proveedor (por ejemplo, «Inscripto» o «No inscripto»)."""
    return await _guardar_item(
        session,
        alcance,
        CondicionRetencionModel,
        ENTIDAD_CONDICION,
        id_tipo,
        id_condicion,
        {"nombre": validar_nombre_item(nombre, "el nombre de la condición"), "activo": activo},
        "Ya hay una condición con ese nombre en esta retención.",
    )


async def guardar_concepto(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID,
    id_concepto: uuid.UUID | None,
    *,
    codigo: str,
    nombre: str,
    activo: bool,
) -> ConceptoRetencionModel:
    """Concepto del pago (por ejemplo, código 78 «Enajenación de bienes muebles»)."""
    return await _guardar_item(
        session,
        alcance,
        ConceptoRetencionModel,
        ENTIDAD_CONCEPTO,
        id_tipo,
        id_concepto,
        {
            "codigo": validar_codigo(codigo),
            "nombre": validar_nombre_item(nombre, "el nombre del concepto"),
            "activo": activo,
        },
        "Ya hay un concepto con ese nombre en esta retención.",
    )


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
    return (await _armar(session, [tipo]))[0]


def _exigir_coherencia(versiones: list[VersionConUso]) -> None:
    exigir_sin_superposicion(
        [Periodo(str(v.version.id), v.version.desde, v.version.hasta) for v in versiones]
    )
    for v in versiones:
        periodo = Periodo(str(v.version.id), v.version.desde, v.version.hasta)
        exigir_cubre_pagos(periodo, v.uso.primer_pago, v.uso.ultimo_pago)


def _copiar_reglas(
    session: AsyncSession,
    de: list[tuple[ReglaRetencionModel, Regla]],
    a: VersionRetencionModel,
    firma: str,
    ahora: datetime,
) -> int:
    for fila, regla in de:
        nueva = ReglaRetencionModel(
            id=uuid.uuid4(),
            version_id=a.id,
            concepto_id=fila.concepto_id,
            condicion_id=fila.condicion_id,
            modo=fila.modo,
            alicuota=fila.alicuota,
            minimo_no_sujeto=fila.minimo_no_sujeto,
            minimo_retencion=fila.minimo_retencion,
            tope=fila.tope,
            acumula=fila.acumula,
            base_minima=fila.base_minima,
            umbral_mensual=fila.umbral_mensual,
            base=fila.base,
            actualizado_por=firma,
            actualizado_en=ahora,
        )
        session.add(nueva)
        for t in regla.tramos:
            session.add(
                TramoRetencionModel(
                    id=uuid.uuid4(),
                    regla_id=nueva.id,
                    desde=t.desde,
                    hasta=t.hasta,
                    fijo=t.fijo,
                    porcentaje=t.porcentaje,
                )
            )
    return len(de)


async def agregar_version(
    session: AsyncSession, alcance: Alcance, id_tipo: uuid.UUID, version: DatosVersion
) -> VersionRetencionModel:
    """Versión nueva desde una fecha: la última se cierra el día anterior si seguía vigente, y
    sus reglas se copian a la nueva para cambiar solo lo que cambió."""
    await _exigir_administra(session, alcance)
    datos = _leer_version(version)
    t = await _tomar_tipo(session, id_tipo)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    ultima = t.versiones[0] if t.versiones else None
    if ultima is not None:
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
    if ultima is not None:
        _copiar_reglas(session, ultima.reglas, v, firma, ahora)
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
    if vu.uso.cantidad and datos["desde"] != anterior["desde"]:
        raise TesoreriaInvalida(
            f"Esta versión ya se usó en {vu.uso.cantidad} retención(es): no cambia la fecha de "
            "inicio. Si cambió la norma, agregá una versión nueva desde la fecha en que rige."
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
    """Solo una versión sin uso (por ejemplo, cargada por error), con sus reglas."""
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
                    **{k: getattr(v, k) for k in ("desde", "hasta", "norma", "observaciones")},
                    "reglas": len(vu.reglas),
                }
            ),
            "nueva": {},
        },
    )
    await session.execute(delete(ReglaRetencionModel).where(ReglaRetencionModel.version_id == v.id))
    await session.delete(v)
    await session.commit()


# --- Reglas ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DatosRegla:
    concepto_id: uuid.UUID
    condicion_id: uuid.UUID
    modo: str
    base: str
    alicuota: str | None
    tramos: list[tuple[str, str | None, str, str]]  # (desde, hasta, fijo, porcentaje)
    minimo_no_sujeto: str
    minimo_retencion: str
    tope: str | None
    acumula: bool = True
    base_minima: str | None = None
    umbral_mensual: str | None = None


def _version_editable(vu: VersionConUso) -> None:
    if vu.uso.cantidad:
        raise TesoreriaInvalida(
            f"Esta versión ya se usó en {vu.uso.cantidad} retención(es): sus reglas no cambian. "
            "Si cambió la norma, agregá una versión nueva desde la fecha en que rige (copia "
            "estas reglas y cambiás solo lo nuevo)."
        )


def _regla_para_evento(fila: ReglaRetencionModel | None, regla: Regla | None) -> dict[str, Any]:
    if fila is None or regla is None:
        return {}
    return _para_evento(
        {
            "concepto_id": fila.concepto_id,
            "condicion_id": fila.condicion_id,
            "modo": fila.modo,
            "base": fila.base,
            "alicuota": fila.alicuota,
            "minimo_no_sujeto": fila.minimo_no_sujeto,
            "minimo_retencion": fila.minimo_retencion,
            "tope": fila.tope,
            "acumula": fila.acumula,
            "base_minima": fila.base_minima,
            "umbral_mensual": fila.umbral_mensual,
            "tramos": "; ".join(
                f"{t.desde}-{t.hasta or ''}: {t.fijo} + {t.porcentaje} %" for t in regla.tramos
            )
            or None,
        }
    )


def _solo_cambios(anterior: dict[str, Any], nueva: dict[str, Any]) -> dict[str, Any]:
    """Para el historial: si la regla ya existía, solo lo que cambió (más su concepto y condición,
    para saber de qué regla se trata)."""
    if not anterior:
        return {"anterior": {}, "nueva": nueva}
    cambiados = [k for k in nueva if nueva[k] != anterior.get(k)]
    return {
        "anterior": {k: anterior.get(k) for k in cambiados},
        "nueva": {
            **{k: nueva[k] for k in ("concepto_id", "condicion_id")},
            **{k: nueva[k] for k in cambiados},
        },
    }


async def guardar_regla(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID,
    id_version: uuid.UUID,
    datos: DatosRegla,
) -> ReglaRetencionModel:
    """Crea o reemplaza la regla de un concepto y una condición en una versión sin uso."""
    await _exigir_administra(session, alcance)
    regla = armar_regla(
        modo=datos.modo,
        base=leer_base(datos.base),
        alicuota=datos.alicuota,
        tramos=datos.tramos,
        minimo_no_sujeto=datos.minimo_no_sujeto,
        minimo_retencion=datos.minimo_retencion,
        tope=datos.tope,
        acumula=datos.acumula,
        base_minima=datos.base_minima,
        umbral_mensual=datos.umbral_mensual,
    )
    t, vu = await _version(session, id_tipo, id_version)
    _version_editable(vu)
    if not any(c.id == datos.concepto_id for c in t.conceptos):
        raise TesoreriaInvalida("Elegí uno de los conceptos de esta retención.")
    if not any(c.id == datos.condicion_id for c in t.condiciones):
        raise TesoreriaInvalida("Elegí una de las condiciones de esta retención.")
    previa = next(
        (
            (f, r)
            for f, r in vu.reglas
            if f.concepto_id == datos.concepto_id and f.condicion_id == datos.condicion_id
        ),
        None,
    )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    anterior = _regla_para_evento(*previa) if previa else {}
    if previa is None:
        fila = ReglaRetencionModel(
            id=uuid.uuid4(),
            version_id=vu.version.id,
            concepto_id=datos.concepto_id,
            condicion_id=datos.condicion_id,
        )
        session.add(fila)
    else:
        fila = previa[0]
        await session.execute(
            delete(TramoRetencionModel).where(TramoRetencionModel.regla_id == fila.id)
        )
    fila.modo = regla.modo.value
    fila.base = regla.base.value
    fila.alicuota = regla.alicuota
    fila.minimo_no_sujeto = regla.minimo_no_sujeto
    fila.minimo_retencion = regla.minimo_retencion
    fila.tope = regla.tope
    fila.acumula = regla.acumula
    fila.base_minima = regla.base_minima
    fila.umbral_mensual = regla.umbral_mensual
    fila.actualizado_por = firma
    fila.actualizado_en = ahora
    await session.flush()
    for tr in regla.tramos:
        session.add(
            TramoRetencionModel(
                id=uuid.uuid4(),
                regla_id=fila.id,
                desde=tr.desde,
                hasta=tr.hasta,
                fijo=tr.fijo,
                porcentaje=tr.porcentaje,
            )
        )
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.regla",
        ENTIDAD_REGLA,
        str(fila.id),
        {
            "tipo_id": str(t.tipo.id),
            "version_id": str(vu.version.id),
            **_solo_cambios(anterior, _regla_para_evento(fila, regla)),
        },
    )
    await session.commit()
    return fila


async def borrar_regla(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID,
    id_version: uuid.UUID,
    id_regla: uuid.UUID,
) -> None:
    await _exigir_administra(session, alcance)
    t, vu = await _version(session, id_tipo, id_version)
    _version_editable(vu)
    previa = next(((f, r) for f, r in vu.reglas if f.id == id_regla), None)
    if previa is None:
        raise NoExiste("La regla no existe.")
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.regla.borrar",
        ENTIDAD_REGLA,
        str(id_regla),
        {
            "tipo_id": str(t.tipo.id),
            "version_id": str(vu.version.id),
            "anterior": _regla_para_evento(*previa),
            "nueva": {},
        },
    )
    await session.execute(delete(ReglaRetencionModel).where(ReglaRetencionModel.id == id_regla))
    await session.commit()


# --- Proveedores: ficha y certificados de exclusión ---------------------------------------------


@dataclass(frozen=True, slots=True)
class FichaProveedor:
    proveedor: ProveedorModel
    fichas: dict[uuid.UUID, ProveedorRetencionModel]  # por retención
    exclusiones: list[ExclusionRetencionModel]


async def fichas(
    session: AsyncSession, alcance: Alcance, *, buscar: str = ""
) -> list[FichaProveedor]:
    """Proveedores con su ficha de retenciones. Sin búsqueda, los que ya tienen algo cargado."""
    await _exigir_ve(session, alcance)
    texto = " ".join((buscar or "").split())
    consulta = select(ProveedorModel).order_by(ProveedorModel.razon_social).limit(100)
    if texto:
        digitos = "".join(ch for ch in texto if ch.isdigit())
        condicion = ProveedorModel.razon_social.ilike(f"%{texto}%") | (
            ProveedorModel.nombre_fantasia.ilike(f"%{texto}%")
        )
        if len(digitos) >= 3:
            condicion = condicion | ProveedorModel.cuit.contains(digitos)
        consulta = consulta.where(condicion)
    else:
        consulta = consulta.where(
            ProveedorModel.id.in_(select(ProveedorRetencionModel.proveedor_id))
            | ProveedorModel.id.in_(select(ExclusionRetencionModel.proveedor_id))
        )
    proveedores = list((await session.execute(consulta)).scalars())
    ids = [p.id for p in proveedores]
    por_prov: dict[uuid.UUID, FichaProveedor] = {
        p.id: FichaProveedor(p, {}, []) for p in proveedores
    }
    if ids:
        for f in (
            await session.execute(
                select(ProveedorRetencionModel).where(ProveedorRetencionModel.proveedor_id.in_(ids))
            )
        ).scalars():
            por_prov[f.proveedor_id].fichas[f.tipo_id] = f
        for e in (
            await session.execute(
                select(ExclusionRetencionModel)
                .where(ExclusionRetencionModel.proveedor_id.in_(ids))
                .order_by(ExclusionRetencionModel.desde.desc())
            )
        ).scalars():
            por_prov[e.proveedor_id].exclusiones.append(e)
    return [por_prov[i] for i in ids]


async def _proveedor_y_tipo(
    session: AsyncSession, id_proveedor: uuid.UUID, id_tipo: uuid.UUID
) -> tuple[ProveedorModel, TipoConVersiones]:
    proveedor = await session.get(ProveedorModel, id_proveedor)
    if proveedor is None:
        raise NoExiste("El proveedor no existe.")
    tipo = await session.get(TipoRetencionModel, id_tipo)
    if tipo is None:
        raise NoExiste("La retención no existe.")
    return proveedor, (await _armar(session, [tipo]))[0]


async def guardar_ficha(
    session: AsyncSession,
    alcance: Alcance,
    id_proveedor: uuid.UUID,
    id_tipo: uuid.UUID,
    *,
    condicion_id: uuid.UUID | None,
    concepto_id: uuid.UUID | None,
) -> ProveedorRetencionModel | None:
    """Condición (y concepto habitual, si tiene) del proveedor en una retención. Sin condición,
    se borra la ficha y se elige en cada pago."""
    await _exigir_administra(session, alcance)
    _, t = await _proveedor_y_tipo(session, id_proveedor, id_tipo)
    if condicion_id is not None and not any(c.id == condicion_id for c in t.condiciones):
        raise TesoreriaInvalida("Elegí una de las condiciones de esta retención.")
    if concepto_id is not None and not any(c.id == concepto_id for c in t.conceptos):
        raise TesoreriaInvalida("Elegí uno de los conceptos de esta retención.")
    if concepto_id is not None and condicion_id is None:
        raise TesoreriaInvalida("Elegí también la condición del proveedor.")
    ficha = await session.get(
        ProveedorRetencionModel, (id_proveedor, id_tipo), with_for_update=True
    )
    anterior = (
        {"condicion_id": ficha.condicion_id, "concepto_id": ficha.concepto_id} if ficha else {}
    )
    nueva = {"condicion_id": condicion_id, "concepto_id": concepto_id} if condicion_id else {}
    if anterior == nueva:
        return ficha
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    if condicion_id is None:
        assert ficha is not None
        await session.delete(ficha)
        ficha = None
    elif ficha is None:
        ficha = ProveedorRetencionModel(
            proveedor_id=id_proveedor,
            tipo_id=id_tipo,
            condicion_id=condicion_id,
            concepto_id=concepto_id,
            actualizado_por=firma,
            actualizado_en=ahora,
        )
        session.add(ficha)
    else:
        ficha.condicion_id = condicion_id
        ficha.concepto_id = concepto_id
        ficha.actualizado_por = firma
        ficha.actualizado_en = ahora
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.ficha",
        ENTIDAD_FICHA,
        f"{id_proveedor}:{id_tipo}",
        {
            "tipo_id": str(id_tipo),
            "proveedor_id": str(id_proveedor),
            "anterior": _para_evento(anterior),
            "nueva": _para_evento(nueva),
        },
    )
    await session.commit()
    return ficha


@dataclass(frozen=True, slots=True)
class DatosExclusion:
    tipo_id: uuid.UUID
    numero: str
    porcentaje: str
    desde: date
    hasta: date | None
    observaciones: str


async def agregar_exclusion(
    session: AsyncSession, alcance: Alcance, id_proveedor: uuid.UUID, datos: DatosExclusion
) -> ExclusionRetencionModel:
    """Certificado de exclusión (o de no retención) que presentó el proveedor."""
    await _exigir_administra(session, alcance)
    await _proveedor_y_tipo(session, id_proveedor, datos.tipo_id)
    validar_vigencia(datos.desde, datos.hasta)
    porcentaje = leer_porcentaje(datos.porcentaje, "el porcentaje de exclusión")
    if porcentaje == Decimal("0"):
        raise TesoreriaInvalida("El porcentaje de exclusión tiene que ser mayor que 0.")
    valores = {
        "numero": validar_numero_certificado(datos.numero),
        "porcentaje": porcentaje,
        "desde": datos.desde,
        "hasta": datos.hasta,
        "observaciones": validar_observacion(datos.observaciones),
    }
    e = ExclusionRetencionModel(
        id=uuid.uuid4(),
        proveedor_id=id_proveedor,
        tipo_id=datos.tipo_id,
        **valores,
        creada_por=_firma(alcance.actor),
        creada_en=ahora_utc(),
    )
    session.add(e)
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.exclusion",
        ENTIDAD_EXCLUSION,
        str(e.id),
        {
            "tipo_id": str(datos.tipo_id),
            "proveedor_id": str(id_proveedor),
            "anterior": {},
            "nueva": _para_evento(valores),
        },
    )
    await session.commit()
    return e


async def borrar_exclusion(
    session: AsyncSession, alcance: Alcance, id_proveedor: uuid.UUID, id_exclusion: uuid.UUID
) -> None:
    """Por ejemplo, cargada por error. Los pagos ya hechos guardan el porcentaje aplicado y el
    número del certificado."""
    await _exigir_administra(session, alcance)
    e = await session.get(ExclusionRetencionModel, id_exclusion)
    if e is None or e.proveedor_id != id_proveedor:
        raise NoExiste("El certificado no existe.")
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.exclusion.borrar",
        ENTIDAD_EXCLUSION,
        str(e.id),
        {
            "tipo_id": str(e.tipo_id),
            "proveedor_id": str(id_proveedor),
            "anterior": _para_evento(
                {k: getattr(e, k) for k in ("numero", "porcentaje", "desde", "hasta")}
            ),
            "nueva": {},
        },
    )
    await session.delete(e)
    await session.commit()


__all__ = [
    "Cambio",
    "DatosExclusion",
    "DatosRegla",
    "DatosVersion",
    "FichaProveedor",
    "TipoConVersiones",
    "VersionConUso",
    "agregar_exclusion",
    "agregar_version",
    "borrar_exclusion",
    "borrar_regla",
    "borrar_version",
    "crear",
    "detalle",
    "fichas",
    "guardar_concepto",
    "guardar_condicion",
    "guardar_ficha",
    "guardar_regla",
    "historial",
    "listar",
    "modificar",
    "modificar_version",
]
