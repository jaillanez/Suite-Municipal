"""Colectores y sus rendiciones. Ver `domain/colectores.py`.

Quién: los colectores los da de alta Tesorería o un administrador (como los canales); las
rendiciones las carga la oficina de Tesorería; consulta quien ve Bancos. El asiento de las
rendiciones en efectivo o con tarjeta lo pasa Contaduría al diario; el de las depositadas sale del
libro banco.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro
from municipal.modules.bancos.application.contable import _guardados, nombre_banco
from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    SinPermisoBancos,
    _bloquear_cuenta,
    _exigir_fecha,
    _libro,
    _motivo,
    acceso,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.asientos import Asiento, CuentaContable, clave_banco
from municipal.modules.bancos.domain.colectores import (
    ETIQUETA_DESTINO,
    Destino,
    asiento_rendicion,
    comision,
    leer_destino,
    leer_porcentaje,
    validar_detalle,
    validar_nombre,
    validar_numero_colector,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido, Origen, Tipo, leer_importe
from municipal.modules.bancos.domain.tarjetas import ETIQUETA_RAMO, Ramo, leer_ramo
from municipal.modules.bancos.infrastructure.models import (
    ColectorModel,
    MovimientoModel,
    RendicionColectorModel,
)
from municipal.modules.contabilidad.infrastructure.models import AsientoModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.tiempo import ahora_utc

MAXIMO_DIAS = 366


def nombre_colector(c: ColectorModel) -> str:
    return f"Colector n.º {c.numero} {c.nombre}"


# --- Colectores --------------------------------------------------------------------------------


async def listar(session: AsyncSession, alcance: Alcance) -> tuple[list[ColectorModel], bool]:
    a = await exigir_ve(session, alcance)
    filas = (await session.execute(select(ColectorModel).order_by(ColectorModel.numero))).scalars()
    return list(filas), a.administra


async def guardar(
    session: AsyncSession,
    alcance: Alcance,
    id_colector: uuid.UUID | None,
    *,
    numero: int | str,
    nombre: str,
    porcentaje: str,
    activo: bool,
) -> ColectorModel:
    """Alta (sin id) o cambio. No se borran: se dan de baja. El porcentaje nuevo vale para las
    rendiciones que se carguen después (las anteriores guardan el suyo)."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos("Los colectores los cargan Tesorería o un administrador.")
    n = validar_numero_colector(numero)
    limpio = validar_nombre(nombre)
    pct = leer_porcentaje(porcentaje)
    repetido = select(ColectorModel.id).where(ColectorModel.numero == n)
    if id_colector is not None:
        repetido = repetido.where(ColectorModel.id != id_colector)
    if await session.scalar(repetido) is not None:
        raise BancoInvalido(f"Ya hay un colector con el número {n}.")
    if id_colector is None:
        c = ColectorModel(id=uuid.uuid4())
        session.add(c)
        anterior = None
    else:
        encontrado = await session.get(ColectorModel, id_colector, with_for_update=True)
        if encontrado is None:
            raise NoExiste("El colector no existe.")
        c = encontrado
        anterior = {
            "numero": c.numero,
            "nombre": c.nombre,
            "porcentaje": str(c.porcentaje),
            "activo": c.activo,
        }
    c.numero = n
    c.nombre = limpio
    c.porcentaje = pct
    c.activo = bool(activo)
    c.actualizado_en = ahora_utc()
    c.actualizado_por = _firma(alcance.actor)
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.colector",
        "colector",
        str(c.id),
        {
            "anterior": anterior,
            "numero": n,
            "nombre": limpio,
            "porcentaje": str(pct),
            "activo": c.activo,
        },
    )
    await session.commit()
    return c


# --- Rendiciones -------------------------------------------------------------------------------


async def registrar_rendicion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    colector: str,
    fecha: date,
    ramo: str,
    destino: str,
    cuenta: str | None,
    importe: str,
    detalle: str = "",
) -> RendicionColectorModel:
    await exigir_opera(session, alcance)
    try:
        col = await session.get(ColectorModel, uuid.UUID((colector or "").strip()))
    except ValueError:
        col = None
    if col is None:
        raise BancoInvalido("Elegí el colector.")
    if not col.activo:
        raise BancoInvalido(f"{nombre_colector(col)} está dado de baja.")
    if fecha > _hoy():
        raise BancoInvalido("La fecha de la rendición no puede ser posterior a hoy.")
    r = leer_ramo(ramo)
    d = leer_destino(destino)
    monto = leer_importe(importe)
    texto = validar_detalle(detalle)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    id_cuenta: uuid.UUID | None = None
    mov: MovimientoModel | None = None
    if d == Destino.BANCO:
        try:
            cta = await session.get(CuentaModel, uuid.UUID((cuenta or "").strip()))
        except ValueError:
            cta = None
        if cta is None:
            raise BancoInvalido("Elegí la cuenta donde depositó o transfirió el colector.")
        if not cta.activa:
            raise BancoInvalido("La cuenta está dada de baja.")
        await _bloquear_cuenta(session, cta.id)
        lib = await _libro(session, cta.id)
        await _exigir_fecha(session, lib, fecha)
        id_cuenta = cta.id
        mov = registro.nuevo(
            cuenta_id=cta.id,
            fecha=fecha,
            tipo=Tipo.COLECTOR,
            importe=monto,
            concepto=f"{nombre_colector(col)} · {ETIQUETA_RAMO[r]}",
            comprobante="",
            origen=Origen.COLECTOR,
            firma=firma,
            ahora=ahora,
        )
        session.add(mov)
        await session.flush()
    rend = RendicionColectorModel(
        id=uuid.uuid4(),
        colector_id=col.id,
        fecha=fecha,
        ramo=r.value,
        destino=d.value,
        cuenta_id=id_cuenta,
        movimiento_id=mov.id if mov else None,
        importe=monto,
        porcentaje=col.porcentaje,
        comision=comision(monto, col.porcentaje),
        detalle=texto,
        anulado=False,
        motivo_anulacion="",
        creado_por=firma,
        creado_en=ahora,
    )
    session.add(rend)
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.rendicion_colector",
        "rendicion_colector",
        str(rend.id),
        {
            "colector": col.numero,
            "fecha": fecha.isoformat(),
            "ramo": r.value,
            "destino": d.value,
            "importe": str(monto),
            "comision": str(rend.comision),
            "movimiento": str(mov.id) if mov else None,
        },
    )
    await session.commit()
    return rend


async def _numero_en_diario(session: AsyncSession, rend: RendicionColectorModel) -> int | None:
    if rend.movimiento_id is not None:
        condicion = AsientoModel.movimiento_id == rend.movimiento_id
    else:
        condicion = AsientoModel.rendicion_colector_id == rend.id
    numero: int | None = await session.scalar(
        select(AsientoModel.numero).where(condicion, AsientoModel.anulado.is_(False))
    )
    return numero


async def anular_rendicion(
    session: AsyncSession, alcance: Alcance, id_rendicion: uuid.UUID, *, motivo: str
) -> RendicionColectorModel:
    """Anula la rendición y, si fue al banco, su movimiento (si no está conciliado)."""
    await exigir_opera(session, alcance)
    rend = await session.get(RendicionColectorModel, id_rendicion, with_for_update=True)
    if rend is None:
        raise NoExiste("La rendición no existe.")
    if rend.anulado:
        raise BancoInvalido("La rendición ya está anulada.")
    numero = await _numero_en_diario(session, rend)
    if numero is not None:
        raise BancoInvalido(
            f"El asiento de esta rendición ya está en el libro diario (n.º {numero}): "
            "Contaduría tiene que anularlo primero."
        )
    m = _motivo(motivo)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    if rend.movimiento_id is not None:
        mov = await session.get(MovimientoModel, rend.movimiento_id, with_for_update=True)
        if mov is not None and not mov.anulado:
            try:
                await registro.anular(session, mov, motivo=m, firma=firma, ahora=ahora)
            except registro.MovimientoConciliado as exc:
                raise BancoInvalido(str(exc)) from exc
    rend.anulado = True
    rend.motivo_anulacion = m
    rend.anulado_por = firma
    rend.anulado_en = ahora
    _evento(
        session,
        alcance.actor,
        "bancos.rendicion_colector.anulada",
        "rendicion_colector",
        str(rend.id),
        {"motivo": m, "importe": str(rend.importe)},
    )
    await session.commit()
    return rend


# --- Pantalla: período ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RendicionLeida:
    rendicion: RendicionColectorModel
    colector: ColectorModel
    banco: str  # cuenta del depósito, si fue al banco
    asiento: Asiento
    en_diario: int | None  # número del asiento vigente
    conciliado: bool


@dataclass(frozen=True, slots=True)
class ComisionColector:
    colector: ColectorModel
    recaudado: Decimal
    comision: Decimal
    rendiciones: int


@dataclass(frozen=True, slots=True)
class Colectores:
    desde: date
    hasta: date
    colectores: list[ColectorModel]
    rendiciones: list[RendicionLeida]
    comisiones: list[ComisionColector]
    total_recaudado: Decimal
    total_comision: Decimal
    cuentas: list[CuentaModel]
    faltan: list[str]
    puede_operar: bool
    puede_editar: bool


def _rango(desde: date, hasta: date) -> None:
    if hasta < desde:
        raise BancoInvalido("La fecha «hasta» no puede ser anterior a «desde».")
    if (hasta - desde).days > MAXIMO_DIAS:
        raise BancoInvalido("El período no puede superar un año.")


def _asiento(
    vinc: dict[str, CuentaContable],
    rend: RendicionColectorModel,
    bancos: dict[uuid.UUID, CuentaModel],
) -> Asiento:
    banco = None
    if rend.cuenta_id is not None:
        b = bancos.get(rend.cuenta_id)
        banco = (clave_banco(rend.cuenta_id), nombre_banco(b) if b else "Cuenta bancaria")
    return asiento_rendicion(
        vinc,
        destino=Destino(rend.destino),
        ramo=Ramo(rend.ramo),
        importe=rend.importe,
        banco=banco,
    )


async def colectores(
    session: AsyncSession, alcance: Alcance, desde: date, hasta: date
) -> Colectores:
    a = await exigir_ve(session, alcance)
    _rango(desde, hasta)
    guardados = await _guardados(session)
    vinc = {k: CuentaContable(c.codigo, c.nombre, c.id) for k, c in guardados.items()}
    bancos = {c.id: c for c in (await session.execute(select(CuentaModel))).scalars()}
    todos = list(
        (await session.execute(select(ColectorModel).order_by(ColectorModel.numero))).scalars()
    )
    por_id = {c.id: c for c in todos}
    filas = list(
        (
            await session.execute(
                select(RendicionColectorModel)
                .where(RendicionColectorModel.fecha >= desde, RendicionColectorModel.fecha <= hasta)
                .order_by(RendicionColectorModel.fecha, RendicionColectorModel.creado_en)
            )
        ).scalars()
    )
    ids_mov = [r.movimiento_id for r in filas if r.movimiento_id is not None]
    ids_rend = [r.id for r in filas if r.movimiento_id is None]
    en_diario_mov: dict[uuid.UUID, int] = {}
    en_diario_rend: dict[uuid.UUID, int] = {}
    conciliados: set[uuid.UUID] = set()
    if ids_mov:
        for id_mov, numero in (
            await session.execute(
                select(AsientoModel.movimiento_id, AsientoModel.numero).where(
                    AsientoModel.movimiento_id.in_(ids_mov), AsientoModel.anulado.is_(False)
                )
            )
        ).tuples():
            if id_mov is not None:
                en_diario_mov[id_mov] = numero
        conciliados = set(
            (
                await session.execute(
                    select(MovimientoModel.id).where(
                        MovimientoModel.id.in_(ids_mov), MovimientoModel.grupo_id.is_not(None)
                    )
                )
            ).scalars()
        )
    if ids_rend:
        for id_rend, numero in (
            await session.execute(
                select(AsientoModel.rendicion_colector_id, AsientoModel.numero).where(
                    AsientoModel.rendicion_colector_id.in_(ids_rend),
                    AsientoModel.anulado.is_(False),
                )
            )
        ).tuples():
            if id_rend is not None:
                en_diario_rend[id_rend] = numero
    leidas: list[RendicionLeida] = []
    faltan: list[str] = []
    acumulado: dict[uuid.UUID, list[Decimal]] = {}
    for r in filas:
        asiento = _asiento(vinc, r, bancos)
        b = bancos.get(r.cuenta_id) if r.cuenta_id else None
        en_diario = (
            en_diario_mov.get(r.movimiento_id)
            if r.movimiento_id is not None
            else en_diario_rend.get(r.id)
        )
        leidas.append(
            RendicionLeida(
                r,
                por_id[r.colector_id],
                nombre_banco(b) if b else "",
                asiento,
                en_diario,
                r.movimiento_id in conciliados,
            )
        )
        if r.anulado:
            continue
        for f in asiento.faltan:
            if f not in faltan:
                faltan.append(f)
        suma = acumulado.setdefault(r.colector_id, [CERO, CERO, Decimal(0)])
        suma[0] += r.importe
        suma[1] += r.comision
        suma[2] += 1
    comisiones = [
        ComisionColector(por_id[i], v[0], v[1], int(v[2]))
        for i, v in sorted(acumulado.items(), key=lambda x: por_id[x[0]].numero)
    ]
    activas = sorted((c for c in bancos.values() if c.activa), key=lambda c: (c.banco, c.numero))
    return Colectores(
        desde,
        hasta,
        todos,
        leidas,
        comisiones,
        sum((c.recaudado for c in comisiones), CERO),
        sum((c.comision for c in comisiones), CERO),
        activas,
        faltan,
        a.opera,
        a.administra,
    )


def describir_rendicion(rend: RendicionColectorModel, col: ColectorModel) -> str:
    partes = [
        f"Rendición {nombre_colector(col)}",
        ETIQUETA_RAMO[Ramo(rend.ramo)],
        ETIQUETA_DESTINO[Destino(rend.destino)],
    ]
    if rend.detalle:
        partes.append(rend.detalle)
    return " · ".join(partes)[:300]


async def rendiciones_para_diario(
    session: AsyncSession, desde: date, hasta: date
) -> list[tuple[RendicionColectorModel, ColectorModel, Asiento]]:
    """Rendiciones vigentes del período que no pasan por el libro banco (efectivo y tarjetas),
    con su asiento propuesto. No controla permisos."""
    guardados = await _guardados(session)
    vinc = {k: CuentaContable(c.codigo, c.nombre, c.id) for k, c in guardados.items()}
    filas = (
        await session.execute(
            select(RendicionColectorModel, ColectorModel)
            .join(ColectorModel, ColectorModel.id == RendicionColectorModel.colector_id)
            .where(
                RendicionColectorModel.anulado.is_(False),
                RendicionColectorModel.movimiento_id.is_(None),
                RendicionColectorModel.fecha >= desde,
                RendicionColectorModel.fecha <= hasta,
            )
            .order_by(RendicionColectorModel.fecha, RendicionColectorModel.creado_en)
        )
    ).tuples()
    return [(r, c, _asiento(vinc, r, {})) for r, c in filas]


async def en_diario_rendiciones(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, AsientoModel]:
    if not ids:
        return {}
    return {
        a.rendicion_colector_id: a
        for a in (
            await session.execute(
                select(AsientoModel).where(
                    AsientoModel.rendicion_colector_id.in_(ids), AsientoModel.anulado.is_(False)
                )
            )
        ).scalars()
        if a.rendicion_colector_id is not None
    }
