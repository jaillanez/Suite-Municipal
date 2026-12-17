"""Movimientos que otros módulos agregan solos al libro banco, en su misma transacción.

- Tesorería, al registrar un pago: egreso por el neto pagado (cheque o transferencia). Si anula
  el pago, se anula el movimiento (si todavía no está conciliado con el extracto).
- Caja, al depositar: ingreso por el importe depositado. Si anula el depósito, igual.

No importa los servicios de Tesorería ni de Caja (ellos importan este módulo).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.domain.reglas import ETIQUETA_TIPO, SENTIDO, Origen, Tipo
from municipal.modules.bancos.infrastructure.models import MovimientoModel


class MovimientoConciliado(ValueError):
    """El movimiento ya está conciliado con el extracto del banco. El mensaje es para el usuario."""


def nuevo(
    *,
    cuenta_id: uuid.UUID,
    fecha: date,
    tipo: Tipo,
    importe: Decimal,
    concepto: str,
    comprobante: str,
    origen: Origen,
    firma: str,
    ahora: datetime,
    pago_id: uuid.UUID | None = None,
    deposito_id: uuid.UUID | None = None,
    par_id: uuid.UUID | None = None,
    id_movimiento: uuid.UUID | None = None,
    canal_id: uuid.UUID | None = None,
    bruto: Decimal | None = None,
) -> MovimientoModel:
    return MovimientoModel(
        id=id_movimiento or uuid.uuid4(),
        cuenta_id=cuenta_id,
        fecha=fecha,
        tipo=tipo.value,
        sentido=SENTIDO[tipo].value,
        importe=importe,
        concepto=(concepto or ETIQUETA_TIPO[tipo])[:200],
        comprobante=comprobante[:40],
        origen=origen.value,
        pago_id=pago_id,
        deposito_id=deposito_id,
        par_id=par_id,
        canal_id=canal_id,
        bruto=bruto,
        anulado=False,
        motivo_anulacion="",
        creado_por=firma,
        creado_en=ahora,
    )


async def conciliado(session: AsyncSession, id_movimiento: uuid.UUID) -> bool:
    return (
        await session.scalar(
            select(MovimientoModel.grupo_id).where(MovimientoModel.id == id_movimiento)
        )
    ) is not None


async def anular(
    session: AsyncSession, mov: MovimientoModel, *, motivo: str, firma: str, ahora: datetime
) -> None:
    if await conciliado(session, mov.id):
        raise MovimientoConciliado(
            "El movimiento ya está conciliado con el extracto del banco: primero hay que "
            "desconciliarlo en Tesorería → Conciliaciones."
        )
    mov.anulado = True
    mov.motivo_anulacion = motivo
    mov.anulado_por = firma
    mov.anulado_en = ahora


async def de_pago(session: AsyncSession, id_pago: uuid.UUID) -> MovimientoModel | None:
    return (
        await session.execute(
            select(MovimientoModel).where(MovimientoModel.pago_id == id_pago).with_for_update()
        )
    ).scalar_one_or_none()


async def de_deposito(session: AsyncSession, id_deposito: uuid.UUID) -> MovimientoModel | None:
    return (
        await session.execute(
            select(MovimientoModel)
            .where(MovimientoModel.deposito_id == id_deposito)
            .with_for_update()
        )
    ).scalar_one_or_none()
