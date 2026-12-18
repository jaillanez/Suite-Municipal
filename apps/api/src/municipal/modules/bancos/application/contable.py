"""Vínculos contables y asientos propuestos de una conciliación. Ver `domain/asientos.py`.

Quién: los vínculos los cargan Tesorería, Contaduría o un administrador; los asientos los ve quien
ve Bancos. Los asientos son una **propuesta**: Contaduría los pasa al libro diario desde
Contabilidad (ver `contabilidad/application/diario.py`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.servicio import (
    NoExiste,
    SinPermisoBancos,
    acceso,
    exigir_ve,
)
from municipal.modules.bancos.domain.asientos import (
    TIPOS_CON_CUENTA,
    Asiento,
    CuentaContable,
    Retencion,
    asiento_movimiento,
    asiento_recaudacion,
    clave_banco,
    clave_canal,
    clave_comision,
    clave_retencion,
    clave_tipo,
)
from municipal.modules.bancos.domain.colectores import (
    CLAVE_EFECTIVO,
    NOMBRE_EFECTIVO,
    Destino,
    asiento_rendicion,
)
from municipal.modules.bancos.domain.recaudacion import Acredita
from municipal.modules.bancos.domain.reglas import ETIQUETA_TIPO, BancoInvalido, Tipo
from municipal.modules.bancos.domain.tarjetas import (
    ClaseTarjeta,
    LiquidacionDeMovimiento,
    Ramo,
    aviso_acreditacion,
    clave_puente,
    clave_ramo,
    nombre_puente,
    nombre_ramo,
    puentes_de,
)
from municipal.modules.bancos.infrastructure.models import (
    CanalModel,
    ExtractoModel,
    LiquidacionTarjetaModel,
    MovimientoModel,
    ParteMovimientoModel,
    RendicionColectorModel,
    VinculoContableModel,
)
from municipal.modules.contabilidad.infrastructure.models import (
    CuentaModel as CuentaContableModel,
)
from municipal.modules.contabilidad.infrastructure.models import PartidaModel
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma
from municipal.modules.tesoreria.infrastructure.models import (
    CuentaModel,
    PagoModel,
    RetencionModel,
    TipoRetencionModel,
)
from municipal.shared.domain.tiempo import ahora_utc

GRUPO_BANCOS = "Cuentas bancarias"
GRUPO_TIPOS = "Movimientos del libro banco"
GRUPO_RETENCIONES = "Retenciones al pagar"
GRUPO_CANALES = "Canales de recaudación"
GRUPO_TARJETAS = "Tarjetas, colectores y ramos"


def nombre_banco(c: CuentaModel) -> str:
    return f"{c.banco} n.º {c.numero}"


GRUPO_PATRIMONIALES = "Cuentas patrimoniales"
GRUPO_RECURSOS = "Partidas de recursos"
GRUPO_GASTOS = "Partidas de gastos"


@dataclass(frozen=True, slots=True)
class OpcionContable:
    """Una cuenta que se puede vincular: patrimonial o partida presupuestaria.

    `id`: ``cuenta:<uuid>`` o ``partida:<código>``. `vigente`: se puede elegir hoy (imputable y
    activa); una que dejó de serlo se sigue mostrando en el vínculo que ya la tenía.
    """

    id: str
    grupo: str
    codigo: str
    nombre: str
    vigente: bool


def _de_cuenta(c: CuentaContableModel) -> OpcionContable:
    return OpcionContable(
        f"cuenta:{c.id}", GRUPO_PATRIMONIALES, c.codigo, c.nombre, c.imputable and c.activo
    )


def _de_partida(p: PartidaModel) -> OpcionContable:
    grupo = GRUPO_RECURSOS if p.tipo == "recurso" else GRUPO_GASTOS
    return OpcionContable(f"partida:{p.codigo}", grupo, p.codigo, p.descripcion, p.activo)


@dataclass(frozen=True, slots=True)
class FilaVinculo:
    clave: str
    grupo: str
    nombre: str
    cuenta: OpcionContable | None


@dataclass(frozen=True, slots=True)
class Vinculos:
    filas: list[FilaVinculo]
    cuentas: list[OpcionContable]  # vigentes, para elegir: patrimoniales, recursos y gastos
    puede_editar: bool


def _id_vinculo(v: VinculoContableModel) -> str:
    return (
        f"cuenta:{v.cuenta_contable_id}" if v.cuenta_contable_id else f"partida:{v.partida_codigo}"
    )


async def _guardados(session: AsyncSession) -> dict[str, OpcionContable]:
    filas = await session.execute(
        select(VinculoContableModel, CuentaContableModel, PartidaModel)
        .outerjoin(
            CuentaContableModel,
            CuentaContableModel.id == VinculoContableModel.cuenta_contable_id,
        )
        .outerjoin(PartidaModel, PartidaModel.codigo == VinculoContableModel.partida_codigo)
    )
    salida: dict[str, OpcionContable] = {}
    for v, cuenta, partida in filas.tuples():
        if cuenta is not None:
            salida[v.clave] = _de_cuenta(cuenta)
        elif partida is not None:
            salida[v.clave] = _de_partida(partida)
    return salida


async def _claves(session: AsyncSession) -> list[tuple[str, str, str]]:
    """(clave, grupo, nombre) de todo lo que se puede vincular, en el orden en que se muestra."""
    salida: list[tuple[str, str, str]] = []
    for c in (
        await session.execute(select(CuentaModel).order_by(CuentaModel.banco, CuentaModel.numero))
    ).scalars():
        nombre = nombre_banco(c) + ("" if c.activa else " (dada de baja)")
        salida.append((clave_banco(c.id), GRUPO_BANCOS, nombre))
    for t in TIPOS_CON_CUENTA:
        salida.append((clave_tipo(t), GRUPO_TIPOS, ETIQUETA_TIPO[t]))
    for r in (
        await session.execute(select(TipoRetencionModel).order_by(TipoRetencionModel.nombre))
    ).scalars():
        nombre = r.nombre + ("" if r.activa else " (dada de baja)")
        salida.append((clave_retencion(r.id), GRUPO_RETENCIONES, nombre))
    for canal in (
        await session.execute(select(CanalModel).order_by(CanalModel.orden, CanalModel.nombre))
    ).scalars():
        baja = "" if canal.activo else " (dado de baja)"
        salida.append((clave_canal(canal.id), GRUPO_CANALES, f"Recaudación {canal.nombre}{baja}"))
        salida.append((clave_comision(canal.id), GRUPO_CANALES, f"Comisión {canal.nombre}{baja}"))
    for clase in ClaseTarjeta:
        salida.append((clave_puente(clase), GRUPO_TARJETAS, nombre_puente(clase)))
    for ramo in Ramo:
        salida.append((clave_ramo(ramo), GRUPO_TARJETAS, nombre_ramo(ramo)))
    salida.append((CLAVE_EFECTIVO, GRUPO_TARJETAS, NOMBRE_EFECTIVO))
    return salida


async def _opciones(session: AsyncSession) -> list[OpcionContable]:
    cuentas = (
        await session.execute(
            select(CuentaContableModel)
            .where(CuentaContableModel.imputable, CuentaContableModel.activo)
            .order_by(CuentaContableModel.codigo)
        )
    ).scalars()
    partidas = (
        await session.execute(
            select(PartidaModel).where(PartidaModel.activo).order_by(PartidaModel.codigo)
        )
    ).scalars()
    return [_de_cuenta(c) for c in cuentas] + [_de_partida(p) for p in partidas]


async def vinculos(session: AsyncSession, alcance: Alcance) -> Vinculos:
    a = await exigir_ve(session, alcance)
    guardados = await _guardados(session)
    filas = [
        FilaVinculo(clave, grupo, nombre, guardados.get(clave))
        for clave, grupo, nombre in await _claves(session)
    ]
    return Vinculos(filas, await _opciones(session), a.vincula)


async def _opcion(session: AsyncSession, id_opcion: str) -> tuple[OpcionContable, str] | None:
    """La cuenta elegida y su campo (``cuenta`` o ``partida``); None si no existe."""
    tipo, _, valor = id_opcion.partition(":")
    if tipo == "cuenta":
        try:
            cuenta = await session.get(CuentaContableModel, uuid.UUID(valor))
        except ValueError:
            return None
        return (_de_cuenta(cuenta), tipo) if cuenta is not None else None
    if tipo == "partida":
        partida = await session.get(PartidaModel, valor)
        return (_de_partida(partida), tipo) if partida is not None else None
    return None


async def fijar_vinculos(
    session: AsyncSession, alcance: Alcance, cambios: dict[str, str | None]
) -> int:
    """Guarda los vínculos que cambiaron (None = quitar). Devuelve cuántos cambiaron.

    Cada valor es ``cuenta:<uuid>`` (cuenta patrimonial) o ``partida:<código>``.
    """
    a = await acceso(session, alcance)
    if not a.vincula:
        raise SinPermisoBancos(
            "Las cuentas contables las vinculan Tesorería, Contaduría o un administrador."
        )
    validas = {clave: nombre for clave, _grupo, nombre in await _claves(session)}
    desconocidas = [c for c in cambios if c not in validas]
    if desconocidas:
        raise BancoInvalido("Alguna fila ya no existe: actualizá la página y probá de nuevo.")
    actuales = {
        v.clave: v
        for v in (
            await session.execute(
                select(VinculoContableModel)
                .where(VinculoContableModel.clave.in_(list(cambios)))
                .with_for_update()
            )
        ).scalars()
    }
    elegidas: dict[str, tuple[OpcionContable, str]] = {}
    for clave, id_opcion in cambios.items():
        actual = actuales.get(clave)
        if id_opcion is None or (actual is not None and _id_vinculo(actual) == id_opcion):
            continue  # sin cambios: una cuenta que después se dio de baja no traba el resto
        if id_opcion not in elegidas:
            hallada = await _opcion(session, id_opcion)
            if hallada is None:
                raise NoExiste("La cuenta contable elegida no existe.")
            elegidas[id_opcion] = hallada
        opcion = elegidas[id_opcion][0]
        if not opcion.vigente:
            que = (
                "una cuenta imputable y activa"
                if opcion.id.startswith("cuenta:")
                else ("una partida activa")
            )
            raise BancoInvalido(
                f"{validas[clave]}: elegí {que} ({opcion.codigo} {opcion.nombre} no lo es)."
            )
    ahora = ahora_utc()
    firma = _firma(alcance.actor)
    cambiados = 0
    for clave, id_opcion in cambios.items():
        actual = actuales.get(clave)
        anterior = _id_vinculo(actual) if actual else None
        if anterior == id_opcion:
            continue
        if id_opcion is None:
            assert actual is not None
            await session.delete(actual)
        else:
            opcion, campo = elegidas[id_opcion]
            valor = opcion.id.partition(":")[2]
            if actual is None:
                actual = VinculoContableModel(clave=clave)
                session.add(actual)
            actual.cuenta_contable_id = uuid.UUID(valor) if campo == "cuenta" else None
            actual.partida_codigo = valor if campo == "partida" else None
            actual.actualizado_en = ahora
            actual.actualizado_por = firma
        _evento(
            session,
            alcance.actor,
            "bancos.vinculo_contable",
            "vinculo_contable",
            clave,
            {"que": validas[clave], "anterior": anterior, "cuenta": id_opcion},
        )
        cambiados += 1
    await session.commit()
    return cambiados


# --- Asientos propuestos -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AsientoMovimiento:
    movimiento: MovimientoModel
    asiento: Asiento


@dataclass(frozen=True, slots=True)
class Asientos:
    extracto: ExtractoModel
    asientos: list[AsientoMovimiento]
    sin_asiento: list[MovimientoModel]  # transferencias recibidas de otra cuenta del municipio
    faltan: list[str]  # vínculos que faltan, sin repetir


async def asientos(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> Asientos:
    """Un asiento por movimiento vigente del libro dentro del período de la conciliación."""
    await exigir_ve(session, alcance)
    ext = await session.get(ExtractoModel, id_extracto)
    if ext is None:
        raise NoExiste("La conciliación no existe.")
    p = await propuestas(session, ext.cuenta_id, ext.desde, ext.hasta)
    return Asientos(ext, p.asientos, p.sin_asiento, p.faltan)


@dataclass(frozen=True, slots=True)
class Propuestas:
    asientos: list[AsientoMovimiento]
    sin_asiento: list[MovimientoModel]
    faltan: list[str]


async def propuestas(
    session: AsyncSession, id_cuenta: uuid.UUID, desde: date, hasta: date
) -> Propuestas:
    """Asientos propuestos de los movimientos vigentes de una cuenta bancaria en un período.

    No controla permisos: lo hace quien la llama (Bancos o el libro diario).
    """
    guardados = await _guardados(session)
    vinc = {k: CuentaContable(c.codigo, c.nombre, c.id) for k, c in guardados.items()}
    bancos = {c.id: c for c in (await session.execute(select(CuentaModel))).scalars()}
    movs = list(
        (
            await session.execute(
                select(MovimientoModel)
                .where(
                    MovimientoModel.cuenta_id == id_cuenta,
                    MovimientoModel.fecha >= desde,
                    MovimientoModel.fecha <= hasta,
                    MovimientoModel.anulado.is_(False),
                )
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
            )
        ).scalars()
    )
    # Contrapartes de las transferencias y detalle de los pagos (bruto y retenciones).
    ids_par = [m.par_id for m in movs if m.par_id is not None]
    pares = (
        {
            m.id: m
            for m in (
                await session.execute(
                    select(MovimientoModel).where(MovimientoModel.id.in_(ids_par))
                )
            ).scalars()
        }
        if ids_par
        else {}
    )
    ids_pago = [m.pago_id for m in movs if m.pago_id is not None]
    pagos: dict[uuid.UUID, PagoModel] = {}
    retenciones: dict[uuid.UUID, list[Retencion]] = {}
    if ids_pago:
        pagos = {
            p.id: p
            for p in (
                await session.execute(select(PagoModel).where(PagoModel.id.in_(ids_pago)))
            ).scalars()
        }
        for r in (
            await session.execute(
                select(RetencionModel)
                .where(RetencionModel.pago_id.in_(ids_pago))
                .order_by(RetencionModel.tipo_nombre)
            )
        ).scalars():
            retenciones.setdefault(r.pago_id, []).append(
                Retencion(r.tipo_id, r.tipo_nombre, r.importe)
            )
    banco = bancos.get(id_cuenta)
    if banco is None:
        raise NoExiste("La cuenta bancaria no existe.")
    canales = {c.id: c for c in (await session.execute(select(CanalModel))).scalars()}
    liquidaciones = await _liquidaciones_de(
        session, [m.id for m in movs if m.tipo == Tipo.RECAUDACION.value]
    )
    rendiciones = await _rendiciones_de(
        session, [m.id for m in movs if m.tipo == Tipo.COLECTOR.value]
    )
    # Los créditos confirmados en un parte de Tesorería llevan el asiento del parte.
    en_parte = (
        set(
            (
                await session.execute(
                    select(ParteMovimientoModel.movimiento_id).where(
                        ParteMovimientoModel.movimiento_id.in_([m.id for m in movs])
                    )
                )
            ).scalars()
        )
        if movs
        else set()
    )
    salida: list[AsientoMovimiento] = []
    sin_asiento: list[MovimientoModel] = []
    asiento: Asiento | None
    faltan: list[str] = []
    for m in movs:
        if m.id in en_parte:
            sin_asiento.append(m)
            continue
        tipo = Tipo(m.tipo)
        otro = None
        if m.par_id is not None and m.par_id in pares:
            b = bancos.get(pares[m.par_id].cuenta_id)
            if b is not None:
                otro = (b.id, nombre_banco(b))
        pago = pagos.get(m.pago_id) if m.pago_id else None
        if tipo == Tipo.COLECTOR:
            rendicion = rendiciones.get(m.id)
            if rendicion is None:
                asiento = Asiento(
                    [], aviso="El movimiento no tiene la rendición del colector: revisalo."
                )
            else:
                asiento = asiento_rendicion(
                    vinc,
                    destino=Destino.BANCO,
                    ramo=Ramo(rendicion.ramo),
                    importe=m.importe,
                    banco=(clave_banco(banco.id), nombre_banco(banco)),
                )
        elif tipo in (Tipo.RECAUDACION, Tipo.COMISION_RECAUDACION):
            canal = canales.get(m.canal_id) if m.canal_id else None
            liqs = liquidaciones.get(m.id, [])
            asiento = asiento_recaudacion(
                vinc,
                tipo=tipo,
                importe=m.importe,
                banco=(banco.id, nombre_banco(banco)),
                canal=(canal.id, canal.nombre) if canal else None,
                bruto=m.bruto,
                acredita_neto=canal is not None and canal.acredita == Acredita.NETO.value,
                puentes=puentes_de(liqs) if liqs else None,
                aviso_puentes=aviso_acreditacion(m.importe, liqs) if liqs else "",
            )
        else:
            asiento = asiento_movimiento(
                vinc,
                tipo=tipo,
                importe=m.importe,
                banco=(banco.id, nombre_banco(banco)),
                etiqueta_tipo=ETIQUETA_TIPO[tipo],
                otro_banco=otro,
                bruto=pago.importe if pago else None,
                retenciones=retenciones.get(pago.id, []) if pago else None,
            )
        if asiento is None:
            sin_asiento.append(m)
            continue
        for f in asiento.faltan:
            if f not in faltan:
                faltan.append(f)
        salida.append(AsientoMovimiento(m, asiento))
    return Propuestas(salida, sin_asiento, faltan)


async def _liquidaciones_de(
    session: AsyncSession, ids_movimiento: list[uuid.UUID]
) -> dict[uuid.UUID, list[LiquidacionDeMovimiento]]:
    """Liquidaciones de tarjeta vinculadas a cada acreditación (ver `tarjetas.py`)."""
    if not ids_movimiento:
        return {}
    salida: dict[uuid.UUID, list[LiquidacionDeMovimiento]] = {}
    for x in (
        await session.execute(
            select(LiquidacionTarjetaModel).where(
                LiquidacionTarjetaModel.movimiento_id.in_(ids_movimiento)
            )
        )
    ).scalars():
        if x.movimiento_id is not None:
            salida.setdefault(x.movimiento_id, []).append(
                LiquidacionDeMovimiento(ClaseTarjeta(x.clase), x.bruto, x.neto)
            )
    return salida


async def _rendiciones_de(
    session: AsyncSession, ids_movimiento: list[uuid.UUID]
) -> dict[uuid.UUID, RendicionColectorModel]:
    """La rendición de colector de cada movimiento «Recaudación de colector»."""
    if not ids_movimiento:
        return {}
    return {
        r.movimiento_id: r
        for r in (
            await session.execute(
                select(RendicionColectorModel).where(
                    RendicionColectorModel.movimiento_id.in_(ids_movimiento)
                )
            )
        ).scalars()
        if r.movimiento_id is not None
    }
