"""Conciliación bancaria (etapa 14). Ver `domain/reglas.py`.

La hace la oficina de Tesorería, una cuenta y un período por vez: carga el extracto (saldos y
renglones), el sistema propone los pares con el libro, Tesorería confirma o elige a mano, registra
en el libro lo que solo está en el banco y cierra. Una conciliación cerrada no se modifica.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro
from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    _bloquear_cuenta,
    _cuenta,
    _libro,
    configuracion,
    exigir_opera,
    exigir_ve,
    saldo_al,
)
from municipal.modules.bancos.domain.reglas import (
    LARGO_COMPROBANTE,
    LARGO_CONCEPTO,
    SENTIDO,
    BancoInvalido,
    Candidato,
    Origen,
    Resumen,
    Sentido,
    Tipo,
    con_signo,
    leer_extracto,
    leer_importe_firmado,
    leer_saldo,
    proponer_pares,
    resumir,
    validar_comprobante,
    validar_concepto,
    validar_periodo,
)
from municipal.modules.bancos.infrastructure.models import (
    ExtractoModel,
    LibroModel,
    MovimientoModel,
    PendienteModel,
    RenglonModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

# Lo que se puede registrar en el libro desde un renglón del extracto, según su signo.
TIPOS_DESDE_RENGLON: dict[Sentido, tuple[Tipo, ...]] = {
    Sentido.INGRESO: (Tipo.TRANSFERENCIA_RECIBIDA, Tipo.CREDITO_BANCARIO, Tipo.DEPOSITO),
    Sentido.EGRESO: (Tipo.DEBITO_BANCARIO,),
}


def _signo(m: MovimientoModel) -> Decimal:
    return con_signo(m.sentido, m.importe)


async def _extracto(
    session: AsyncSession, id_extracto: uuid.UUID, bloquear: bool = False
) -> ExtractoModel:
    ext = await session.get(
        ExtractoModel, id_extracto, with_for_update=bloquear, populate_existing=bloquear
    )
    if ext is None:
        raise NoExiste("La conciliación no existe.")
    return ext


async def _abierto(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID
) -> tuple[ExtractoModel, LibroModel]:
    await exigir_opera(session, alcance)
    ext = await _extracto(session, id_extracto)
    await _bloquear_cuenta(session, ext.cuenta_id)
    ext = await _extracto(session, id_extracto, bloquear=True)
    if ext.cerrado:
        raise BancoInvalido("La conciliación ya está cerrada: no se modifica.")
    return ext, await _libro(session, ext.cuenta_id)


# --- Alta y renglones --------------------------------------------------------------------------


async def crear(
    session: AsyncSession,
    alcance: Alcance,
    *,
    id_cuenta: uuid.UUID,
    desde: date,
    hasta: date,
    saldo_inicial: str,
    saldo_final: str,
) -> ExtractoModel:
    await exigir_opera(session, alcance)
    cuenta = await _cuenta(session, id_cuenta)
    await _bloquear_cuenta(session, cuenta.id)
    lib = await _libro(session, cuenta.id)
    validar_periodo(desde, hasta, _hoy())
    if desde < lib.fecha_inicio:
        raise BancoInvalido(
            f"El libro de la cuenta empieza el {formatear_fecha(lib.fecha_inicio)}: el extracto "
            "no puede empezar antes."
        )
    abierto = await session.scalar(
        select(func.count()).where(
            ExtractoModel.cuenta_id == cuenta.id, ExtractoModel.cerrado.is_(False)
        )
    )
    if abierto:
        raise BancoInvalido("La cuenta ya tiene una conciliación abierta: cerrala primero.")
    anterior = (
        await session.execute(
            select(ExtractoModel)
            .where(ExtractoModel.cuenta_id == cuenta.id, ExtractoModel.cerrado.is_(True))
            .order_by(ExtractoModel.hasta.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    s_inicial = leer_saldo(saldo_inicial, "el saldo inicial del extracto")
    s_final = leer_saldo(saldo_final, "el saldo final del extracto")
    if anterior is not None:
        if desde <= anterior.hasta:
            raise BancoInvalido(
                f"La cuenta ya está conciliada hasta el {formatear_fecha(anterior.hasta)}: el "
                "extracto tiene que empezar después."
            )
        if s_inicial != anterior.saldo_final:
            raise BancoInvalido(
                f"El saldo inicial tiene que ser el saldo final del extracto anterior "
                f"({formatear_pesos(anterior.saldo_final)})."
            )
    ext = ExtractoModel(
        id=uuid.uuid4(),
        cuenta_id=cuenta.id,
        desde=desde,
        hasta=hasta,
        saldo_inicial=s_inicial,
        saldo_final=s_final,
        cerrado=False,
        creado_por=_firma(alcance.actor),
        creado_en=ahora_utc(),
    )
    session.add(ext)
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion",
        "extracto",
        str(ext.id),
        {"cuenta": str(cuenta.id), "desde": str(desde), "hasta": str(hasta)},
    )
    await session.commit()
    return ext


async def actualizar_saldos(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    saldo_inicial: str,
    saldo_final: str,
) -> ExtractoModel:
    """Por si se cargó mal un saldo del extracto (mientras está abierta)."""
    ext, _ = await _abierto(session, alcance, id_extracto)
    s_inicial = leer_saldo(saldo_inicial, "el saldo inicial del extracto")
    anterior = await session.scalar(
        select(ExtractoModel.saldo_final)
        .where(ExtractoModel.cuenta_id == ext.cuenta_id, ExtractoModel.cerrado.is_(True))
        .order_by(ExtractoModel.hasta.desc())
        .limit(1)
    )
    if anterior is not None and s_inicial != anterior:
        raise BancoInvalido(
            f"El saldo inicial tiene que ser el saldo final del extracto anterior "
            f"({formatear_pesos(anterior)})."
        )
    previo = {"saldo_inicial": str(ext.saldo_inicial), "saldo_final": str(ext.saldo_final)}
    ext.saldo_inicial = s_inicial
    ext.saldo_final = leer_saldo(saldo_final, "el saldo final del extracto")
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.saldos",
        "extracto",
        str(ext.id),
        {
            "anterior": previo,
            "saldo_inicial": str(ext.saldo_inicial),
            "saldo_final": str(ext.saldo_final),
        },
    )
    await session.commit()
    return ext


async def _siguiente_orden(session: AsyncSession, ext: ExtractoModel) -> int:
    ultimo = await session.scalar(
        select(func.max(RenglonModel.orden)).where(RenglonModel.extracto_id == ext.id)
    )
    return int(ultimo or 0) + 1


def _exigir_en_periodo(ext: ExtractoModel, fecha: date, que: str = "La fecha del renglón") -> None:
    if not ext.desde <= fecha <= ext.hasta:
        raise BancoInvalido(
            f"{que} tiene que estar entre el {formatear_fecha(ext.desde)} y el "
            f"{formatear_fecha(ext.hasta)}."
        )


async def agregar_renglon(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    fecha: date,
    concepto: str,
    comprobante: str,
    importe: str,
) -> RenglonModel:
    ext, _ = await _abierto(session, alcance, id_extracto)
    _exigir_en_periodo(ext, fecha)
    r = RenglonModel(
        id=uuid.uuid4(),
        extracto_id=ext.id,
        orden=await _siguiente_orden(session, ext),
        fecha=fecha,
        concepto=validar_concepto(concepto),
        comprobante=validar_comprobante(comprobante),
        importe=leer_importe_firmado(importe),
        automatico=False,
    )
    session.add(r)
    _evento(
        session,
        alcance.actor,
        "bancos.renglon",
        "renglon",
        str(r.id),
        {"extracto": str(ext.id), "importe": str(r.importe)},
    )
    await session.commit()
    return r


async def importar_renglones(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, *, texto: str
) -> int:
    """Renglones pegados de una planilla o de un archivo CSV del banco. Todo o nada."""
    ext, _ = await _abierto(session, alcance, id_extracto)
    leidos = leer_extracto(texto)
    for n, r in enumerate(leidos, start=2):
        if not ext.desde <= r.fecha <= ext.hasta:
            raise BancoInvalido(
                f"Fila {n}: la fecha {formatear_fecha(r.fecha)} está fuera del período del "
                f"extracto ({formatear_fecha(ext.desde)} al {formatear_fecha(ext.hasta)})."
            )
    orden = await _siguiente_orden(session, ext)
    for i, r in enumerate(leidos):
        session.add(
            RenglonModel(
                id=uuid.uuid4(),
                extracto_id=ext.id,
                orden=orden + i,
                fecha=r.fecha,
                concepto=r.concepto[:LARGO_CONCEPTO],
                comprobante=r.comprobante[:LARGO_COMPROBANTE],
                importe=r.importe,
                automatico=False,
            )
        )
    _evento(
        session,
        alcance.actor,
        "bancos.renglones.importados",
        "extracto",
        str(ext.id),
        {"cantidad": len(leidos), "suma": str(sum((r.importe for r in leidos), CERO))},
    )
    await session.commit()
    return len(leidos)


async def _renglon(
    session: AsyncSession, ext: ExtractoModel, id_renglon: uuid.UUID
) -> RenglonModel:
    r = await session.get(RenglonModel, id_renglon, with_for_update=True)
    if r is None or r.extracto_id != ext.id:
        raise NoExiste("El renglón no existe.")
    return r


async def quitar_renglon(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, id_renglon: uuid.UUID
) -> None:
    """Un renglón cargado por error, mientras no esté conciliado."""
    ext, _ = await _abierto(session, alcance, id_extracto)
    r = await _renglon(session, ext, id_renglon)
    if r.movimiento_id is not None:
        raise BancoInvalido("El renglón está conciliado: primero desconcilialo.")
    _evento(
        session,
        alcance.actor,
        "bancos.renglon.quitado",
        "renglon",
        str(r.id),
        {
            "extracto": str(ext.id),
            "fecha": str(r.fecha),
            "concepto": r.concepto,
            "importe": str(r.importe),
        },
    )
    await session.delete(r)
    await session.commit()


# --- Emparejar ---------------------------------------------------------------------------------


async def _libres(
    session: AsyncSession, ext: ExtractoModel, lib: LibroModel
) -> list[MovimientoModel]:
    """Movimientos vigentes del libro hasta el fin del período que no concilian con ningún
    renglón."""
    conciliados = select(RenglonModel.movimiento_id).where(RenglonModel.movimiento_id.is_not(None))
    return list(
        (
            await session.execute(
                select(MovimientoModel)
                .where(
                    MovimientoModel.cuenta_id == ext.cuenta_id,
                    MovimientoModel.anulado.is_(False),
                    MovimientoModel.fecha >= lib.fecha_inicio,
                    MovimientoModel.fecha <= ext.hasta,
                    MovimientoModel.id.not_in(conciliados),
                )
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
            )
        ).scalars()
    )


async def _renglones(session: AsyncSession, ext: ExtractoModel) -> list[RenglonModel]:
    return list(
        (
            await session.execute(
                select(RenglonModel)
                .where(RenglonModel.extracto_id == ext.id)
                .order_by(RenglonModel.fecha, RenglonModel.orden)
            )
        ).scalars()
    )


async def conciliar_automatico(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID
) -> int:
    ext, lib = await _abierto(session, alcance, id_extracto)
    tolerancia = (await configuracion(session)).tolerancia_dias
    sueltos = [r for r in await _renglones(session, ext) if r.movimiento_id is None]
    libres = await _libres(session, ext, lib)
    pares = proponer_pares(
        [Candidato(r.id, r.fecha, r.importe, r.comprobante) for r in sueltos],
        [Candidato(m.id, m.fecha, _signo(m), m.comprobante) for m in libres],
        tolerancia,
    )
    por_id = {r.id: r for r in sueltos}
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    for id_r, id_m in pares:
        r = por_id[id_r]  # type: ignore[index]
        r.movimiento_id = id_m  # type: ignore[assignment]
        r.automatico = True
        r.conciliado_por = firma
        r.conciliado_en = ahora
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.automatica",
        "extracto",
        str(ext.id),
        {"pares": len(pares)},
    )
    await session.commit()
    return len(pares)


async def vincular(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_renglon: uuid.UUID,
    id_movimiento: uuid.UUID,
) -> RenglonModel:
    ext, lib = await _abierto(session, alcance, id_extracto)
    r = await _renglon(session, ext, id_renglon)
    if r.movimiento_id is not None:
        raise BancoInvalido("El renglón ya está conciliado.")
    mov = await session.get(MovimientoModel, id_movimiento, with_for_update=True)
    if mov is None or mov.cuenta_id != ext.cuenta_id:
        raise NoExiste("El movimiento no existe en el libro de esta cuenta.")
    if mov.anulado:
        raise BancoInvalido("El movimiento está anulado.")
    if not lib.fecha_inicio <= mov.fecha <= ext.hasta:
        raise BancoInvalido(
            "El movimiento tiene que tener fecha dentro del libro y hasta el fin del período."
        )
    if await registro.conciliado(session, mov.id):
        raise BancoInvalido("Ese movimiento ya está conciliado con otro renglón.")
    if _signo(mov) != r.importe:
        raise BancoInvalido(
            f"Los importes no coinciden: el banco dice {formatear_pesos(r.importe)} y el libro "
            f"{formatear_pesos(_signo(mov))}. Si es otro importe, registrá la diferencia."
        )
    r.movimiento_id = mov.id
    r.automatico = False
    r.conciliado_por = _firma(alcance.actor)
    r.conciliado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.par",
        "renglon",
        str(r.id),
        {"movimiento": str(mov.id)},
    )
    await session.commit()
    return r


async def desvincular(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, id_renglon: uuid.UUID
) -> RenglonModel:
    ext, _ = await _abierto(session, alcance, id_extracto)
    r = await _renglon(session, ext, id_renglon)
    if r.movimiento_id is None:
        raise BancoInvalido("El renglón no está conciliado.")
    anterior = r.movimiento_id
    r.movimiento_id = None
    r.automatico = False
    r.conciliado_por = None
    r.conciliado_en = None
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.par.quitado",
        "renglon",
        str(r.id),
        {"movimiento": str(anterior)},
    )
    await session.commit()
    return r


async def registrar_desde_renglon(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_renglon: uuid.UUID,
    *,
    tipo: str,
    concepto: str,
) -> MovimientoModel:
    """Lo que el banco registró y el libro no (comisiones, impuestos, intereses, transferencias
    recibidas): se agrega al libro con la fecha y el importe del renglón, ya conciliado."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    r = await _renglon(session, ext, id_renglon)
    if r.movimiento_id is not None:
        raise BancoInvalido("El renglón ya está conciliado.")
    sentido = Sentido.INGRESO if r.importe > 0 else Sentido.EGRESO
    try:
        t = Tipo((tipo or "").strip())
    except ValueError as exc:
        raise BancoInvalido("Elegí el tipo de movimiento.") from exc
    if t not in TIPOS_DESDE_RENGLON[sentido]:
        raise BancoInvalido(
            "Ese tipo no corresponde a un "
            + ("crédito del banco." if sentido == Sentido.INGRESO else "débito del banco.")
        )
    cerrada = await session.scalar(
        select(func.max(ExtractoModel.hasta)).where(
            ExtractoModel.cuenta_id == ext.cuenta_id, ExtractoModel.cerrado.is_(True)
        )
    )
    if r.fecha < lib.fecha_inicio or (cerrada is not None and r.fecha <= cerrada):
        raise BancoInvalido("La fecha del renglón cae en un período ya cerrado del libro.")
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    texto = validar_concepto(concepto) if (concepto or "").strip() else r.concepto
    mov = registro.nuevo(
        cuenta_id=ext.cuenta_id,
        fecha=r.fecha,
        tipo=t,
        importe=abs(r.importe),
        concepto=texto,
        comprobante=r.comprobante,
        origen=Origen.EXTRACTO,
        firma=firma,
        ahora=ahora,
    )
    assert SENTIDO[t] == sentido
    session.add(mov)
    await session.flush()
    r.movimiento_id = mov.id
    r.automatico = False
    r.conciliado_por = firma
    r.conciliado_en = ahora
    _evento(
        session,
        alcance.actor,
        "bancos.movimiento.desde_extracto",
        "movimiento",
        str(mov.id),
        {"renglon": str(r.id), "tipo": t.value, "importe": str(mov.importe)},
    )
    await session.commit()
    return mov


# --- Detalle y cierre --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaRenglon:
    renglon: RenglonModel
    movimiento: MovimientoModel | None
    candidatos: list[MovimientoModel]  # mismo importe, para elegir (solo si está suelto)


@dataclass(frozen=True, slots=True)
class Detalle:
    extracto: ExtractoModel
    cuenta: CuentaModel
    libro: LibroModel
    renglones: list[FilaRenglon]
    pendientes: list[MovimientoModel]  # en el libro, todavía no en el banco
    resumen: Resumen
    tolerancia_dias: int
    puede_operar: bool


async def _pendientes_guardados(session: AsyncSession, ext: ExtractoModel) -> list[MovimientoModel]:
    return list(
        (
            await session.execute(
                select(MovimientoModel)
                .join(PendienteModel, PendienteModel.movimiento_id == MovimientoModel.id)
                .where(PendienteModel.extracto_id == ext.id)
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
            )
        ).scalars()
    )


async def _resumen(
    session: AsyncSession,
    ext: ExtractoModel,
    lib: LibroModel,
    renglones: list[RenglonModel],
    pendientes: list[MovimientoModel],
) -> Resumen:
    suma = sum((r.importe for r in renglones), CERO)
    if ext.cerrado and ext.saldo_libro is not None:
        return resumir(
            saldo_libro=ext.saldo_libro,
            ingresos_pendientes=ext.ingresos_pendientes or CERO,
            egresos_pendientes=ext.egresos_pendientes or CERO,
            saldo_inicial_extracto=ext.saldo_inicial,
            suma_renglones=suma,
            saldo_final_extracto=ext.saldo_final,
        )
    return resumir(
        saldo_libro=await saldo_al(session, lib, ext.hasta),
        ingresos_pendientes=sum(
            (m.importe for m in pendientes if m.sentido == Sentido.INGRESO.value), CERO
        ),
        egresos_pendientes=sum(
            (m.importe for m in pendientes if m.sentido == Sentido.EGRESO.value), CERO
        ),
        saldo_inicial_extracto=ext.saldo_inicial,
        suma_renglones=suma,
        saldo_final_extracto=ext.saldo_final,
    )


async def detalle(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> Detalle:
    a = await exigir_ve(session, alcance)
    ext = await _extracto(session, id_extracto)
    cuenta = await _cuenta(session, ext.cuenta_id)
    lib = await _libro(session, ext.cuenta_id)
    renglones = await _renglones(session, ext)
    ids = [r.movimiento_id for r in renglones if r.movimiento_id is not None]
    movs = {
        m.id: m
        for m in (
            await session.execute(select(MovimientoModel).where(MovimientoModel.id.in_(ids)))
        ).scalars()
    }
    if ext.cerrado:
        pendientes = await _pendientes_guardados(session, ext)
        libres: list[MovimientoModel] = []
    else:
        libres = await _libres(session, ext, lib)
        pendientes = libres
    filas = []
    for r in renglones:
        mov = movs.get(r.movimiento_id) if r.movimiento_id else None
        candidatos = (
            [m for m in libres if _signo(m) == r.importe] if mov is None and not ext.cerrado else []
        )
        filas.append(FilaRenglon(r, mov, candidatos))
    return Detalle(
        ext,
        cuenta,
        lib,
        filas,
        pendientes,
        await _resumen(session, ext, lib, renglones, pendientes),
        (await configuracion(session)).tolerancia_dias,
        a.opera and not ext.cerrado,
    )


async def cerrar(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> ExtractoModel:
    ext, lib = await _abierto(session, alcance, id_extracto)
    renglones = await _renglones(session, ext)
    sueltos = [r for r in renglones if r.movimiento_id is None]
    if sueltos:
        raise BancoInvalido(
            f"Faltan conciliar {len(sueltos)} renglón(es) del extracto: emparejalos con el libro "
            "o registralos en el libro."
        )
    pendientes = await _libres(session, ext, lib)
    res = await _resumen(session, ext, lib, renglones, pendientes)
    if not res.extracto_cuadra:
        raise BancoInvalido(
            f"El extracto no cuadra: saldo inicial + renglones = "
            f"{formatear_pesos(res.renglones_extracto)}, pero el saldo final cargado es "
            f"{formatear_pesos(res.saldo_extracto)}. Revisá los saldos o los renglones."
        )
    if res.diferencia != 0:
        raise BancoInvalido(
            f"No concilia: queda una diferencia de {formatear_pesos(res.diferencia)} entre el "
            "libro y el banco."
        )
    ext.cerrado = True
    ext.saldo_libro = res.saldo_libro
    ext.ingresos_pendientes = res.ingresos_pendientes
    ext.egresos_pendientes = res.egresos_pendientes
    ext.cerrado_por = _firma(alcance.actor)
    ext.cerrado_en = ahora_utc()
    for m in pendientes:
        session.add(PendienteModel(extracto_id=ext.id, movimiento_id=m.id))
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.cerrada",
        "extracto",
        str(ext.id),
        {
            "saldo_libro": str(res.saldo_libro),
            "saldo_extracto": str(res.saldo_extracto),
            "pendientes": len(pendientes),
        },
    )
    await session.commit()
    return ext


@dataclass(frozen=True, slots=True)
class FilaExtracto:
    extracto: ExtractoModel
    cuenta: CuentaModel
    renglones: int
    sueltos: int


async def listar(
    session: AsyncSession, alcance: Alcance, *, id_cuenta: uuid.UUID | None = None
) -> list[FilaExtracto]:
    await exigir_ve(session, alcance)
    sueltos = func.count(RenglonModel.id).filter(RenglonModel.movimiento_id.is_(None))
    consulta = (
        select(ExtractoModel, CuentaModel, func.count(RenglonModel.id), sueltos)
        .join(CuentaModel, CuentaModel.id == ExtractoModel.cuenta_id)
        .outerjoin(RenglonModel, RenglonModel.extracto_id == ExtractoModel.id)
        .group_by(ExtractoModel.id, CuentaModel.id)
        .order_by(ExtractoModel.cerrado, ExtractoModel.hasta.desc())
        .limit(300)
    )
    if id_cuenta is not None:
        consulta = consulta.where(ExtractoModel.cuenta_id == id_cuenta)
    return [
        FilaExtracto(e, c, int(n), int(s)) for e, c, n, s in (await session.execute(consulta)).all()
    ]
