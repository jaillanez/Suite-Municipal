"""Vínculos contables y asientos propuestos de una conciliación. Ver `domain/asientos.py`.

Quién: los vínculos los cargan Tesorería, Contaduría o un administrador; los asientos los ve quien
ve Bancos. Los asientos son una **propuesta**: todavía no hay libro diario donde asentarlos.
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
    clave_banco,
    clave_retencion,
    clave_tipo,
)
from municipal.modules.bancos.domain.reglas import ETIQUETA_TIPO, BancoInvalido, Tipo
from municipal.modules.bancos.infrastructure.models import (
    ExtractoModel,
    MovimientoModel,
    VinculoContableModel,
)
from municipal.modules.contabilidad.infrastructure.models import (
    CuentaModel as CuentaContableModel,
)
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


def nombre_banco(c: CuentaModel) -> str:
    return f"{c.banco} n.º {c.numero}"


@dataclass(frozen=True, slots=True)
class FilaVinculo:
    clave: str
    grupo: str
    nombre: str
    cuenta: CuentaContableModel | None


@dataclass(frozen=True, slots=True)
class Vinculos:
    filas: list[FilaVinculo]
    cuentas: list[CuentaContableModel]  # imputables y activas, para elegir
    puede_editar: bool


async def _guardados(session: AsyncSession) -> dict[str, CuentaContableModel]:
    filas = await session.execute(
        select(VinculoContableModel.clave, CuentaContableModel).join(
            CuentaContableModel,
            CuentaContableModel.id == VinculoContableModel.cuenta_contable_id,
        )
    )
    return {clave: cuenta for clave, cuenta in filas.tuples()}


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
    return salida


async def vinculos(session: AsyncSession, alcance: Alcance) -> Vinculos:
    a = await exigir_ve(session, alcance)
    guardados = await _guardados(session)
    cuentas = list(
        (
            await session.execute(
                select(CuentaContableModel)
                .where(CuentaContableModel.imputable, CuentaContableModel.activo)
                .order_by(CuentaContableModel.codigo)
            )
        ).scalars()
    )
    filas = [
        FilaVinculo(clave, grupo, nombre, guardados.get(clave))
        for clave, grupo, nombre in await _claves(session)
    ]
    return Vinculos(filas, cuentas, a.vincula)


async def fijar_vinculos(
    session: AsyncSession, alcance: Alcance, cambios: dict[str, uuid.UUID | None]
) -> int:
    """Guarda los vínculos que cambiaron (None = quitar). Devuelve cuántos cambiaron."""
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
    elegidas: dict[uuid.UUID, CuentaContableModel] = {}
    ids = {i for i in cambios.values() if i is not None}
    if ids:
        elegidas = {
            c.id: c
            for c in (
                await session.execute(
                    select(CuentaContableModel).where(CuentaContableModel.id.in_(ids))
                )
            ).scalars()
        }
    for clave, id_cuenta in cambios.items():
        actual = actuales.get(clave)
        if id_cuenta is None or (actual is not None and actual.cuenta_contable_id == id_cuenta):
            continue  # sin cambios: una cuenta que después se dio de baja no traba el resto
        cuenta = elegidas.get(id_cuenta)
        if cuenta is None:
            raise NoExiste("La cuenta contable elegida no existe.")
        if not cuenta.imputable or not cuenta.activo:
            raise BancoInvalido(
                f"{validas[clave]}: elegí una cuenta imputable y activa "
                f"({cuenta.codigo} {cuenta.nombre} no lo es)."
            )
    ahora = ahora_utc()
    firma = _firma(alcance.actor)
    cambiados = 0
    for clave, id_cuenta in cambios.items():
        actual = actuales.get(clave)
        anterior = actual.cuenta_contable_id if actual else None
        if anterior == id_cuenta:
            continue
        if id_cuenta is None:
            assert actual is not None
            await session.delete(actual)
        elif actual is None:
            session.add(
                VinculoContableModel(
                    clave=clave,
                    cuenta_contable_id=id_cuenta,
                    actualizado_en=ahora,
                    actualizado_por=firma,
                )
            )
        else:
            actual.cuenta_contable_id = id_cuenta
            actual.actualizado_en = ahora
            actual.actualizado_por = firma
        _evento(
            session,
            alcance.actor,
            "bancos.vinculo_contable",
            "vinculo_contable",
            clave,
            {
                "que": validas[clave],
                "anterior": str(anterior) if anterior else None,
                "cuenta_contable_id": str(id_cuenta) if id_cuenta else None,
            },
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
    return await _asientos_periodo(session, ext, ext.cuenta_id, ext.desde, ext.hasta)


async def _asientos_periodo(
    session: AsyncSession, ext: ExtractoModel, id_cuenta: uuid.UUID, desde: date, hasta: date
) -> Asientos:
    guardados = await _guardados(session)
    vinc = {k: CuentaContable(c.codigo, c.nombre) for k, c in guardados.items()}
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
    banco = bancos[id_cuenta]
    salida: list[AsientoMovimiento] = []
    sin_asiento: list[MovimientoModel] = []
    faltan: list[str] = []
    for m in movs:
        tipo = Tipo(m.tipo)
        otro = None
        if m.par_id is not None and m.par_id in pares:
            b = bancos.get(pares[m.par_id].cuenta_id)
            if b is not None:
                otro = (b.id, nombre_banco(b))
        pago = pagos.get(m.pago_id) if m.pago_id else None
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
    return Asientos(ext, salida, sin_asiento, faltan)
