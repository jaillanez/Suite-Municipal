"""Cada comisión debitada junto a su depósito (ver `domain/comision_lotes.py`). Solo lectura."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from municipal.modules.bancos.domain.comision_lotes import Lote, vincular
from municipal.modules.bancos.domain.recaudacion import Canal, Clase, Clasificado, es_iva
from municipal.modules.bancos.infrastructure.models import RenglonModel


@dataclass(frozen=True, slots=True)
class ComisionLote:
    """``lotes`` vacío: no se reconoce de qué depósito es."""

    comision_id: uuid.UUID
    importe: Decimal
    iva: Decimal
    lotes: tuple[uuid.UUID, ...] = ()
    total_lotes: Decimal = Decimal("0.00")
    tasa: Decimal | None = None
    esperada: Decimal | None = None
    coincide: bool = False


def comisiones_por_lote(
    renglones: list[RenglonModel], clases: dict[object, Clasificado]
) -> list[ComisionLote]:
    """Las comisiones de los renglones de **un** extracto, para los canales con porcentajes."""
    dias: dict[tuple[date, object], tuple[Canal, list[RenglonModel], list[RenglonModel]]] = {}
    ivas: dict[tuple[date, object, str], Decimal] = {}
    for r in renglones:
        h = clases.get(r.id)
        if h is None or not h.canal.tasas_comision:
            continue
        if h.clase == Clase.COMISION and es_iva(r.concepto):
            clave = (r.fecha, h.canal.id, r.comprobante.strip())
            ivas[clave] = ivas.get(clave, Decimal(0)) - r.importe
            continue
        _, lotes, debitos = dias.setdefault((r.fecha, h.canal.id), (h.canal, [], []))
        (debitos if h.clase == Clase.COMISION else lotes).append(r)
    salida = []
    for (fecha, id_canal), (canal, lotes, debitos) in dias.items():
        vinculos = {
            v.comision: v
            for v in vincular(
                [Lote(x.id, x.comprobante.strip(), x.importe) for x in lotes],
                [(x.id, -x.importe) for x in debitos],
                canal.tasas_comision,
            )
        }
        for d in debitos:
            iva = ivas.get((fecha, id_canal, d.comprobante.strip()), Decimal(0))
            v = vinculos.get(d.id)
            if v is None:
                salida.append(ComisionLote(d.id, -d.importe, iva))
                continue
            salida.append(
                ComisionLote(
                    d.id,
                    -d.importe,
                    iva,
                    tuple(x.id for x in lotes if x.id in v.lotes),
                    v.total,
                    v.tasa,
                    v.esperada,
                    v.coincide,
                )
            )
    return salida
