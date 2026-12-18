"""API del libro diario, libro mayor y balance de sumas y saldos.

Los permisos se controlan en `application/diario.py`; acá solo se traducen sus errores. Los
importes viajan como texto decimal (nunca float).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application.colectores import describir_rendicion
from municipal.modules.bancos.application.parte import describir_parte
from municipal.modules.bancos.application.tarjetas import describir_cobro
from municipal.modules.bancos.domain.reglas import ETIQUETA_TIPO, Tipo
from municipal.modules.bancos.infrastructure.models import MovimientoModel
from municipal.modules.contabilidad.application import diario
from municipal.modules.contabilidad.application.diario import (
    AsientoLeido,
    Concurrencia,
    NoExiste,
    SinPermisoDiario,
)
from municipal.modules.contabilidad.domain.asientos import AsientoInvalido, LineaNueva
from municipal.modules.contabilidad.infrastructure.models import AsientoModel
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _hoy
from municipal.modules.identidad.api.deps import ActorDep
from municipal.shared.infrastructure.database import get_session

router = APIRouter(prefix="/api/v1/contabilidad", tags=["contabilidad"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _alcance(actor: ActorDep, session: SessionDep) -> Alcance:
    return await expedientes.alcance_de(session, actor)


AlcanceDep = Annotated[Alcance, Depends(_alcance)]
ERRORES = (NoExiste, SinPermisoDiario, AsientoInvalido, Concurrencia)
ID_CUENTA = r"^(cuenta:[0-9a-fA-F-]{36}|partida:\d{1,11})$"


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, NoExiste):
        return HTTPException(404, str(exc))
    if isinstance(exc, SinPermisoDiario):
        return HTTPException(403, str(exc))
    if isinstance(exc, Concurrencia):
        return HTTPException(409, str(exc))
    return HTTPException(422, str(exc))


class AccesoOut(BaseModel):
    ve: bool
    registra: bool
    hoy: date  # en San Juan: para los valores por defecto de las pantallas


@router.get("/diario/acceso", response_model=AccesoOut)
async def acceso(alcance: AlcanceDep, session: SessionDep) -> AccesoOut:
    a = await diario.acceso(session, alcance)
    return AccesoOut(ve=a.ve, registra=a.registra, hoy=_hoy())


class OpcionOut(BaseModel):
    id: str
    grupo: str
    codigo: str
    nombre: str
    vigente: bool


@router.get("/diario/cuentas", response_model=list[OpcionOut])
async def cuentas(alcance: AlcanceDep, session: SessionDep) -> list[OpcionOut]:
    try:
        return [
            OpcionOut.model_validate(o, from_attributes=True)
            for o in await diario.opciones(session, alcance)
        ]
    except ERRORES as exc:
        raise _error(exc) from exc


# --- Asientos ----------------------------------------------------------------------------------


class LineaOut(BaseModel):
    cuenta_id: str
    cuenta: str
    debe: Decimal
    haber: Decimal
    detalle: str


class AsientoOut(BaseModel):
    id: uuid.UUID
    ejercicio: int
    numero: int
    fecha: date
    concepto: str
    origen: str
    origen_etiqueta: str
    movimiento_id: uuid.UUID | None
    total: Decimal
    anulado: bool
    motivo_anulacion: str
    anulado_por: str | None
    anulado_en: datetime | None
    anulado_por_numero: str | None
    anula_numero: str | None
    creado_por: str
    creado_en: datetime
    lineas: list[LineaOut]


ORIGEN = {
    "manual": "Cargado a mano",
    "banco": "Desde el libro banco",
    "contraasiento": "Contraasiento",
}


def _asiento(x: AsientoLeido) -> AsientoOut:
    a = x.asiento
    return AsientoOut(
        id=a.id,
        ejercicio=a.ejercicio,
        numero=a.numero,
        fecha=a.fecha,
        concepto=a.concepto,
        origen=a.origen,
        origen_etiqueta=ORIGEN.get(a.origen, a.origen),
        movimiento_id=a.movimiento_id,
        total=a.total,
        anulado=a.anulado,
        motivo_anulacion=a.motivo_anulacion,
        anulado_por=a.anulado_por,
        anulado_en=a.anulado_en,
        anulado_por_numero=x.anulado_por_numero,
        anula_numero=x.anula_numero,
        creado_por=a.creado_por,
        creado_en=a.creado_en,
        lineas=[
            LineaOut(
                cuenta_id=li.cuenta_id,
                cuenta=li.cuenta,
                debe=li.debe,
                haber=li.haber,
                detalle=li.detalle,
            )
            for li in x.lineas
        ],
    )


class DiarioOut(BaseModel):
    desde: date
    hasta: date
    asientos: list[AsientoOut]
    debe: Decimal
    haber: Decimal
    recortado: bool


@router.get("/asientos", response_model=DiarioOut)
async def libro_diario(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> DiarioOut:
    try:
        d = await diario.diario(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return DiarioOut(
        desde=desde,
        hasta=hasta,
        asientos=[_asiento(x) for x in d.asientos],
        debe=d.debe,
        haber=d.haber,
        recortado=d.recortado,
    )


@router.get("/asientos/{id_asiento}", response_model=AsientoOut)
async def ver_asiento(
    id_asiento: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> AsientoOut:
    try:
        return _asiento(await diario.asiento(session, alcance, id_asiento))
    except ERRORES as exc:
        raise _error(exc) from exc


class LineaIn(BaseModel):
    cuenta_id: str = Field(max_length=60, pattern=ID_CUENTA)
    debe: Decimal = Decimal("0")
    haber: Decimal = Decimal("0")
    detalle: str = Field(default="", max_length=200)


class AsientoIn(BaseModel):
    fecha: date
    concepto: str = Field(max_length=300)
    lineas: list[LineaIn] = Field(max_length=200)


class RegistradoOut(BaseModel):
    id: uuid.UUID
    ejercicio: int
    numero: int


def _registrado(a: AsientoModel) -> RegistradoOut:
    return RegistradoOut(id=a.id, ejercicio=a.ejercicio, numero=a.numero)


@router.post("/asientos", response_model=RegistradoOut, status_code=201)
async def registrar(cuerpo: AsientoIn, alcance: AlcanceDep, session: SessionDep) -> RegistradoOut:
    try:
        a = await diario.registrar_manual(
            session,
            alcance,
            fecha=cuerpo.fecha,
            concepto=cuerpo.concepto,
            lineas=[LineaNueva(x.cuenta_id, x.debe, x.haber, x.detalle) for x in cuerpo.lineas],
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return _registrado(a)


class MotivoIn(BaseModel):
    motivo: str = Field(max_length=1000)


@router.post("/asientos/{id_asiento}/anular", response_model=RegistradoOut)
async def anular(
    id_asiento: uuid.UUID, cuerpo: MotivoIn, alcance: AlcanceDep, session: SessionDep
) -> RegistradoOut:
    try:
        return _registrado(await diario.anular(session, alcance, id_asiento, cuerpo.motivo))
    except ERRORES as exc:
        raise _error(exc) from exc


# --- Asientos propuestos de Tesorería ----------------------------------------------------------


class LineaPropuestaOut(BaseModel):
    que: str
    cuenta: str | None
    debe: Decimal
    haber: Decimal


class EnDiarioOut(BaseModel):
    id: uuid.UUID
    numero: str  # «15/2026»


class PropuestoOut(BaseModel):
    movimiento_id: uuid.UUID
    fecha: date
    concepto: str
    tipo: str
    conciliado: bool
    completo: bool
    balanceado: bool
    importe: Decimal
    faltan: list[str]
    lineas: list[LineaPropuestaOut]
    en_diario: EnDiarioOut | None


class PendientesOut(BaseModel):
    cuenta: str
    desde: date
    hasta: date
    propuestos: list[PropuestoOut]
    sin_asiento: list[str]
    faltan: list[str]
    movimiento_anulado: list[EnDiarioOut]


def _en_diario(a: AsientoModel | None) -> EnDiarioOut | None:
    return EnDiarioOut(id=a.id, numero=f"{a.numero}/{a.ejercicio}") if a else None


def _describir(m: MovimientoModel) -> str:
    return f"{m.fecha:%d/%m/%Y} {m.concepto}"


@router.get("/tesoreria/pendientes", response_model=PendientesOut)
async def pendientes(
    alcance: AlcanceDep,
    session: SessionDep,
    cuenta_id: Annotated[uuid.UUID, Query()],
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> PendientesOut:
    try:
        p = await diario.pendientes(session, alcance, cuenta_id, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PendientesOut(
        cuenta=f"{p.cuenta.banco} n.º {p.cuenta.numero}",
        desde=desde,
        hasta=hasta,
        propuestos=[
            PropuestoOut(
                movimiento_id=x.propuesta.movimiento.id,
                fecha=x.propuesta.movimiento.fecha,
                concepto=x.propuesta.movimiento.concepto,
                tipo=ETIQUETA_TIPO[Tipo(x.propuesta.movimiento.tipo)],
                conciliado=x.propuesta.movimiento.grupo_id is not None,
                completo=x.propuesta.asiento.completo,
                balanceado=x.propuesta.asiento.balanceado,
                importe=x.propuesta.asiento.debe,
                faltan=x.propuesta.asiento.faltan,
                lineas=[
                    LineaPropuestaOut(
                        que=li.que,
                        cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
                        debe=li.debe,
                        haber=li.haber,
                    )
                    for li in x.propuesta.asiento.lineas
                ],
                en_diario=_en_diario(x.en_diario),
            )
            for x in p.propuestos
        ],
        sin_asiento=[_describir(m) for m in p.sin_asiento],
        faltan=p.faltan,
        movimiento_anulado=[e for a in p.movimiento_anulado if (e := _en_diario(a))],
    )


class AsientoDeMovimientoOut(BaseModel):
    """El asiento de un movimiento del libro banco (ver ``diario.asiento_de_movimiento``)."""

    movimiento_id: uuid.UUID
    estado: str  # diario | propuesto | sin_asiento
    motivo: str
    diario: AsientoOut | None
    propuesto: list[LineaPropuestaOut] | None
    completo: bool
    faltan: list[str]
    aviso: str


@router.get("/tesoreria/movimientos/{id_movimiento}/asiento", response_model=AsientoDeMovimientoOut)
async def asiento_de_movimiento(
    id_movimiento: uuid.UUID, alcance: AlcanceDep, session: SessionDep
) -> AsientoDeMovimientoOut:
    try:
        x = await diario.asiento_de_movimiento(session, alcance, id_movimiento)
    except ERRORES as exc:
        raise _error(exc) from exc
    p = x.propuesto
    return AsientoDeMovimientoOut(
        movimiento_id=x.movimiento.id,
        estado=x.estado,
        motivo=x.motivo,
        diario=_asiento(x.diario) if x.diario else None,
        propuesto=[
            LineaPropuestaOut(
                que=li.que,
                cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
                debe=li.debe,
                haber=li.haber,
            )
            for li in p.lineas
        ]
        if p
        else None,
        completo=p.completo if p else x.diario is not None,
        faltan=p.faltan if p else [],
        aviso=p.aviso if p else "",
    )


class PasarIn(BaseModel):
    cuenta_id: uuid.UUID
    desde: date
    hasta: date
    movimientos: list[uuid.UUID] = Field(max_length=5000)


class PasadosOut(BaseModel):
    pasados: int
    numeros: list[str]


@router.post("/tesoreria/pasar", response_model=PasadosOut)
async def pasar(cuerpo: PasarIn, alcance: AlcanceDep, session: SessionDep) -> PasadosOut:
    try:
        hechos = await diario.pasar(
            session, alcance, cuerpo.cuenta_id, cuerpo.desde, cuerpo.hasta, cuerpo.movimientos
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return PasadosOut(pasados=len(hechos), numeros=[f"{a.numero}/{a.ejercicio}" for a in hechos])


class CobroPropuestoOut(BaseModel):
    cobro_id: uuid.UUID
    fecha: date
    concepto: str
    completo: bool
    importe: Decimal
    faltan: list[str]
    lineas: list[LineaPropuestaOut]
    en_diario: EnDiarioOut | None


class PendientesTarjetasOut(BaseModel):
    desde: date
    hasta: date
    propuestos: list[CobroPropuestoOut]
    faltan: list[str]
    cobro_anulado: list[EnDiarioOut]


@router.get("/tesoreria/tarjetas", response_model=PendientesTarjetasOut)
async def pendientes_tarjetas(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> PendientesTarjetasOut:
    try:
        p = await diario.pendientes_tarjetas(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PendientesTarjetasOut(
        desde=desde,
        hasta=hasta,
        propuestos=[
            CobroPropuestoOut(
                cobro_id=x.cobro.id,
                fecha=x.cobro.fecha,
                concepto=describir_cobro(x.cobro),
                completo=x.asiento.completo,
                importe=x.cobro.importe,
                faltan=x.asiento.faltan,
                lineas=[
                    LineaPropuestaOut(
                        que=li.que,
                        cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
                        debe=li.debe,
                        haber=li.haber,
                    )
                    for li in x.asiento.lineas
                ],
                en_diario=_en_diario(x.en_diario),
            )
            for x in p.propuestos
        ],
        faltan=p.faltan,
        cobro_anulado=[e for a in p.cobro_anulado if (e := _en_diario(a))],
    )


class PasarTarjetasIn(BaseModel):
    desde: date
    hasta: date
    cobros: list[uuid.UUID] = Field(max_length=5000)


@router.post("/tesoreria/tarjetas/pasar", response_model=PasadosOut)
async def pasar_tarjetas(
    cuerpo: PasarTarjetasIn, alcance: AlcanceDep, session: SessionDep
) -> PasadosOut:
    try:
        hechos = await diario.pasar_tarjetas(
            session, alcance, cuerpo.desde, cuerpo.hasta, cuerpo.cobros
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return PasadosOut(pasados=len(hechos), numeros=[f"{a.numero}/{a.ejercicio}" for a in hechos])


class RendicionPropuestaOut(BaseModel):
    rendicion_id: uuid.UUID
    fecha: date
    concepto: str
    completo: bool
    importe: Decimal
    faltan: list[str]
    lineas: list[LineaPropuestaOut]
    en_diario: EnDiarioOut | None


class PendientesColectoresOut(BaseModel):
    desde: date
    hasta: date
    propuestos: list[RendicionPropuestaOut]
    faltan: list[str]
    rendicion_anulada: list[EnDiarioOut]


@router.get("/tesoreria/colectores", response_model=PendientesColectoresOut)
async def pendientes_colectores(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> PendientesColectoresOut:
    try:
        p = await diario.pendientes_colectores(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PendientesColectoresOut(
        desde=desde,
        hasta=hasta,
        propuestos=[
            RendicionPropuestaOut(
                rendicion_id=x.rendicion.id,
                fecha=x.rendicion.fecha,
                concepto=describir_rendicion(x.rendicion, x.colector),
                completo=x.asiento.completo,
                importe=x.rendicion.importe,
                faltan=x.asiento.faltan,
                lineas=[
                    LineaPropuestaOut(
                        que=li.que,
                        cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
                        debe=li.debe,
                        haber=li.haber,
                    )
                    for li in x.asiento.lineas
                ],
                en_diario=_en_diario(x.en_diario),
            )
            for x in p.propuestos
        ],
        faltan=p.faltan,
        rendicion_anulada=[e for a in p.rendicion_anulada if (e := _en_diario(a))],
    )


class PasarColectoresIn(BaseModel):
    desde: date
    hasta: date
    rendiciones: list[uuid.UUID] = Field(max_length=5000)


@router.post("/tesoreria/colectores/pasar", response_model=PasadosOut)
async def pasar_colectores(
    cuerpo: PasarColectoresIn, alcance: AlcanceDep, session: SessionDep
) -> PasadosOut:
    try:
        hechos = await diario.pasar_colectores(
            session, alcance, cuerpo.desde, cuerpo.hasta, cuerpo.rendiciones
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return PasadosOut(pasados=len(hechos), numeros=[f"{a.numero}/{a.ejercicio}" for a in hechos])


class PartePropuestoOut(BaseModel):
    parte_id: uuid.UUID
    fecha: date
    concepto: str
    completo: bool
    importe: Decimal
    aviso: str
    faltan: list[str]
    lineas: list[LineaPropuestaOut]
    en_diario: EnDiarioOut | None


class PendientesPartesOut(BaseModel):
    desde: date
    hasta: date
    propuestos: list[PartePropuestoOut]
    faltan: list[str]
    parte_anulado: list[EnDiarioOut]


@router.get("/tesoreria/partes", response_model=PendientesPartesOut)
async def pendientes_partes(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> PendientesPartesOut:
    try:
        p = await diario.pendientes_partes(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return PendientesPartesOut(
        desde=desde,
        hasta=hasta,
        propuestos=[
            PartePropuestoOut(
                parte_id=x.parte.parte.id,
                fecha=x.parte.parte.fecha,
                concepto=describir_parte(x.parte.parte, x.parte.cuenta),
                completo=x.parte.asiento.completo,
                importe=x.parte.total,
                aviso=x.parte.asiento.aviso,
                faltan=x.parte.asiento.faltan,
                lineas=[
                    LineaPropuestaOut(
                        que=li.que,
                        cuenta=f"{li.cuenta.codigo} {li.cuenta.nombre}" if li.cuenta else None,
                        debe=li.debe,
                        haber=li.haber,
                    )
                    for li in x.parte.asiento.lineas
                ],
                en_diario=_en_diario(x.en_diario),
            )
            for x in p.propuestos
        ],
        faltan=p.faltan,
        parte_anulado=[e for a in p.parte_anulado if (e := _en_diario(a))],
    )


class PasarPartesIn(BaseModel):
    desde: date
    hasta: date
    partes: list[uuid.UUID] = Field(max_length=5000)


@router.post("/tesoreria/partes/pasar", response_model=PasadosOut)
async def pasar_partes(
    cuerpo: PasarPartesIn, alcance: AlcanceDep, session: SessionDep
) -> PasadosOut:
    try:
        hechos = await diario.pasar_partes(
            session, alcance, cuerpo.desde, cuerpo.hasta, cuerpo.partes
        )
    except ERRORES as exc:
        raise _error(exc) from exc
    return PasadosOut(pasados=len(hechos), numeros=[f"{a.numero}/{a.ejercicio}" for a in hechos])


# --- Libro mayor y balance ---------------------------------------------------------------------


class RenglonMayorOut(BaseModel):
    asiento_id: uuid.UUID
    numero: str
    fecha: date
    concepto: str
    detalle: str
    anulado: bool
    debe: Decimal
    haber: Decimal
    saldo: Decimal


class MayorOut(BaseModel):
    cuenta: OpcionOut
    desde: date
    hasta: date
    saldo_anterior: Decimal
    renglones: list[RenglonMayorOut]
    debe: Decimal
    haber: Decimal
    saldo_final: Decimal


@router.get("/mayor", response_model=MayorOut)
async def libro_mayor(
    alcance: AlcanceDep,
    session: SessionDep,
    cuenta: Annotated[str, Query(max_length=60, pattern=ID_CUENTA)],
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> MayorOut:
    try:
        m = await diario.libro_mayor(session, alcance, cuenta, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    return MayorOut(
        cuenta=OpcionOut.model_validate(m.cuenta, from_attributes=True),
        desde=desde,
        hasta=hasta,
        saldo_anterior=m.saldo_anterior,
        renglones=[
            RenglonMayorOut(
                asiento_id=r.asiento.id,
                numero=f"{r.asiento.numero}/{r.asiento.ejercicio}",
                fecha=r.asiento.fecha,
                concepto=r.asiento.concepto,
                detalle=r.detalle,
                anulado=r.asiento.anulado,
                debe=r.renglon.movimiento.debe,
                haber=r.renglon.movimiento.haber,
                saldo=r.renglon.saldo,
            )
            for r in m.renglones
        ],
        debe=m.debe,
        haber=m.haber,
        saldo_final=m.saldo_final,
    )


class RenglonBalanceOut(BaseModel):
    id: str
    grupo: str
    codigo: str
    nombre: str
    debe: Decimal
    haber: Decimal
    saldo_deudor: Decimal
    saldo_acreedor: Decimal


class BalanceOut(BaseModel):
    desde: date
    hasta: date
    renglones: list[RenglonBalanceOut]
    debe: Decimal
    haber: Decimal
    saldo_deudor: Decimal
    saldo_acreedor: Decimal
    cuadra: bool


@router.get("/balance", response_model=BalanceOut)
async def balance(
    alcance: AlcanceDep,
    session: SessionDep,
    desde: Annotated[date, Query()],
    hasta: Annotated[date, Query()],
) -> BalanceOut:
    try:
        b = await diario.balance(session, alcance, desde, hasta)
    except ERRORES as exc:
        raise _error(exc) from exc
    t = b.totales
    return BalanceOut(
        desde=desde,
        hasta=hasta,
        renglones=[
            RenglonBalanceOut(
                id=r.id,
                grupo=r.grupo,
                codigo=r.codigo,
                nombre=r.nombre,
                debe=r.renglon.debe,
                haber=r.renglon.haber,
                saldo_deudor=r.renglon.saldo_deudor,
                saldo_acreedor=r.renglon.saldo_acreedor,
            )
            for r in b.renglones
        ],
        debe=t.debe,
        haber=t.haber,
        saldo_deudor=t.saldo_deudor,
        saldo_acreedor=t.saldo_acreedor,
        cuadra=t.cuadra,
    )
