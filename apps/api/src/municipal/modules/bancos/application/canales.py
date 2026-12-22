"""Canales de recaudación, bruto de la liquidación y listado mensual de comisiones.

Ver `domain/recaudacion.py`. Quién: los canales los configuran Tesorería o un administrador (como
la tolerancia); el bruto lo carga la oficina de Tesorería; el listado de comisiones lo ve quien
ve Bancos.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    SinPermisoBancos,
    acceso,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.recaudacion import (
    Acredita,
    Canal,
    Clase,
    RenglonBanco,
    clasificar,
    leer_acredita,
    leer_bruto,
    leer_frases,
    unir_frases,
    validar_nombre,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido, Tipo
from municipal.modules.bancos.infrastructure.models import (
    CanalModel,
    ExtractoModel,
    GrupoModel,
    LiquidacionTarjetaModel,
    MovimientoModel,
    RenglonModel,
)
from municipal.modules.contabilidad.infrastructure.models import AsientoModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.tiempo import ahora_utc


def a_dominio(c: CanalModel) -> Canal:
    return Canal(
        id=c.id,
        nombre=c.nombre,
        frases_credito=leer_frases(c.frases_credito, obligatorio=False),
        frases_comision=leer_frases(c.frases_comision, obligatorio=False),
        acredita=Acredita(c.acredita),
        frases_libro=leer_frases(c.frases_libro, obligatorio=False),
    )


async def todos(session: AsyncSession) -> list[CanalModel]:
    return list(
        (
            await session.execute(select(CanalModel).order_by(CanalModel.orden, CanalModel.nombre))
        ).scalars()
    )


async def activos(session: AsyncSession) -> list[Canal]:
    return [a_dominio(c) for c in await todos(session) if c.activo]


async def canal_activo(session: AsyncSession, id_canal: str | None) -> CanalModel:
    try:
        c = await session.get(CanalModel, uuid.UUID((id_canal or "").strip()))
    except ValueError:
        c = None
    if c is None:
        raise BancoInvalido("Elegí el canal de recaudación.")
    if not c.activo:
        raise BancoInvalido(f"El canal «{c.nombre}» está dado de baja.")
    return c


@dataclass(frozen=True, slots=True)
class Canales:
    canales: list[CanalModel]
    puede_editar: bool


async def listar(session: AsyncSession, alcance: Alcance) -> Canales:
    a = await exigir_ve(session, alcance)
    return Canales(await todos(session), a.administra)


async def guardar(
    session: AsyncSession,
    alcance: Alcance,
    id_canal: uuid.UUID | None,
    *,
    nombre: str,
    frases_credito: str,
    frases_comision: str,
    acredita: str,
    activo: bool,
    frases_libro: str | None = None,
) -> CanalModel:
    """Alta (sin id) o cambio de un canal. Los canales no se borran: se dan de baja."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos(
            "Los canales de recaudación los configuran Tesorería o un administrador."
        )
    limpio = validar_nombre(nombre)
    credito = leer_frases(frases_credito, obligatorio=True)
    comision = leer_frases(frases_comision, obligatorio=False)
    del_libro = leer_frases(frases_libro, obligatorio=False) if frases_libro is not None else None
    modo = leer_acredita(acredita)
    mismo_nombre = select(CanalModel.id).where(func.lower(CanalModel.nombre) == limpio.lower())
    if id_canal is not None:
        mismo_nombre = mismo_nombre.where(CanalModel.id != id_canal)
    repetido = await session.scalar(mismo_nombre)
    if repetido is not None:
        raise BancoInvalido(f"Ya hay un canal que se llama «{limpio}».")
    ahora = ahora_utc()
    firma = _firma(alcance.actor)
    if id_canal is None:
        ultimo = await session.scalar(select(func.max(CanalModel.orden)))
        c = CanalModel(id=uuid.uuid4(), orden=(ultimo or 0) + 1)
        session.add(c)
        anterior = None
    else:
        encontrado = await session.get(CanalModel, id_canal, with_for_update=True)
        if encontrado is None:
            raise NoExiste("El canal no existe.")
        c = encontrado
        anterior = {
            "nombre": c.nombre,
            "frases_credito": c.frases_credito,
            "frases_comision": c.frases_comision,
            "frases_libro": c.frases_libro,
            "acredita": c.acredita,
            "activo": c.activo,
        }
    c.nombre = limpio
    c.frases_credito = unir_frases(credito)
    c.frases_comision = unir_frases(comision)
    if del_libro is not None:
        c.frases_libro = unir_frases(del_libro)
    elif id_canal is None:
        c.frases_libro = ""
    c.acredita = modo.value
    c.activo = bool(activo)
    c.actualizado_en = ahora
    c.actualizado_por = firma
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.canal",
        "canal",
        str(c.id),
        {
            "anterior": anterior,
            "nombre": c.nombre,
            "frases_credito": c.frases_credito,
            "frases_comision": c.frases_comision,
            "frases_libro": c.frases_libro,
            "acredita": c.acredita,
            "activo": c.activo,
        },
    )
    await session.commit()
    return c


async def fijar_bruto(
    session: AsyncSession, alcance: Alcance, id_movimiento: uuid.UUID, bruto: str | None
) -> MovimientoModel:
    """Carga (o corrige, o borra) el bruto de la liquidación de una recaudación.

    No se cambia si el movimiento está anulado o si su asiento ya pasó al libro diario.
    """
    await exigir_opera(session, alcance)
    mov = await session.get(MovimientoModel, id_movimiento, with_for_update=True)
    if mov is None:
        raise NoExiste("El movimiento no existe.")
    if mov.tipo != Tipo.RECAUDACION.value:
        raise BancoInvalido("El bruto se carga solo en la recaudación por canal.")
    if mov.anulado:
        raise BancoInvalido("El movimiento está anulado.")
    en_diario = await session.scalar(
        select(AsientoModel.numero).where(
            AsientoModel.movimiento_id == mov.id, AsientoModel.anulado.is_(False)
        )
    )
    if en_diario is not None:
        raise BancoInvalido(
            f"El asiento de este movimiento ya está en el libro diario (n.º {en_diario}): "
            "para cambiar el bruto, Contaduría tiene que anularlo primero."
        )
    con_liquidaciones = await session.scalar(
        select(func.count()).where(LiquidacionTarjetaModel.movimiento_id == mov.id)
    )
    if con_liquidaciones:
        raise BancoInvalido(
            "Esta acreditación tiene liquidaciones de tarjeta vinculadas: el bruto sale de ellas "
            "(Tesorería → Tarjetas)."
        )
    nuevo = leer_bruto(bruto, mov.importe)
    anterior = mov.bruto
    mov.bruto = nuevo
    _evento(
        session,
        alcance.actor,
        "bancos.movimiento.bruto",
        "movimiento",
        str(mov.id),
        {
            "anterior": str(anterior) if anterior is not None else None,
            "bruto": str(nuevo) if nuevo is not None else None,
        },
    )
    await session.commit()
    return mov


# --- Comisiones del mes ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaComision:
    fecha: date
    banco: str
    concepto: str
    comprobante: str
    importe: Decimal
    como: str  # «debitada por el banco» o «descontada de lo acreditado»
    movimiento_id: uuid.UUID  # o el renglón del extracto, si no tiene movimiento propio


@dataclass(frozen=True, slots=True)
class ComisionCanal:
    canal: str
    total: Decimal
    filas: list[FilaComision]


@dataclass(frozen=True, slots=True)
class Comisiones:
    desde: date
    hasta: date
    canales: list[ComisionCanal]
    total: Decimal
    sin_bruto: int  # recaudaciones de canales que acreditan el neto sin el bruto cargado


def _mes(anio: int, mes: int) -> tuple[date, date]:
    if not 1 <= mes <= 12 or not 2000 <= anio <= 2100:
        raise BancoInvalido("Elegí un mes válido.")
    desde = date(anio, mes, 1)
    hasta = date(anio + (mes == 12), mes % 12 + 1, 1)
    return desde, date.fromordinal(hasta.toordinal() - 1)


async def _debitos_por_total(
    session: AsyncSession, desde: date, hasta: date
) -> list[tuple[RenglonModel, Canal, CuentaModel]]:
    """Comisiones del banco conciliadas por el total del mes: no tienen un movimiento propio en
    el libro, así que salen del extracto."""
    grupos = set(
        await session.scalars(
            select(GrupoModel.id)
            .join(RenglonModel, RenglonModel.grupo_id == GrupoModel.id)
            .where(
                GrupoModel.canal_id.is_(None),
                GrupoModel.diferencia.is_not(None),
                RenglonModel.fecha >= desde,
                RenglonModel.fecha <= hasta,
            )
        )
    )
    if not grupos:
        return []
    # El IVA se reconoce por los renglones vecinos: hace falta el extracto entero.
    filas = (
        await session.execute(
            select(RenglonModel, CuentaModel)
            .join(ExtractoModel, ExtractoModel.id == RenglonModel.extracto_id)
            .join(CuentaModel, CuentaModel.id == ExtractoModel.cuenta_id)
            .where(
                RenglonModel.extracto_id.in_(
                    select(GrupoModel.extracto_id).where(GrupoModel.id.in_(grupos))
                )
            )
            .order_by(RenglonModel.extracto_id, RenglonModel.fecha, RenglonModel.orden)
        )
    ).tuples()
    por_extracto: dict[uuid.UUID, list[tuple[RenglonModel, CuentaModel]]] = {}
    for r, cuenta in filas:
        por_extracto.setdefault(r.extracto_id, []).append((r, cuenta))
    canales = await activos(session)
    salida = []
    for del_extracto in por_extracto.values():
        clases = clasificar(
            [
                RenglonBanco(r.id, r.fecha, r.concepto, r.importe, r.comprobante)
                for r, _ in del_extracto
            ],
            canales,
        )
        for r, cuenta in del_extracto:
            h = clases.get(r.id)
            if (
                r.grupo_id in grupos
                and h is not None
                and h.clase == Clase.COMISION
                and desde <= r.fecha <= hasta
            ):
                salida.append((r, h.canal, cuenta))
    return salida


async def comisiones(session: AsyncSession, alcance: Alcance, anio: int, mes: int) -> Comisiones:
    """Comisiones de todos los canales en el mes, para armar el expediente de gasto.

    Suma lo que el banco debitó como comisión (e IVA) y lo que descontó de lo acreditado (bruto
    menos neto). Movimientos vigentes, de todas las cuentas bancarias. Si las comisiones están
    conciliadas por el total del mes (libro del sistema anterior), se listan los débitos del
    extracto.
    """
    await exigir_ve(session, alcance)
    desde, hasta = _mes(anio, mes)
    filas = (
        await session.execute(
            select(MovimientoModel, CanalModel, CuentaModel)
            .join(CanalModel, CanalModel.id == MovimientoModel.canal_id)
            .join(CuentaModel, CuentaModel.id == MovimientoModel.cuenta_id)
            .where(
                MovimientoModel.anulado.is_(False),
                MovimientoModel.fecha >= desde,
                MovimientoModel.fecha <= hasta,
            )
            .order_by(CanalModel.orden, MovimientoModel.fecha, MovimientoModel.creado_en)
        )
    ).tuples()
    por_canal: dict[uuid.UUID, tuple[str, list[FilaComision]]] = {}
    sin_bruto = 0
    for m, c, cuenta in filas:
        banco = f"{cuenta.banco} n.º {cuenta.numero}"
        if m.tipo == Tipo.COMISION_RECAUDACION.value:
            importe, como = m.importe, "Debitada por el banco"
        elif m.bruto is not None and m.bruto > m.importe:
            importe, como = m.bruto - m.importe, "Descontada de lo acreditado"
        else:
            if m.bruto is None and c.acredita == Acredita.NETO.value:
                sin_bruto += 1
            continue
        por_canal.setdefault(c.id, (c.nombre, []))[1].append(
            FilaComision(m.fecha, banco, m.concepto, m.comprobante, importe, como, m.id)
        )
    for r, canal, cuenta in await _debitos_por_total(session, desde, hasta):
        assert isinstance(canal.id, uuid.UUID)
        por_canal.setdefault(canal.id, (canal.nombre, []))[1].append(
            FilaComision(
                r.fecha,
                f"{cuenta.banco} n.º {cuenta.numero}",
                r.concepto,
                r.comprobante,
                -r.importe,
                "Debitada por el banco",
                r.id,
            )
        )
    canales = [
        ComisionCanal(nombre, sum((f.importe for f in lista), CERO), lista)
        for nombre, lista in por_canal.values()
    ]
    return Comisiones(desde, hasta, canales, sum((c.total for c in canales), CERO), sin_bruto)
