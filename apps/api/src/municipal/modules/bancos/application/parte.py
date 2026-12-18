"""Parte de Tesorería: transferencias y QR del día. Ver `domain/parte.py`.

Quién: el parte lo carga y lo confirma la oficina de Tesorería; consulta quien ve Bancos. El
asiento de cada parte lo pasa Contaduría al diario desde Contabilidad → Asientos de Tesorería.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.contable import _guardados, nombre_banco
from municipal.modules.bancos.application.servicio import (
    NoExiste,
    _motivo,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.asientos import Asiento, CuentaContable, clave_banco
from municipal.modules.bancos.domain.parte import (
    ETIQUETA_MEDIO,
    TIPOS_CONFIRMABLES,
    Confirmado,
    Medio,
    asiento_parte,
    confirmado,
    leer_medio,
    leer_ramos,
    total,
    validar_detalle,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.bancos.domain.tarjetas import Ramo
from municipal.modules.bancos.infrastructure.models import (
    CanalModel,
    LiquidacionTarjetaModel,
    MovimientoModel,
    ParteModel,
    ParteMovimientoModel,
    ParteRamoModel,
)
from municipal.modules.contabilidad.infrastructure.models import AsientoModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc

MAXIMO_DIAS = 366
# Créditos que se ofrecen para confirmar: desde estos días antes del período (boletas pendientes).
DIAS_CANDIDATOS = 60
MAXIMO_CANDIDATOS = 1000


def describir_parte(p: ParteModel, cuenta: CuentaModel | None) -> str:
    banco = nombre_banco(cuenta) if cuenta else "cuenta bancaria"
    texto = (
        f"Parte de Tesorería del {p.fecha:%d/%m/%Y} · {ETIQUETA_MEDIO[Medio(p.medio)]} · {banco}"
    )
    if p.detalle:
        texto += f" · {p.detalle}"
    return texto[:300]


async def _cuenta_activa(session: AsyncSession, valor: str | None) -> CuentaModel:
    try:
        cta = await session.get(CuentaModel, uuid.UUID((valor or "").strip()))
    except ValueError:
        cta = None
    if cta is None:
        raise BancoInvalido("Elegí la cuenta donde entran.")
    if not cta.activa:
        raise BancoInvalido("La cuenta está dada de baja.")
    return cta


async def _en_diario(session: AsyncSession, id_parte: uuid.UUID) -> int | None:
    numero: int | None = await session.scalar(
        select(AsientoModel.numero).where(
            AsientoModel.parte_id == id_parte, AsientoModel.anulado.is_(False)
        )
    )
    return numero


async def _editable(session: AsyncSession, id_parte: uuid.UUID) -> ParteModel:
    p = await session.get(ParteModel, id_parte, with_for_update=True)
    if p is None:
        raise NoExiste("El parte no existe.")
    if p.anulado:
        raise BancoInvalido("El parte está anulado.")
    numero = await _en_diario(session, p.id)
    if numero is not None:
        raise BancoInvalido(
            f"El asiento de este parte ya está en el libro diario (n.º {numero}): Contaduría "
            "tiene que anularlo primero."
        )
    return p


def _guardar_ramos(
    session: AsyncSession, id_parte: uuid.UUID, ramos: Mapping[Ramo, Decimal]
) -> None:
    for ramo, imp in ramos.items():
        session.add(ParteRamoModel(parte_id=id_parte, ramo=ramo.value, importe=imp))


async def registrar(
    session: AsyncSession,
    alcance: Alcance,
    *,
    fecha: date,
    cuenta: str,
    medio: str,
    ramos: Mapping[str, str | None],
    detalle: str = "",
) -> ParteModel:
    await exigir_opera(session, alcance)
    if fecha > _hoy():
        raise BancoInvalido("La fecha del parte no puede ser posterior a hoy.")
    m = leer_medio(medio)
    importes = leer_ramos(ramos)
    texto = validar_detalle(detalle)
    cta = await _cuenta_activa(session, cuenta)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    p = ParteModel(
        id=uuid.uuid4(),
        fecha=fecha,
        cuenta_id=cta.id,
        medio=m.value,
        detalle=texto,
        anulado=False,
        motivo_anulacion="",
        creado_por=firma,
        creado_en=ahora,
        actualizado_por=firma,
        actualizado_en=ahora,
    )
    session.add(p)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise BancoInvalido(
            f"Ya está cargado el parte de {ETIQUETA_MEDIO[m].lower()} del {fecha:%d/%m/%Y} de "
            "esa cuenta: corregilo en vez de cargarlo de nuevo."
        ) from exc
    _guardar_ramos(session, p.id, importes)
    _evento(
        session,
        alcance.actor,
        "bancos.parte",
        "parte",
        str(p.id),
        {
            "fecha": fecha.isoformat(),
            "medio": m.value,
            "cuenta": str(cta.id),
            "ramos": {r.value: str(v) for r, v in importes.items()},
        },
    )
    await session.commit()
    return p


async def corregir(
    session: AsyncSession,
    alcance: Alcance,
    id_parte: uuid.UUID,
    *,
    ramos: Mapping[str, str | None],
    detalle: str = "",
) -> ParteModel:
    await exigir_opera(session, alcance)
    p = await _editable(session, id_parte)
    importes = leer_ramos(ramos)
    p.detalle = validar_detalle(detalle)
    p.actualizado_por = _firma(alcance.actor)
    p.actualizado_en = ahora_utc()
    await session.execute(delete(ParteRamoModel).where(ParteRamoModel.parte_id == p.id))
    _guardar_ramos(session, p.id, importes)
    _evento(
        session,
        alcance.actor,
        "bancos.parte.corregido",
        "parte",
        str(p.id),
        {"ramos": {r.value: str(v) for r, v in importes.items()}},
    )
    await session.commit()
    return p


async def confirmar(
    session: AsyncSession, alcance: Alcance, id_parte: uuid.UUID, ids_movimiento: list[uuid.UUID]
) -> ParteModel:
    """Los créditos del libro banco elegidos quedan como los confirmados del parte (reemplaza la
    elección anterior)."""
    await exigir_opera(session, alcance)
    p = await _editable(session, id_parte)
    elegidos = list(dict.fromkeys(ids_movimiento))
    if len(elegidos) > MAXIMO_CANDIDATOS:
        raise BancoInvalido("Son demasiados créditos para un solo parte.")
    antes = set(
        (
            await session.execute(
                select(ParteMovimientoModel.movimiento_id).where(
                    ParteMovimientoModel.parte_id == p.id
                )
            )
        ).scalars()
    )
    nuevos = [i for i in elegidos if i not in antes]
    if nuevos:
        movs = {
            m.id: m
            for m in (
                await session.execute(
                    select(MovimientoModel).where(MovimientoModel.id.in_(nuevos)).with_for_update()
                )
            ).scalars()
        }
        otros = {
            x.movimiento_id: x.parte_id
            for x in (
                await session.execute(
                    select(ParteMovimientoModel).where(
                        ParteMovimientoModel.movimiento_id.in_(nuevos)
                    )
                )
            ).scalars()
        }
        con_liq = set(
            (
                await session.execute(
                    select(LiquidacionTarjetaModel.movimiento_id).where(
                        LiquidacionTarjetaModel.movimiento_id.in_(nuevos)
                    )
                )
            ).scalars()
        )
        en_diario = {
            mid: n
            for mid, n in (
                await session.execute(
                    select(AsientoModel.movimiento_id, AsientoModel.numero).where(
                        AsientoModel.movimiento_id.in_(nuevos), AsientoModel.anulado.is_(False)
                    )
                )
            ).tuples()
        }
        tipos = {t.value for t in TIPOS_CONFIRMABLES}
        for i in nuevos:
            m = movs.get(i)
            if m is None:
                raise NoExiste("Algún crédito ya no existe: actualizá la página.")
            quien = f"El crédito del {m.fecha:%d/%m/%Y} por {formatear_pesos(m.importe)}"
            if m.anulado:
                raise BancoInvalido(f"{quien} está anulado.")
            if m.cuenta_id != p.cuenta_id:
                raise BancoInvalido(f"{quien} es de otra cuenta bancaria.")
            if m.tipo not in tipos:
                raise BancoInvalido(
                    f"{quien} no es una transferencia recibida, un crédito del banco ni una "
                    "recaudación por canal."
                )
            if i in otros:
                raise BancoInvalido(f"{quien} ya está confirmado en otro parte.")
            if i in con_liq:
                raise BancoInvalido(f"{quien} tiene liquidaciones de tarjeta vinculadas.")
            if i in en_diario:
                raise BancoInvalido(
                    f"{quien} ya tiene su asiento en el libro diario (n.º {en_diario[i]})."
                )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    quitar = [i for i in antes if i not in set(elegidos)]
    if quitar:
        await session.execute(
            delete(ParteMovimientoModel).where(
                ParteMovimientoModel.parte_id == p.id,
                ParteMovimientoModel.movimiento_id.in_(quitar),
            )
        )
    for i in nuevos:
        session.add(
            ParteMovimientoModel(movimiento_id=i, parte_id=p.id, creado_por=firma, creado_en=ahora)
        )
    _evento(
        session,
        alcance.actor,
        "bancos.parte.confirmado",
        "parte",
        str(p.id),
        {"agregados": [str(i) for i in nuevos], "quitados": [str(i) for i in quitar]},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise BancoInvalido(
            "Otra persona confirmó alguno de estos créditos al mismo tiempo: actualizá la página."
        ) from exc
    return p


async def anular(
    session: AsyncSession, alcance: Alcance, id_parte: uuid.UUID, *, motivo: str
) -> ParteModel:
    """Anula el parte y libera los créditos confirmados."""
    await exigir_opera(session, alcance)
    p = await _editable(session, id_parte)
    m = _motivo(motivo)
    await session.execute(delete(ParteMovimientoModel).where(ParteMovimientoModel.parte_id == p.id))
    p.anulado = True
    p.motivo_anulacion = m
    p.anulado_por = _firma(alcance.actor)
    p.anulado_en = ahora_utc()
    _evento(session, alcance.actor, "bancos.parte.anulado", "parte", str(p.id), {"motivo": m})
    await session.commit()
    return p


# --- Lectura ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParteLeido:
    parte: ParteModel
    cuenta: CuentaModel | None
    ramos: dict[Ramo, Decimal]
    movimientos: list[MovimientoModel]
    total: Decimal
    confirmado: Decimal
    asiento: Asiento
    en_diario: int | None


async def _leer(
    session: AsyncSession, partes: list[ParteModel], vinc: dict[str, CuentaContable]
) -> list[ParteLeido]:
    if not partes:
        return []
    ids = [p.id for p in partes]
    ramos: dict[uuid.UUID, dict[Ramo, Decimal]] = {}
    for fila in (
        await session.execute(select(ParteRamoModel).where(ParteRamoModel.parte_id.in_(ids)))
    ).scalars():
        ramos.setdefault(fila.parte_id, {})[Ramo(fila.ramo)] = fila.importe
    movs: dict[uuid.UUID, list[MovimientoModel]] = {}
    for pm, m in (
        await session.execute(
            select(ParteMovimientoModel, MovimientoModel)
            .join(MovimientoModel, MovimientoModel.id == ParteMovimientoModel.movimiento_id)
            .where(ParteMovimientoModel.parte_id.in_(ids))
            .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
        )
    ).tuples():
        movs.setdefault(pm.parte_id, []).append(m)
    canales = {c.id: c for c in (await session.execute(select(CanalModel))).scalars()}
    cuentas = {
        c.id: c
        for c in (
            await session.execute(
                select(CuentaModel).where(CuentaModel.id.in_({p.cuenta_id for p in partes}))
            )
        ).scalars()
    }
    numeros = {
        pid: n
        for pid, n in (
            await session.execute(
                select(AsientoModel.parte_id, AsientoModel.numero).where(
                    AsientoModel.parte_id.in_(ids), AsientoModel.anulado.is_(False)
                )
            )
        ).tuples()
    }
    salida = []
    for p in partes:
        r = {x: ramos.get(p.id, {})[x] for x in Ramo if x in ramos.get(p.id, {})}
        lista = movs.get(p.id, [])
        conf = [_confirmado(m, canales) for m in lista]
        cta = cuentas.get(p.cuenta_id)
        banco = (clave_banco(p.cuenta_id), nombre_banco(cta) if cta else "Cuenta bancaria")
        salida.append(
            ParteLeido(
                p,
                cta,
                r,
                lista,
                total(r),
                confirmado(conf),
                asiento_parte(vinc, banco=banco, ramos=r, confirmados=conf),
                numeros.get(p.id),
            )
        )
    return salida


def _confirmado(m: MovimientoModel, canales: dict[uuid.UUID, CanalModel]) -> Confirmado:
    canal = canales.get(m.canal_id) if m.canal_id else None
    return Confirmado(
        importe=m.importe,
        bruto=m.bruto,
        canal=(canal.id, canal.nombre) if canal else None,
        acredita_neto=canal is not None and canal.acredita == "neto",
    )


@dataclass(frozen=True, slots=True)
class Partes:
    desde: date
    hasta: date
    partes: list[ParteLeido]
    pendientes: list[ParteLeido]  # de cualquier fecha anterior, que todavía no cierran
    candidatos: list[MovimientoModel]  # créditos sin confirmar en ningún parte
    canales: dict[uuid.UUID, CanalModel]
    cuentas: list[CuentaModel]
    faltan: list[str]
    puede_operar: bool


def _rango(desde: date, hasta: date) -> None:
    if hasta < desde:
        raise BancoInvalido("La fecha «hasta» no puede ser anterior a «desde».")
    if (hasta - desde).days > MAXIMO_DIAS:
        raise BancoInvalido("El período no puede superar un año.")


async def _vinculos(session: AsyncSession) -> dict[str, CuentaContable]:
    guardados = await _guardados(session)
    return {k: CuentaContable(c.codigo, c.nombre, c.id) for k, c in guardados.items()}


async def partes(session: AsyncSession, alcance: Alcance, desde: date, hasta: date) -> Partes:
    a = await exigir_ve(session, alcance)
    _rango(desde, hasta)
    vinc = await _vinculos(session)
    del_periodo = list(
        (
            await session.execute(
                select(ParteModel)
                .where(ParteModel.fecha >= desde, ParteModel.fecha <= hasta)
                .order_by(ParteModel.fecha, ParteModel.medio, ParteModel.creado_en)
            )
        ).scalars()
    )
    anteriores = list(
        (
            await session.execute(
                select(ParteModel)
                .where(ParteModel.fecha < desde, ParteModel.anulado.is_(False))
                .order_by(ParteModel.fecha, ParteModel.medio)
            )
        ).scalars()
    )
    leidos = await _leer(session, del_periodo, vinc)
    viejos = [
        x
        for x in await _leer(session, anteriores, vinc)
        if x.en_diario is None and (x.asiento.aviso or x.total != x.confirmado)
    ]
    ya = select(ParteMovimientoModel.movimiento_id)
    con_liq = select(LiquidacionTarjetaModel.movimiento_id).where(
        LiquidacionTarjetaModel.movimiento_id.is_not(None)
    )
    con_asiento = select(AsientoModel.movimiento_id).where(
        AsientoModel.movimiento_id.is_not(None), AsientoModel.anulado.is_(False)
    )
    candidatos = list(
        (
            await session.execute(
                select(MovimientoModel)
                .where(
                    MovimientoModel.anulado.is_(False),
                    MovimientoModel.tipo.in_([t.value for t in TIPOS_CONFIRMABLES]),
                    MovimientoModel.fecha >= desde - timedelta(days=DIAS_CANDIDATOS),
                    MovimientoModel.fecha <= hasta + timedelta(days=DIAS_CANDIDATOS),
                    MovimientoModel.id.not_in(ya),
                    MovimientoModel.id.not_in(con_liq),
                    MovimientoModel.id.not_in(con_asiento),
                )
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
                .limit(MAXIMO_CANDIDATOS)
            )
        ).scalars()
    )
    cuentas = list(
        (
            await session.execute(
                select(CuentaModel)
                .where(CuentaModel.activa.is_(True))
                .order_by(CuentaModel.banco, CuentaModel.numero)
            )
        ).scalars()
    )
    faltan: list[str] = []
    for x in [*leidos, *viejos]:
        if x.parte.anulado:
            continue
        for f in x.asiento.faltan:
            if f not in faltan:
                faltan.append(f)
    canales = {c.id: c for c in (await session.execute(select(CanalModel))).scalars()}
    return Partes(desde, hasta, leidos, viejos, candidatos, canales, cuentas, faltan, a.opera)


def cobrado(m: MovimientoModel, canales: dict[uuid.UUID, CanalModel]) -> Decimal:
    """Lo que el crédito cuenta contra el parte (el bruto si el canal acredita el neto)."""
    return _confirmado(m, canales).cobrado


# --- Para el libro diario ---------------------------------------------------------------------


async def partes_para_diario(session: AsyncSession, desde: date, hasta: date) -> list[ParteLeido]:
    """Partes vigentes del período con su asiento propuesto. No controla permisos."""
    vinc = await _vinculos(session)
    filas = list(
        (
            await session.execute(
                select(ParteModel)
                .where(
                    ParteModel.anulado.is_(False),
                    ParteModel.fecha >= desde,
                    ParteModel.fecha <= hasta,
                )
                .order_by(ParteModel.fecha, ParteModel.medio, ParteModel.creado_en)
            )
        ).scalars()
    )
    return await _leer(session, filas, vinc)


async def en_diario_partes(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, AsientoModel]:
    if not ids:
        return {}
    return {
        a.parte_id: a
        for a in (
            await session.execute(
                select(AsientoModel).where(
                    AsientoModel.parte_id.in_(ids), AsientoModel.anulado.is_(False)
                )
            )
        ).scalars()
        if a.parte_id is not None
    }


async def parte_de_movimientos(
    session: AsyncSession, ids_movimiento: list[uuid.UUID]
) -> dict[uuid.UUID, ParteModel]:
    """El parte en que está confirmado cada crédito (los que no están, no aparecen)."""
    if not ids_movimiento:
        return {}
    return {
        pm.movimiento_id: p
        for pm, p in (
            await session.execute(
                select(ParteMovimientoModel, ParteModel)
                .join(ParteModel, ParteModel.id == ParteMovimientoModel.parte_id)
                .where(ParteMovimientoModel.movimiento_id.in_(ids_movimiento))
            )
        ).tuples()
    }
