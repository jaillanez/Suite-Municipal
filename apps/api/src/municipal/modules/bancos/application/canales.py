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

from municipal.modules.bancos.application.comision_lotes import (
    ComisionLote,
    comisiones_por_lote,
)
from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    SinPermisoBancos,
    acceso,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.bancos.domain.comision_lotes import leer_tasas, unir_tasas
from municipal.modules.bancos.domain.libro_anterior import es_comision_bancaria
from municipal.modules.bancos.domain.recaudacion import (
    Acredita,
    Canal,
    Clase,
    RenglonBanco,
    canal_del_libro,
    clasificar,
    coincide_comision,
    comision_esperada,
    leer_acredita,
    leer_bruto,
    leer_frases,
    leer_porcentaje,
    unir_frases,
    validar_nombre,
)
from municipal.modules.bancos.domain.reglas import BancoInvalido, Origen, Sentido, Tipo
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
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc


def a_dominio(c: CanalModel) -> Canal:
    return Canal(
        id=c.id,
        nombre=c.nombre,
        frases_credito=leer_frases(c.frases_credito, obligatorio=False),
        frases_comision=leer_frases(c.frases_comision, obligatorio=False),
        acredita=Acredita(c.acredita),
        frases_libro=leer_frases(c.frases_libro, obligatorio=False),
        porcentaje=c.porcentaje,
        tasas_comision=leer_tasas(c.tasas_comision, Acredita(c.acredita)),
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
    porcentaje: str | None = None,
    tasas_comision: str | None = None,
) -> CanalModel:
    """Alta (sin id) o cambio de un canal. Los canales no se borran: se dan de baja.

    ``frases_libro``, ``porcentaje`` y ``tasas_comision`` en None no se cambian; los porcentajes
    vacíos se borran."""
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
    descuento = leer_porcentaje(porcentaje, modo)
    tasas = unir_tasas(leer_tasas(tasas_comision, modo))
    if tasas and not comision:
        raise BancoInvalido(
            "Para controlar la comisión, escribí también cómo figura en el extracto."
        )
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
            "porcentaje": str(c.porcentaje) if c.porcentaje is not None else None,
            "tasas_comision": c.tasas_comision,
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
    if porcentaje is not None or modo != Acredita.NETO:
        c.porcentaje = descuento
    if tasas_comision is not None or modo != Acredita.BRUTO or not comision:
        c.tasas_comision = tasas
    elif id_canal is None:
        c.tasas_comision = ""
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
            "porcentaje": str(c.porcentaje) if c.porcentaje is not None else None,
            "tasas_comision": c.tasas_comision,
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
    lote: ComisionLote | None = None  # de qué depósito es, si el canal tiene porcentajes


@dataclass(frozen=True, slots=True)
class ComisionCanal:
    canal: str
    total: Decimal
    filas: list[FilaComision]


@dataclass(frozen=True, slots=True)
class ControlCanal:
    """La comisión de una empresa en el mes: lo que tendría que dar según su porcentaje, lo que
    se registró al conciliar y lo que cargó el sistema anterior, si se reconoce por el importe."""

    canal: str
    porcentaje: Decimal | None
    cobrado: Decimal  # lo que dice el libro del mes para esa empresa
    esperada: Decimal | None
    registrada: Decimal
    cargada: Decimal | None


@dataclass(frozen=True, slots=True)
class ComisionCargada:
    """Una «Comisiones Bancarias» del libro del sistema anterior."""

    fecha: date
    banco: str
    importe: Decimal
    canal: str  # la empresa cuyo total coincide; vacío si no se reconoce


@dataclass(frozen=True, slots=True)
class Comisiones:
    desde: date
    hasta: date
    canales: list[ComisionCanal]
    total: Decimal
    sin_bruto: int  # recaudaciones de canales que acreditan el neto sin el bruto cargado
    # Conciliaciones de empresas que descuentan, con diferencia no registrada como comisión.
    sin_registrar: int
    control: list[ControlCanal]
    cargadas: list[ComisionCargada]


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
                GrupoModel.especie.is_(None),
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


async def _lotes_del_mes(
    session: AsyncSession, desde: date, hasta: date
) -> tuple[dict[uuid.UUID, ComisionLote], dict[uuid.UUID, ComisionLote]]:
    """De qué depósito es cada comisión debitada en el mes: por renglón y por grupo conciliado
    (para las que tienen su movimiento en el libro)."""
    canales = await activos(session)
    if not any(c.tasas_comision for c in canales):
        return {}, {}
    por_extracto: dict[uuid.UUID, list[RenglonModel]] = {}
    for r in await session.scalars(
        select(RenglonModel)
        .where(RenglonModel.fecha >= desde, RenglonModel.fecha <= hasta)
        .order_by(RenglonModel.extracto_id, RenglonModel.fecha, RenglonModel.orden)
    ):
        por_extracto.setdefault(r.extracto_id, []).append(r)
    por_renglon: dict[uuid.UUID, ComisionLote] = {}
    por_grupo: dict[uuid.UUID, ComisionLote] = {}
    for rs in por_extracto.values():
        clases = clasificar(
            [RenglonBanco(r.id, r.fecha, r.concepto, r.importe, r.comprobante) for r in rs],
            canales,
        )
        grupos = {r.id: r.grupo_id for r in rs}
        for x in comisiones_por_lote(rs, clases):
            por_renglon[x.comision_id] = x
            grupo = grupos[x.comision_id]
            if grupo is not None:
                por_grupo[grupo] = x
    return por_renglon, por_grupo


async def _descontadas(
    session: AsyncSession, desde: date, hasta: date
) -> tuple[list[tuple[CanalModel, FilaComision]], int]:
    """Las comisiones registradas al conciliar cobros por canal, en el mes del cobro en el libro.
    Además, cuántas conciliaciones del mes tienen una diferencia sin registrar como comisión."""
    filas = (
        await session.execute(
            select(GrupoModel, CanalModel, CuentaModel)
            .join(CanalModel, CanalModel.id == GrupoModel.canal_id)
            .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
            .join(CuentaModel, CuentaModel.id == ExtractoModel.cuenta_id)
            .where(
                CanalModel.acredita == Acredita.NETO.value,
                GrupoModel.diferencia > 0,
                GrupoModel.revision.is_(None),
                GrupoModel.especie.is_(None),
                select(func.max(MovimientoModel.fecha))
                .where(MovimientoModel.grupo_id == GrupoModel.id)
                .scalar_subquery()
                .between(desde, hasta),
            )
        )
    ).tuples()
    grupos = {g.id: (g, c, cuenta) for g, c, cuenta in filas}
    if not grupos:
        return [], 0
    renglones: dict[uuid.UUID, list[RenglonModel]] = {}
    for r in await session.scalars(
        select(RenglonModel)
        .where(RenglonModel.grupo_id.in_(grupos))
        .order_by(RenglonModel.fecha, RenglonModel.orden)
    ):
        assert r.grupo_id is not None
        renglones.setdefault(r.grupo_id, []).append(r)
    movimientos: dict[uuid.UUID, list[MovimientoModel]] = {}
    for m in await session.scalars(
        select(MovimientoModel).where(MovimientoModel.grupo_id.in_(grupos))
    ):
        assert m.grupo_id is not None
        movimientos.setdefault(m.grupo_id, []).append(m)
    salida = []
    sin_registrar = 0
    for id_grupo, (g, c, cuenta) in grupos.items():
        rs, ms = renglones.get(id_grupo, []), movimientos.get(id_grupo, [])
        if not g.es_comision:
            sin_registrar += g.revisado_en_id is None
            continue
        if not rs or not ms or g.diferencia is None:
            continue
        cobrado = sum((m.importe for m in ms), CERO)
        acreditado = sum((r.importe for r in rs), CERO)
        salida.append(
            (
                c,
                FilaComision(
                    max(m.fecha for m in ms),
                    f"{cuenta.banco} n.º {cuenta.numero}",
                    f"Cobrado {formatear_pesos(cobrado)}, acreditado {formatear_pesos(acreditado)}",
                    rs[0].comprobante if len(rs) == 1 else "",
                    g.diferencia,
                    "Descontada de lo acreditado",
                    rs[0].id,
                ),
            )
        )
    salida.sort(key=lambda x: (x[0].orden, x[1].fecha))
    return salida, sin_registrar


async def _control(
    session: AsyncSession, desde: date, hasta: date, registradas: dict[uuid.UUID, Decimal]
) -> tuple[list[ControlCanal], list[ComisionCargada]]:
    """Compara, por empresa, con lo que cargó el sistema anterior. Es solo un control: no agrega
    movimientos, porque ese libro ya trae las comisiones."""
    importados = list(
        (
            await session.execute(
                select(MovimientoModel, CuentaModel)
                .join(CuentaModel, CuentaModel.id == MovimientoModel.cuenta_id)
                .where(
                    MovimientoModel.anulado.is_(False),
                    MovimientoModel.origen == Origen.IMPORTADO.value,
                    MovimientoModel.fecha >= desde,
                    MovimientoModel.fecha <= hasta,
                )
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
            )
        ).tuples()
    )
    if not importados:
        return [], []
    netos = [c for c in await activos(session) if c.acredita == Acredita.NETO]
    cobros: dict[object, list[Decimal]] = {}
    for m, _ in importados:
        if m.sentido == Sentido.INGRESO.value and (c := canal_del_libro(m.concepto, netos)):
            cobros.setdefault(c.id, []).append(m.importe)
    cargadas = [
        (m, cuenta)
        for m, cuenta in importados
        if m.sentido == Sentido.EGRESO.value and es_comision_bancaria(m.concepto)
    ]
    control = []
    reconocidas: dict[uuid.UUID, str] = {}
    for c in netos:
        assert isinstance(c.id, uuid.UUID)
        cobrado = sum(cobros.get(c.id, []), CERO)
        registrada = registradas.get(c.id, CERO)
        if cobrado == 0 and registrada == 0:
            continue
        esperada = hallada = None
        if c.porcentaje is not None:
            esperada = sum((comision_esperada(x, c.porcentaje) for x in cobros.get(c.id, [])), CERO)
            iguales = [
                m
                for m, _ in cargadas
                if m.id not in reconocidas and coincide_comision(cobrado, m.importe, c.porcentaje)
            ]
            if len(iguales) == 1:
                hallada = iguales[0].importe
                reconocidas[iguales[0].id] = c.nombre
        control.append(ControlCanal(c.nombre, c.porcentaje, cobrado, esperada, registrada, hallada))
    return control, [
        ComisionCargada(
            m.fecha,
            f"{cuenta.banco} n.º {cuenta.numero}",
            m.importe,
            reconocidas.get(m.id, ""),
        )
        for m, cuenta in cargadas
    ]


async def comisiones(session: AsyncSession, alcance: Alcance, anio: int, mes: int) -> Comisiones:
    """Comisiones de todos los canales en el mes, para armar el expediente de gasto.

    Suma lo que el banco debitó como comisión (e IVA) y lo que la empresa descontó de lo
    acreditado: bruto menos neto, o la diferencia registrada como comisión al conciliar.
    Movimientos vigentes, de todas las cuentas bancarias. Si las comisiones están conciliadas por
    el total del mes (libro del sistema anterior), se listan los débitos del extracto.
    """
    await exigir_ve(session, alcance)
    desde, hasta = _mes(anio, mes)
    filas = (
        await session.execute(
            select(MovimientoModel, CanalModel, CuentaModel)
            .join(CanalModel, CanalModel.id == MovimientoModel.canal_id)
            .join(CuentaModel, CuentaModel.id == MovimientoModel.cuenta_id)
            .outerjoin(GrupoModel, GrupoModel.id == MovimientoModel.grupo_id)
            .where(
                # Las comisiones pasadas al libro desde «Diferencias» ya están como descontadas.
                GrupoModel.revision.is_(None),
                MovimientoModel.anulado.is_(False),
                MovimientoModel.fecha >= desde,
                MovimientoModel.fecha <= hasta,
            )
            .order_by(CanalModel.orden, MovimientoModel.fecha, MovimientoModel.creado_en)
        )
    ).tuples()
    lote_de, lote_del_grupo = await _lotes_del_mes(session, desde, hasta)
    por_canal: dict[uuid.UUID, tuple[str, list[FilaComision]]] = {}
    sin_bruto = 0
    for m, c, cuenta in filas:
        banco = f"{cuenta.banco} n.º {cuenta.numero}"
        lote = None
        if m.tipo == Tipo.COMISION_RECAUDACION.value:
            importe, como = m.importe, "Debitada por el banco"
            lote = lote_del_grupo.get(m.grupo_id) if m.grupo_id else None
            if lote is not None and lote.importe != m.importe:
                lote = None  # el grupo junta varias
        elif m.bruto is not None and m.bruto > m.importe:
            importe, como = m.bruto - m.importe, "Descontada de lo acreditado"
        else:
            if m.bruto is None and c.acredita == Acredita.NETO.value:
                sin_bruto += 1
            continue
        por_canal.setdefault(c.id, (c.nombre, []))[1].append(
            FilaComision(m.fecha, banco, m.concepto, m.comprobante, importe, como, m.id, lote)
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
                lote_de.get(r.id),
            )
        )
    descontadas, sin_registrar = await _descontadas(session, desde, hasta)
    registradas: dict[uuid.UUID, Decimal] = {}
    for c, fila in descontadas:
        por_canal.setdefault(c.id, (c.nombre, []))[1].append(fila)
        registradas[c.id] = registradas.get(c.id, CERO) + fila.importe
    control, cargadas = await _control(session, desde, hasta, registradas)
    canales = [
        ComisionCanal(nombre, sum((f.importe for f in lista), CERO), lista)
        for nombre, lista in por_canal.values()
    ]
    return Comisiones(
        desde,
        hasta,
        canales,
        sum((x.total for x in canales), CERO),
        sin_bruto,
        sin_registrar,
        control,
        cargadas,
    )
