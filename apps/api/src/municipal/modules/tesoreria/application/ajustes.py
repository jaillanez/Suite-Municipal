"""Configuración de Tesorería: oficina, datos del agente de retención, cuentas del municipio,
retenciones y numeración.

Quién: la oficina de Tesorería la cambia un administrador; retenciones, cuentas y datos del
agente, Tesorería o un administrador; el próximo número de orden de pago, Contaduría o un
administrador; el de certificados, Tesorería o un administrador. Todo queda en
`auditoria.evento`.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.infrastructure.models import OficinaModel
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.gasto.domain.reglas import NUMERO_MAXIMO
from municipal.modules.identidad.domain.actor import Permiso
from municipal.modules.tesoreria.application.servicio import (
    TIPOS_NUMERADOR,
    NoExiste,
    Repetido,
    SinPermisoTesoreria,
    acceso,
    configuracion,
)
from municipal.modules.tesoreria.domain.reglas import (
    TesoreriaInvalida,
    leer_alicuota,
    leer_monto,
    validar_banco,
    validar_cuit_agente,
    validar_denominacion,
    validar_inscripcion_agente,
    validar_nombre_retencion,
    validar_numero_cuenta,
    validar_organismo,
)
from municipal.modules.tesoreria.infrastructure.models import (
    ConfiguracionModel,
    CuentaModel,
    NumeradorModel,
    OrdenPagoModel,
    RetencionModel,
    TipoRetencionModel,
)
from municipal.shared.domain.tiempo import ahora_utc


async def _exigir_administra(session: AsyncSession, alcance: Alcance, que: str) -> None:
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoTesoreria(f"{que} lo carga Tesorería o un administrador.")


async def actualizar_configuracion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    oficina_tesoreria: str,
    cuit_agente: str,
    inscripcion_agente: str,
) -> ConfiguracionModel:
    """La oficina solo la cambia un administrador; los datos del agente, también Tesorería."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoTesoreria(
            "La configuración de Tesorería la cambia Tesorería o un administrador."
        )
    cfg = a.config
    anterior = {
        "oficina_tesoreria": cfg.oficina_tesoreria,
        "cuit_agente": bool(cfg.cuit_agente),
        "inscripcion_agente": cfg.inscripcion_agente,
    }
    codigo = (oficina_tesoreria or "").strip()
    if codigo != cfg.oficina_tesoreria:
        if not alcance.actor.puede(Permiso.CONFIGURAR):
            raise SinPermisoTesoreria("Solo un administrador cambia la oficina de Tesorería.")
        of = await session.get(OficinaModel, codigo) if codigo else None
        if of is None or not of.activa:
            raise TesoreriaInvalida("Elegí una oficina activa para Tesorería.")
        cfg.oficina_tesoreria = codigo
    cfg.cuit_agente = validar_cuit_agente(cuit_agente)
    cfg.inscripcion_agente = validar_inscripcion_agente(inscripcion_agente)
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "tesoreria.configuracion",
        "configuracion",
        "1",
        {
            "anterior": anterior,
            # El CUIT no va al registro de eventos: solo si quedó cargado.
            "nueva": {
                "oficina_tesoreria": cfg.oficina_tesoreria,
                "cuit_agente": bool(cfg.cuit_agente),
                "inscripcion_agente": cfg.inscripcion_agente,
            },
        },
    )
    await session.commit()
    return cfg


# --- Cuentas del municipio ---------------------------------------------------------------------


async def listar_cuentas(session: AsyncSession) -> list[CuentaModel]:
    return list(
        (
            await session.execute(
                select(CuentaModel).order_by(CuentaModel.banco, CuentaModel.numero)
            )
        ).scalars()
    )


async def guardar_cuenta(
    session: AsyncSession,
    alcance: Alcance,
    id_cuenta: uuid.UUID | None,
    *,
    banco: str,
    numero: str,
    denominacion: str,
    activa: bool,
) -> CuentaModel:
    await _exigir_administra(session, alcance, "Las cuentas del municipio")
    datos = {
        "banco": validar_banco(banco),
        "numero": validar_numero_cuenta(numero),
        "denominacion": validar_denominacion(denominacion),
        "activa": activa,
    }
    if id_cuenta is None:
        cuenta = CuentaModel(id=uuid.uuid4(), **datos)
        session.add(cuenta)
        anterior: dict[str, Any] = {}
    else:
        existente = await session.get(CuentaModel, id_cuenta)
        if existente is None:
            raise NoExiste("La cuenta no existe.")
        cuenta = existente
        anterior = {k: getattr(cuenta, k) for k in datos}
        for k, v in datos.items():
            setattr(cuenta, k, v)
    cuenta.actualizado_en = ahora_utc()
    cuenta.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "tesoreria.cuenta",
        "cuenta",
        str(cuenta.id),
        {"anterior": anterior, "nueva": datos},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe esa cuenta en ese banco.") from exc
    return cuenta


# --- Retenciones -------------------------------------------------------------------------------


async def listar_tipos(session: AsyncSession) -> list[TipoRetencionModel]:
    return list(
        (
            await session.execute(select(TipoRetencionModel).order_by(TipoRetencionModel.nombre))
        ).scalars()
    )


async def guardar_tipo(
    session: AsyncSession,
    alcance: Alcance,
    id_tipo: uuid.UUID | None,
    *,
    nombre: str,
    organismo: str,
    alicuota: str,
    minimo_mensual: str,
    activa: bool,
) -> TipoRetencionModel:
    await _exigir_administra(session, alcance, "Las retenciones")
    datos: dict[str, Any] = {
        "nombre": validar_nombre_retencion(nombre),
        "organismo": validar_organismo(organismo),
        "alicuota": leer_alicuota(alicuota),
        "minimo_mensual": leer_monto(minimo_mensual or "0", "el mínimo mensual"),
        "activa": activa,
    }
    if id_tipo is None:
        tipo = TipoRetencionModel(id=uuid.uuid4(), **datos)
        session.add(tipo)
        anterior: dict[str, Any] = {}
    else:
        existente = await session.get(TipoRetencionModel, id_tipo)
        if existente is None:
            raise NoExiste("La retención no existe.")
        tipo = existente
        anterior = {k: str(getattr(tipo, k)) for k in datos}
        for k, v in datos.items():
            setattr(tipo, k, v)
    tipo.actualizado_en = ahora_utc()
    tipo.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "tesoreria.retencion.tipo",
        "tipo_retencion",
        str(tipo.id),
        {"anterior": anterior, "nueva": {k: str(v) for k, v in datos.items()}},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido("Ya existe una retención con ese nombre.") from exc
    return tipo


# --- Numeración --------------------------------------------------------------------------------


async def fijar_proximo_numero(
    session: AsyncSession, alcance: Alcance, *, tipo: str, anio: int, proximo: int
) -> int:
    """Para seguir la numeración que traen Contaduría (órdenes de pago, por ejemplo desde la
    4487) y Tesorería (certificados). No puede ir por debajo de un número ya usado en el año."""
    if tipo not in TIPOS_NUMERADOR:
        raise TesoreriaInvalida("Numeración no válida.")
    a = await acceso(session, alcance)
    de_contaduria = tipo == "orden_pago"
    puede = a.configura or (a.es_contaduria if de_contaduria else a.es_tesoreria)
    if not puede:
        quien = "Contaduría" if de_contaduria else "Tesorería"
        raise SinPermisoTesoreria(f"Este número lo fija {quien} o un administrador.")
    if not 2000 <= anio <= 2100:
        raise TesoreriaInvalida("Año no válido.")
    if isinstance(proximo, bool) or not 1 <= proximo <= NUMERO_MAXIMO:
        raise TesoreriaInvalida(f"El próximo número va de 1 a {NUMERO_MAXIMO}.")
    if de_contaduria:
        usado = await session.scalar(
            select(func.max(OrdenPagoModel.numero)).where(OrdenPagoModel.anio == anio)
        )
    else:
        usado = await session.scalar(
            select(func.max(RetencionModel.certificado)).where(RetencionModel.anio == anio)
        )
    usado = usado or 0
    if proximo <= usado:
        raise TesoreriaInvalida(
            f"El próximo número tiene que ser mayor que {usado}, el último usado en {anio}."
        )
    await session.execute(
        insert(NumeradorModel).values(tipo=tipo, anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorModel, (tipo, anio), with_for_update=True, populate_existing=True
    )
    assert fila is not None
    anterior = fila.ultimo + 1
    fila.ultimo = proximo - 1
    _evento(
        session,
        alcance.actor,
        "tesoreria.numeracion",
        "numerador",
        f"{tipo}/{anio}",
        {"anterior": anterior, "proximo": proximo},
    )
    await session.commit()
    return proximo


__all__ = [
    "actualizar_configuracion",
    "configuracion",
    "fijar_proximo_numero",
    "guardar_cuenta",
    "guardar_tipo",
    "listar_cuentas",
    "listar_tipos",
]
