"""Casos de uso del libro banco (etapa 12). Ver `domain/reglas.py`.

Quién: los movimientos los carga la oficina de Tesorería; la apertura del libro (saldo inicial) y
los días de tolerancia de la conciliación, Tesorería o un administrador. Contaduría y Auditoría
consultan. Todo queda en `auditoria.evento`, en la misma transacción.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import ColumnElement, case, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro
from municipal.modules.bancos.domain.libro_anterior import leer_libro_anterior
from municipal.modules.bancos.domain.planilla import leer_planilla
from municipal.modules.bancos.domain.reglas import (
    SENTIDO,
    BancoInvalido,
    Origen,
    Sentido,
    Tipo,
    leer_importe,
    leer_saldo,
    leer_tipo_manual,
    leer_tolerancia,
    leer_tolerancia_importe,
    validar_comprobante,
    validar_concepto,
)
from municipal.modules.bancos.infrastructure.models import (
    ConfiguracionModel,
    ExtractoModel,
    LibroModel,
    LiquidacionTarjetaModel,
    MovimientoModel,
    ParteModel,
    ParteMovimientoModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.domain.reglas import GastoInvalido, validar_motivo
from municipal.modules.tesoreria.application import servicio as tesoreria
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha


class NoExiste(LookupError):
    pass


class SinPermisoBancos(PermissionError):
    pass


CERO = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class AccesoBancos:
    ve: bool  # Tesorería, Contaduría, Auditoría o un administrador
    opera: bool  # carga movimientos y concilia: la oficina de Tesorería
    administra: bool  # saldo inicial y tolerancia: Tesorería o un administrador
    vincula: bool  # cuentas contables (bancos, tipos, retenciones): Tesorería, Contaduría o admin


async def acceso(session: AsyncSession, alcance: Alcance) -> AccesoBancos:
    a = await tesoreria.acceso(session, alcance)
    return AccesoBancos(
        ve=a.administra or a.es_contaduria or a.es_auditoria,
        opera=a.es_tesoreria,
        administra=a.administra,
        vincula=a.administra or a.es_contaduria,
    )


async def exigir_ve(session: AsyncSession, alcance: Alcance) -> AccesoBancos:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoBancos("Bancos lo consultan Tesorería, Contaduría y Auditoría.")
    return a


async def exigir_opera(session: AsyncSession, alcance: Alcance) -> AccesoBancos:
    a = await acceso(session, alcance)
    if not a.opera:
        raise SinPermisoBancos("Esto lo hace un integrante de la oficina de Tesorería.")
    return a


def _motivo(valor: str) -> str:
    try:
        return validar_motivo(valor)
    except GastoInvalido as exc:
        raise BancoInvalido(str(exc)) from exc


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración de Bancos.")
    return fila


async def fijar_tolerancia(
    session: AsyncSession, alcance: Alcance, dias: int, importe: str | None = None
) -> int:
    """Días de tolerancia para los pares y, si viene, la diferencia máxima de las parejas casi
    iguales (por ejemplo, $ 1)."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos("Esto lo cambia Tesorería o un administrador.")
    cfg = await configuracion(session)
    anterior = {"dias": cfg.tolerancia_dias, "importe": str(cfg.tolerancia_importe)}
    cfg.tolerancia_dias = leer_tolerancia(dias)
    if importe is not None and str(importe).strip():
        cfg.tolerancia_importe = leer_tolerancia_importe(importe)
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "bancos.configuracion",
        "configuracion",
        "1",
        {
            "anterior": anterior,
            "tolerancia_dias": cfg.tolerancia_dias,
            "tolerancia_importe": str(cfg.tolerancia_importe),
        },
    )
    await session.commit()
    return cfg.tolerancia_dias


# --- Saldos ------------------------------------------------------------------------------------


def _con_signo() -> ColumnElement[Decimal]:
    return case(
        (MovimientoModel.sentido == Sentido.INGRESO.value, MovimientoModel.importe),
        else_=-MovimientoModel.importe,
    )


async def saldo_al(session: AsyncSession, libro: LibroModel, hasta: date) -> Decimal:
    """Saldo del libro al final del día `hasta` (los movimientos anteriores al inicio ya están en
    el saldo inicial)."""
    if hasta < libro.fecha_inicio:
        return libro.saldo_inicial
    suma = await session.scalar(
        select(func.coalesce(func.sum(_con_signo()), 0)).where(
            MovimientoModel.cuenta_id == libro.cuenta_id,
            MovimientoModel.anulado.is_(False),
            MovimientoModel.fecha >= libro.fecha_inicio,
            MovimientoModel.fecha <= hasta,
        )
    )
    return libro.saldo_inicial + Decimal(suma or 0)


async def _cuenta(session: AsyncSession, id_cuenta: uuid.UUID) -> CuentaModel:
    cuenta = await session.get(CuentaModel, id_cuenta)
    if cuenta is None:
        raise NoExiste("La cuenta no existe.")
    return cuenta


async def _libro(session: AsyncSession, id_cuenta: uuid.UUID, bloquear: bool = False) -> LibroModel:
    libro = await session.get(
        LibroModel, id_cuenta, with_for_update=bloquear, populate_existing=bloquear
    )
    if libro is None:
        raise BancoInvalido(
            "Primero hay que abrir el libro de la cuenta con su saldo inicial (Tesorería → Bancos)."
        )
    return libro


@dataclass(frozen=True, slots=True)
class ResumenCuenta:
    cuenta: CuentaModel
    libro: LibroModel | None
    saldo: Decimal | None  # hoy
    cheques_sin_debitar: int
    importe_cheques_sin_debitar: Decimal
    extractos_abiertos: list[ExtractoModel]  # del más viejo al más nuevo
    conciliada_hasta: date | None


async def _cheques_sin_debitar(session: AsyncSession, libro: LibroModel) -> tuple[int, Decimal]:
    fila = (
        await session.execute(
            select(func.count(), func.coalesce(func.sum(MovimientoModel.importe), 0)).where(
                MovimientoModel.cuenta_id == libro.cuenta_id,
                MovimientoModel.anulado.is_(False),
                MovimientoModel.fecha >= libro.fecha_inicio,
                MovimientoModel.tipo.in_([Tipo.PAGO.value, Tipo.CHEQUE_ANTERIOR.value]),
                MovimientoModel.comprobante.ilike("cheque%")
                | (MovimientoModel.tipo == Tipo.CHEQUE_ANTERIOR.value),
                MovimientoModel.grupo_id.is_(None),
            )
        )
    ).one()
    return int(fila[0]), Decimal(fila[1])


async def cuentas(session: AsyncSession, alcance: Alcance) -> list[ResumenCuenta]:
    await exigir_ve(session, alcance)
    hoy = _hoy()
    salida = []
    todas = (
        await session.execute(select(CuentaModel).order_by(CuentaModel.banco, CuentaModel.numero))
    ).scalars()
    for c in todas:
        libro = await session.get(LibroModel, c.id)
        abiertos = list(
            (
                await session.execute(
                    select(ExtractoModel)
                    .where(ExtractoModel.cuenta_id == c.id, ExtractoModel.cerrado.is_(False))
                    .order_by(ExtractoModel.desde)
                )
            ).scalars()
        )
        hasta = await session.scalar(
            select(func.max(ExtractoModel.hasta)).where(
                ExtractoModel.cuenta_id == c.id, ExtractoModel.cerrado.is_(True)
            )
        )
        if libro is None:
            salida.append(ResumenCuenta(c, None, None, 0, CERO, abiertos, hasta))
            continue
        n, total = await _cheques_sin_debitar(session, libro)
        salida.append(
            ResumenCuenta(c, libro, await saldo_al(session, libro, hoy), n, total, abiertos, hasta)
        )
    return salida


async def abrir_libro(
    session: AsyncSession,
    alcance: Alcance,
    id_cuenta: uuid.UUID,
    *,
    fecha_inicio: date,
    saldo_inicial: str,
) -> LibroModel:
    """Saldo según el banco a una fecha. Se puede corregir mientras no haya conciliaciones
    cerradas de la cuenta."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos("El saldo inicial lo carga Tesorería o un administrador.")
    cuenta = await _cuenta(session, id_cuenta)
    if fecha_inicio > _hoy():
        raise BancoInvalido("La fecha del saldo inicial no puede ser posterior a hoy.")
    saldo = leer_saldo(saldo_inicial, "el saldo inicial")
    cerradas = await session.scalar(
        select(func.count()).where(
            ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.cerrado.is_(True)
        )
    )
    abiertas = await session.scalar(
        select(func.count()).where(
            ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.cerrado.is_(False)
        )
    )
    if cerradas or abiertas:
        raise BancoInvalido(
            "La cuenta ya tiene conciliaciones: el saldo del libro se corrige desde la "
            "conciliación, mientras no haya ninguna cerrada."
        )
    libro = await session.get(LibroModel, id_cuenta, with_for_update=True)
    anterior: dict[str, str] = {}
    if libro is None:
        libro = LibroModel(cuenta_id=cuenta.id)
        session.add(libro)
    else:
        anterior = {
            "fecha_inicio": str(libro.fecha_inicio),
            "saldo_inicial": str(libro.saldo_inicial),
        }
    libro.fecha_inicio = fecha_inicio
    libro.saldo_inicial = saldo
    libro.actualizado_en = ahora_utc()
    libro.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "bancos.libro",
        "libro",
        str(cuenta.id),
        {"anterior": anterior, "fecha_inicio": str(fecha_inicio), "saldo_inicial": str(saldo)},
    )
    await session.commit()
    return libro


# --- Libro -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaLibro:
    movimiento: MovimientoModel
    saldo: Decimal | None  # None si está anulado
    conciliado: bool


@dataclass(frozen=True, slots=True)
class Libro:
    cuenta: CuentaModel
    libro: LibroModel | None
    desde: date
    hasta: date
    saldo_anterior: Decimal | None
    filas: list[FilaLibro]
    saldo_final: Decimal | None
    ingresos: Decimal
    egresos: Decimal


async def libro(
    session: AsyncSession,
    alcance: Alcance,
    id_cuenta: uuid.UUID,
    *,
    desde: date,
    hasta: date,
) -> Libro:
    await exigir_ve(session, alcance)
    if hasta < desde:
        raise BancoInvalido("La fecha «hasta» no puede ser anterior a «desde».")
    if (hasta - desde).days > 400:
        raise BancoInvalido("Elegí un período de hasta un año.")
    cuenta = await _cuenta(session, id_cuenta)
    lib = await session.get(LibroModel, id_cuenta)
    if lib is None:
        return Libro(cuenta, None, desde, hasta, None, [], None, CERO, CERO)
    inicio = max(desde, lib.fecha_inicio)
    if inicio > lib.fecha_inicio:
        saldo = await saldo_al(session, lib, inicio - timedelta(days=1))
    else:
        saldo = lib.saldo_inicial
    anterior = saldo
    movs = list(
        (
            await session.execute(
                select(MovimientoModel)
                .where(
                    MovimientoModel.cuenta_id == id_cuenta,
                    MovimientoModel.fecha >= inicio,
                    MovimientoModel.fecha <= hasta,
                )
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
            )
        ).scalars()
    )
    conciliados = {m.id for m in movs if m.grupo_id is not None}
    filas = []
    ingresos = egresos = CERO
    for m in movs:
        if m.anulado:
            filas.append(FilaLibro(m, None, False))
            continue
        if m.sentido == Sentido.INGRESO.value:
            saldo += m.importe
            ingresos += m.importe
        else:
            saldo -= m.importe
            egresos += m.importe
        filas.append(FilaLibro(m, saldo, m.id in conciliados))
    return Libro(cuenta, lib, desde, hasta, anterior, filas, saldo, ingresos, egresos)


async def _bloquear_cuenta(session: AsyncSession, id_cuenta: uuid.UUID) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:clave))"),
        {"clave": f"bancos.cuenta.{id_cuenta}"},
    )


async def _exigir_fecha(session: AsyncSession, libro: LibroModel, fecha: date) -> None:
    if fecha > _hoy():
        raise BancoInvalido("La fecha no puede ser posterior a hoy.")
    if fecha < libro.fecha_inicio:
        raise BancoInvalido(
            f"El libro de la cuenta empieza el {formatear_fecha(libro.fecha_inicio)}: la fecha "
            "no puede ser anterior."
        )
    cerrada = await session.scalar(
        select(func.max(ExtractoModel.hasta)).where(
            ExtractoModel.cuenta_id == libro.cuenta_id, ExtractoModel.cerrado.is_(True)
        )
    )
    if cerrada is not None and fecha <= cerrada:
        raise BancoInvalido(
            f"La cuenta está conciliada hasta el {formatear_fecha(cerrada)}: cargá el movimiento "
            "con una fecha posterior."
        )


async def registrar(
    session: AsyncSession,
    alcance: Alcance,
    id_cuenta: uuid.UUID,
    *,
    tipo: str,
    fecha: date,
    importe: str,
    concepto: str,
    comprobante: str,
) -> MovimientoModel:
    await exigir_opera(session, alcance)
    cuenta = await _cuenta(session, id_cuenta)
    if not cuenta.activa:
        raise BancoInvalido("La cuenta está dada de baja.")
    t = leer_tipo_manual(tipo)
    await _bloquear_cuenta(session, cuenta.id)
    lib = await _libro(session, cuenta.id)
    await _exigir_fecha(session, lib, fecha)
    mov = registro.nuevo(
        cuenta_id=cuenta.id,
        fecha=fecha,
        tipo=t,
        importe=leer_importe(importe),
        concepto=validar_concepto(concepto),
        comprobante=validar_comprobante(comprobante),
        origen=Origen.MANUAL,
        firma=_firma(alcance.actor),
        ahora=ahora_utc(),
    )
    session.add(mov)
    _evento(
        session,
        alcance.actor,
        "bancos.movimiento",
        "movimiento",
        str(mov.id),
        {"cuenta": str(cuenta.id), "tipo": t.value, "importe": str(mov.importe)},
    )
    await session.commit()
    return mov


async def transferir(
    session: AsyncSession,
    alcance: Alcance,
    *,
    origen: uuid.UUID,
    destino: uuid.UUID,
    fecha: date,
    importe: str,
    concepto: str,
    comprobante: str,
) -> tuple[MovimientoModel, MovimientoModel]:
    """Entre dos cuentas del municipio: egreso en una e ingreso en la otra, juntos."""
    await exigir_opera(session, alcance)
    if origen == destino:
        raise BancoInvalido("Elegí dos cuentas distintas.")
    c_origen = await _cuenta(session, origen)
    c_destino = await _cuenta(session, destino)
    if not c_origen.activa or not c_destino.activa:
        raise BancoInvalido("Una de las cuentas está dada de baja.")
    for c in sorted((origen, destino), key=str):
        await _bloquear_cuenta(session, c)
    l_origen = await _libro(session, origen)
    l_destino = await _libro(session, destino)
    await _exigir_fecha(session, l_origen, fecha)
    await _exigir_fecha(session, l_destino, fecha)
    monto = leer_importe(importe)
    texto = validar_concepto(concepto) if (concepto or "").strip() else ""
    nro = validar_comprobante(comprobante)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    id_sale, id_entra = uuid.uuid4(), uuid.uuid4()
    sale = registro.nuevo(
        id_movimiento=id_sale,
        cuenta_id=origen,
        fecha=fecha,
        tipo=Tipo.TRANSFERENCIA_SALIDA,
        importe=monto,
        concepto=texto or f"Transferencia a {c_destino.banco} n.º {c_destino.numero}",
        comprobante=nro,
        origen=Origen.TRANSFERENCIA,
        firma=firma,
        ahora=ahora,
        par_id=id_entra,
    )
    entra = registro.nuevo(
        id_movimiento=id_entra,
        cuenta_id=destino,
        fecha=fecha,
        tipo=Tipo.TRANSFERENCIA_ENTRADA,
        importe=monto,
        concepto=texto or f"Transferencia desde {c_origen.banco} n.º {c_origen.numero}",
        comprobante=nro,
        origen=Origen.TRANSFERENCIA,
        firma=firma,
        ahora=ahora,
        par_id=id_sale,
    )
    session.add_all([sale, entra])
    _evento(
        session,
        alcance.actor,
        "bancos.transferencia",
        "movimiento",
        str(sale.id),
        {"origen": str(origen), "destino": str(destino), "importe": str(monto)},
    )
    await session.commit()
    return sale, entra


async def anular(
    session: AsyncSession, alcance: Alcance, id_movimiento: uuid.UUID, *, motivo: str
) -> MovimientoModel:
    """Solo los cargados en Bancos: los pagos se anulan desde el pago y los depósitos desde la
    caja. Una transferencia entre cuentas se anula entera."""
    await exigir_opera(session, alcance)
    mov = await session.get(MovimientoModel, id_movimiento, with_for_update=True)
    if mov is None:
        raise NoExiste("El movimiento no existe.")
    if mov.anulado:
        raise BancoInvalido("El movimiento ya está anulado.")
    if mov.origen == Origen.PAGO.value:
        raise BancoInvalido(
            "Es un pago a un proveedor: se anula desde el pago, en el pedido de compra."
        )
    if mov.origen == Origen.CAJA.value:
        raise BancoInvalido("Es un depósito de la caja: se anula desde la caja.")
    if mov.origen == Origen.COLECTOR.value:
        raise BancoInvalido(
            "Es la rendición de un colector: se anula desde Tesorería → Colectores."
        )
    en_parte = await session.scalar(
        select(ParteModel.fecha)
        .join(ParteMovimientoModel, ParteMovimientoModel.parte_id == ParteModel.id)
        .where(ParteMovimientoModel.movimiento_id == mov.id)
    )
    if en_parte is not None:
        raise BancoInvalido(
            f"Está confirmado en el parte de Tesorería del {en_parte:%d/%m/%Y}: quitalo de ese "
            "parte primero."
        )
    m = _motivo(motivo)
    movs = [mov]
    if mov.par_id is not None:
        par = await session.get(MovimientoModel, mov.par_id, with_for_update=True)
        if par is not None and not par.anulado:
            movs.append(par)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    for x in movs:
        try:
            await registro.anular(session, x, motivo=m, firma=firma, ahora=ahora)
        except registro.MovimientoConciliado as exc:
            raise BancoInvalido(str(exc)) from exc
    # Las liquidaciones de tarjeta de una acreditación anulada quedan libres para otra.
    await session.execute(
        update(LiquidacionTarjetaModel)
        .where(LiquidacionTarjetaModel.movimiento_id == mov.id)
        .values(movimiento_id=None)
    )
    _evento(
        session,
        alcance.actor,
        "bancos.movimiento.anulado",
        "movimiento",
        str(mov.id),
        {"motivo": m, "importe": str(mov.importe), "par": str(mov.par_id or "")},
    )
    await session.commit()
    return mov


def describir(mov: MovimientoModel) -> str:
    signo = "+" if SENTIDO[Tipo(mov.tipo)] == Sentido.INGRESO else "−"
    return f"{formatear_fecha(mov.fecha)} {mov.concepto} {signo}{formatear_pesos(mov.importe)}"


# --- Libro banco del sistema anterior ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LibroImportado:
    importados: int
    repetidos: int  # ya estaban (de una importación anterior): no se duplican
    ingresos: Decimal
    egresos: Decimal


async def importar_libro(
    session: AsyncSession, alcance: Alcance, id_cuenta: uuid.UUID, *, xlsx: str
) -> LibroImportado:
    """Carga en el libro los movimientos del Excel que exporta el sistema anterior. Todo o nada.

    Se pueden importar varias veces (por ejemplo, cada mes): lo que ya está, con la misma fecha,
    comprobante, sentido e importe, no se vuelve a cargar, aunque se haya anulado.
    """
    await exigir_opera(session, alcance)
    cuenta = await _cuenta(session, id_cuenta)
    if not cuenta.activa:
        raise BancoInvalido("La cuenta está dada de baja.")
    try:
        datos = base64.b64decode(xlsx, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BancoInvalido("No se pudo leer el archivo de Excel.") from exc
    leidos = leer_libro_anterior(leer_planilla(datos))
    await _bloquear_cuenta(session, cuenta.id)
    lib = await _libro(session, cuenta.id)
    cerrada = await session.scalar(
        select(func.max(ExtractoModel.hasta)).where(
            ExtractoModel.cuenta_id == cuenta.id, ExtractoModel.cerrado.is_(True)
        )
    )
    hoy = _hoy()
    for r in leidos:
        if r.fecha > hoy:
            raise BancoInvalido(f"Fila {r.fila}: la fecha no puede ser posterior a hoy.")
        if r.fecha < lib.fecha_inicio:
            raise BancoInvalido(
                f"Fila {r.fila}: el libro de la cuenta empieza el "
                f"{formatear_fecha(lib.fecha_inicio)} y el movimiento es del "
                f"{formatear_fecha(r.fecha)}. Abrí el libro con el saldo a una fecha anterior."
            )
        if cerrada is not None and r.fecha <= cerrada:
            raise BancoInvalido(
                f"Fila {r.fila}: la cuenta está conciliada hasta el {formatear_fecha(cerrada)}."
            )
    existentes = {
        (m.fecha, m.comprobante, m.sentido, m.importe)
        for m in (
            await session.execute(
                select(MovimientoModel).where(
                    MovimientoModel.cuenta_id == cuenta.id,
                    MovimientoModel.origen == Origen.IMPORTADO.value,
                    MovimientoModel.fecha >= min(r.fecha for r in leidos),
                    MovimientoModel.fecha <= max(r.fecha for r in leidos),
                )
            )
        ).scalars()
    }
    firma, ahora = _firma(alcance.actor), ahora_utc()
    nuevos, repetidos = [], 0
    for r in leidos:
        if (r.fecha, r.comprobante, r.sentido.value, r.importe) in existentes:
            repetidos += 1
            continue
        tipo = Tipo.INGRESO_ANTERIOR if r.sentido == Sentido.INGRESO else Tipo.EGRESO_ANTERIOR
        nuevos.append(
            registro.nuevo(
                cuenta_id=cuenta.id,
                fecha=r.fecha,
                tipo=tipo,
                importe=r.importe,
                concepto=r.concepto,
                comprobante=r.comprobante,
                origen=Origen.IMPORTADO,
                firma=firma,
                ahora=ahora,
            )
        )
    session.add_all(nuevos)
    resultado = LibroImportado(
        len(nuevos),
        repetidos,
        sum((m.importe for m in nuevos if m.sentido == Sentido.INGRESO.value), CERO),
        sum((m.importe for m in nuevos if m.sentido == Sentido.EGRESO.value), CERO),
    )
    _evento(
        session,
        alcance.actor,
        "bancos.libro.importado",
        "cuenta",
        str(cuenta.id),
        {
            "importados": resultado.importados,
            "repetidos": repetidos,
            "ingresos": str(resultado.ingresos),
            "egresos": str(resultado.egresos),
        },
    )
    await session.commit()
    return resultado
