"""Libro diario, libro mayor y balance de sumas y saldos. Reglas en `domain/asientos.py`.

Quién:
- Registra asientos (a mano o pasando los propuestos de Tesorería) y los anula: un integrante de
  la oficina de Contaduría (la que figura en Gasto → Configuración).
- Consultan: Contaduría, Auditoría, quien tiene el rol «contabilidad» y los administradores.

Todo cambio queda en `auditoria.evento`, en la misma transacción.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import colectores as bancos_colectores
from municipal.modules.bancos.application import contable as bancos_contable
from municipal.modules.bancos.application import parte as bancos_parte
from municipal.modules.bancos.application import servicio as bancos_servicio
from municipal.modules.bancos.application import tarjetas as bancos_tarjetas
from municipal.modules.bancos.application.contable import AsientoMovimiento, OpcionContable
from municipal.modules.bancos.domain.asientos import Asiento as AsientoPropuesto
from municipal.modules.bancos.domain.reglas import ETIQUETA_TIPO, Tipo
from municipal.modules.bancos.infrastructure.models import (
    CobroTarjetaModel,
    ColectorModel,
    MovimientoModel,
    ParteModel,
    ParteMovimientoModel,
    RendicionColectorModel,
)
from municipal.modules.contabilidad.domain.asientos import (
    CERO,
    AsientoInvalido,
    LineaNueva,
    MovimientoMayor,
    RenglonBalance,
    RenglonMayor,
    TotalesBalance,
    contraasiento,
    mayor,
    totales,
    validar_concepto,
    validar_fecha,
    validar_lineas,
)
from municipal.modules.contabilidad.infrastructure.models import (
    AsientoLineaModel,
    AsientoModel,
    CuentaModel,
    NumeradorAsientoModel,
    PartidaModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.gasto.domain.reglas import GastoInvalido, validar_motivo
from municipal.modules.identidad.domain.actor import Permiso
from municipal.modules.tesoreria.application import servicio as tesoreria
from municipal.modules.tesoreria.infrastructure.models import CuentaModel as CuentaBancariaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc

NUMERO_MAXIMO = 999_999
MAXIMO_ASIENTOS_LISTADO = 2000


class NoExiste(LookupError):
    pass


class SinPermisoDiario(PermissionError):
    pass


class Concurrencia(RuntimeError):
    """Otra persona hizo lo mismo al mismo tiempo."""


# --- Acceso ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AccesoDiario:
    ve: bool
    registra: bool


async def acceso(session: AsyncSession, alcance: Alcance) -> AccesoDiario:
    a = await tesoreria.acceso(session, alcance)
    contabilidad = alcance.actor.puede(Permiso.ADMINISTRAR_CONTABILIDAD)
    return AccesoDiario(
        ve=a.es_contaduria or a.es_auditoria or contabilidad or a.configura,
        registra=a.es_contaduria,
    )


async def exigir_ve(session: AsyncSession, alcance: Alcance) -> AccesoDiario:
    a = await acceso(session, alcance)
    if not a.ve:
        raise SinPermisoDiario(
            "El libro diario lo consultan Contaduría, Auditoría y quien tiene el rol de "
            "contabilidad."
        )
    return a


async def exigir_registra(session: AsyncSession, alcance: Alcance) -> AccesoDiario:
    a = await acceso(session, alcance)
    if not a.registra:
        raise SinPermisoDiario("Los asientos los registra un integrante de Contaduría.")
    return a


# --- Cuentas -----------------------------------------------------------------------------------


async def opciones(session: AsyncSession, alcance: Alcance) -> list[OpcionContable]:
    """Cuentas que se pueden usar en un asiento: patrimoniales imputables y partidas activas."""
    await exigir_ve(session, alcance)
    return await bancos_contable._opciones(session)


async def _resolver(
    session: AsyncSession, ids: set[str], exigir_vigente: bool
) -> dict[str, OpcionContable]:
    salida: dict[str, OpcionContable] = {}
    for id_opcion in sorted(ids):
        hallada = await bancos_contable._opcion(session, id_opcion)
        if hallada is None:
            raise NoExiste("Una de las cuentas elegidas no existe: actualizá la página.")
        opcion = hallada[0]
        if exigir_vigente and not opcion.vigente:
            raise AsientoInvalido(
                f"{opcion.codigo} {opcion.nombre}: elegí una cuenta imputable y activa "
                "(o una partida activa)."
            )
        salida[id_opcion] = opcion
    return salida


def _nombre(o: OpcionContable) -> str:
    return f"{o.codigo} {o.nombre}"


def _id_linea(li: AsientoLineaModel) -> str:
    return f"cuenta:{li.cuenta_id}" if li.cuenta_id else f"partida:{li.partida_codigo}"


# --- Registro ----------------------------------------------------------------------------------


async def _siguiente_numero(session: AsyncSession, ejercicio: int) -> int:
    await session.execute(
        pg_insert(NumeradorAsientoModel)
        .values(ejercicio=ejercicio, ultimo=0)
        .on_conflict_do_nothing()
    )
    fila = await session.get(
        NumeradorAsientoModel, ejercicio, with_for_update=True, populate_existing=True
    )
    assert fila is not None
    fila.ultimo += 1
    if fila.ultimo > NUMERO_MAXIMO:
        raise AsientoInvalido("Se agotó la numeración de asientos del ejercicio.")
    return fila.ultimo


async def _registrar(
    session: AsyncSession,
    alcance: Alcance,
    *,
    fecha: date,
    concepto: str,
    lineas: list[LineaNueva],
    origen: str,
    movimiento_id: uuid.UUID | None = None,
    anula_id: uuid.UUID | None = None,
    cobro_tarjeta_id: uuid.UUID | None = None,
    rendicion_colector_id: uuid.UUID | None = None,
    parte_id: uuid.UUID | None = None,
) -> AsientoModel:
    """Valida, numera y agrega el asiento a la sesión (sin commit)."""
    lineas = validar_lineas(lineas)
    # El contraasiento usa las cuentas del original aunque después se hayan dado de baja.
    await _resolver(session, {x.cuenta for x in lineas}, exigir_vigente=origen != "contraasiento")
    ejercicio = fecha.year
    numero = await _siguiente_numero(session, ejercicio)
    ahora = ahora_utc()
    firma = _firma(alcance.actor)
    total = sum((x.debe for x in lineas), CERO)
    asiento = AsientoModel(
        id=uuid.uuid4(),
        ejercicio=ejercicio,
        numero=numero,
        fecha=fecha,
        concepto=concepto,
        origen=origen,
        movimiento_id=movimiento_id,
        anula_id=anula_id,
        cobro_tarjeta_id=cobro_tarjeta_id,
        rendicion_colector_id=rendicion_colector_id,
        parte_id=parte_id,
        total=total,
        anulado=False,
        motivo_anulacion="",
        creado_por=firma,
        creado_en=ahora,
    )
    session.add(asiento)
    await session.flush()
    for orden, li in enumerate(lineas, start=1):
        tipo, _, valor = li.cuenta.partition(":")
        session.add(
            AsientoLineaModel(
                id=uuid.uuid4(),
                asiento_id=asiento.id,
                orden=orden,
                cuenta_id=uuid.UUID(valor) if tipo == "cuenta" else None,
                partida_codigo=valor if tipo == "partida" else None,
                debe=li.debe,
                haber=li.haber,
                detalle=li.detalle,
            )
        )
    _evento(
        session,
        alcance.actor,
        "contabilidad.asiento_registrado",
        "asiento",
        str(asiento.id),
        {
            "ejercicio": ejercicio,
            "numero": numero,
            "fecha": fecha.isoformat(),
            "origen": origen,
            "total": str(total),
            "movimiento_id": str(movimiento_id) if movimiento_id else None,
            "cobro_tarjeta_id": str(cobro_tarjeta_id) if cobro_tarjeta_id else None,
            "rendicion_colector_id": str(rendicion_colector_id) if rendicion_colector_id else None,
            "anula_id": str(anula_id) if anula_id else None,
        },
    )
    return asiento


async def registrar_manual(
    session: AsyncSession,
    alcance: Alcance,
    *,
    fecha: date,
    concepto: str,
    lineas: list[LineaNueva],
) -> AsientoModel:
    await exigir_registra(session, alcance)
    validar_fecha(fecha, _hoy())
    asiento = await _registrar(
        session,
        alcance,
        fecha=fecha,
        concepto=validar_concepto(concepto),
        lineas=lineas,
        origen="manual",
    )
    await session.commit()
    return asiento


async def _lineas_de(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[AsientoLineaModel]]:
    salida: dict[uuid.UUID, list[AsientoLineaModel]] = {i: [] for i in ids}
    if not ids:
        return salida
    for li in (
        await session.execute(
            select(AsientoLineaModel)
            .where(AsientoLineaModel.asiento_id.in_(ids))
            .order_by(AsientoLineaModel.asiento_id, AsientoLineaModel.orden)
        )
    ).scalars():
        salida[li.asiento_id].append(li)
    return salida


async def anular(
    session: AsyncSession, alcance: Alcance, id_asiento: uuid.UUID, motivo: str
) -> AsientoModel:
    """Anula el asiento con un contraasiento de fecha de hoy. Devuelve el contraasiento."""
    await exigir_registra(session, alcance)
    try:
        motivo = validar_motivo(motivo)
    except GastoInvalido as exc:
        raise AsientoInvalido(str(exc)) from exc
    original = await session.get(AsientoModel, id_asiento, with_for_update=True)
    if original is None:
        raise NoExiste("El asiento no existe.")
    if original.origen == "contraasiento":
        raise AsientoInvalido(
            "Un contraasiento no se anula: registrá un asiento nuevo si hace falta."
        )
    if original.anulado:
        raise AsientoInvalido(
            f"El asiento n.º {original.numero}/{original.ejercicio} ya está anulado."
        )
    hoy = _hoy()
    lineas = (await _lineas_de(session, [original.id]))[original.id]
    nuevas = contraasiento(
        [LineaNueva(_id_linea(li), li.debe, li.haber, li.detalle) for li in lineas]
    )
    concepto = f"Anulación del asiento n.º {original.numero}/{original.ejercicio}: {motivo}"
    contra = await _registrar(
        session,
        alcance,
        fecha=max(hoy, original.fecha),
        concepto=concepto[:300],
        lineas=nuevas,
        origen="contraasiento",
        anula_id=original.id,
    )
    original.anulado = True
    original.motivo_anulacion = motivo
    original.anulado_por = _firma(alcance.actor)
    original.anulado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "contabilidad.asiento_anulado",
        "asiento",
        str(original.id),
        {
            "ejercicio": original.ejercicio,
            "numero": original.numero,
            "contraasiento": contra.numero,
            "motivo": motivo,
        },
    )
    await session.commit()
    return contra


# --- Lectura del diario ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LineaLeida:
    cuenta_id: str
    cuenta: str  # «1.1.1.02 Banco San Juan» o «10101010101 INMUEBLES VIGENTE»
    debe: Decimal
    haber: Decimal
    detalle: str


@dataclass(frozen=True, slots=True)
class AsientoLeido:
    asiento: AsientoModel
    lineas: list[LineaLeida]
    anulado_por_numero: str | None  # «15/2026», número del contraasiento que lo anuló
    anula_numero: str | None  # en un contraasiento: el asiento que anula


async def _nombres(session: AsyncSession, lineas: list[AsientoLineaModel]) -> dict[str, str]:
    ids_cuenta = {li.cuenta_id for li in lineas if li.cuenta_id}
    codigos = {li.partida_codigo for li in lineas if li.partida_codigo}
    salida: dict[str, str] = {}
    if ids_cuenta:
        for c in (
            await session.execute(select(CuentaModel).where(CuentaModel.id.in_(ids_cuenta)))
        ).scalars():
            salida[f"cuenta:{c.id}"] = f"{c.codigo} {c.nombre}"
    if codigos:
        for p in (
            await session.execute(select(PartidaModel).where(PartidaModel.codigo.in_(codigos)))
        ).scalars():
            salida[f"partida:{p.codigo}"] = f"{p.codigo} {p.descripcion}"
    return salida


async def _leer(session: AsyncSession, asientos: list[AsientoModel]) -> list[AsientoLeido]:
    lineas = await _lineas_de(session, [a.id for a in asientos])
    nombres = await _nombres(session, [li for ls in lineas.values() for li in ls])
    ids = [a.id for a in asientos]
    relacionados: dict[uuid.UUID, AsientoModel] = {}
    if ids:
        for r in (
            await session.execute(
                select(AsientoModel).where(
                    (AsientoModel.anula_id.in_(ids))
                    | AsientoModel.id.in_([a.anula_id for a in asientos if a.anula_id])
                )
            )
        ).scalars():
            relacionados[r.id] = r
    contra_de = {r.anula_id: r for r in relacionados.values() if r.anula_id}
    salida: list[AsientoLeido] = []
    for a in asientos:
        contra = contra_de.get(a.id)
        anula = relacionados.get(a.anula_id) if a.anula_id else None
        salida.append(
            AsientoLeido(
                asiento=a,
                lineas=[
                    LineaLeida(
                        _id_linea(li),
                        nombres.get(_id_linea(li), _id_linea(li)),
                        li.debe,
                        li.haber,
                        li.detalle,
                    )
                    for li in lineas[a.id]
                ],
                anulado_por_numero=f"{contra.numero}/{contra.ejercicio}" if contra else None,
                anula_numero=f"{anula.numero}/{anula.ejercicio}" if anula else None,
            )
        )
    return salida


def _rango(desde: date, hasta: date) -> None:
    if desde > hasta:
        raise AsientoInvalido("La fecha «desde» no puede ser posterior a «hasta».")


@dataclass(frozen=True, slots=True)
class Diario:
    asientos: list[AsientoLeido]
    debe: Decimal
    haber: Decimal
    recortado: bool  # hubo más asientos que el máximo: achicar el período


async def diario(session: AsyncSession, alcance: Alcance, desde: date, hasta: date) -> Diario:
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    filas = list(
        (
            await session.execute(
                select(AsientoModel)
                .where(AsientoModel.fecha >= desde, AsientoModel.fecha <= hasta)
                .order_by(AsientoModel.fecha, AsientoModel.ejercicio, AsientoModel.numero)
                .limit(MAXIMO_ASIENTOS_LISTADO + 1)
            )
        ).scalars()
    )
    recortado = len(filas) > MAXIMO_ASIENTOS_LISTADO
    filas = filas[:MAXIMO_ASIENTOS_LISTADO]
    leidos = await _leer(session, filas)
    total = sum((a.total for a in filas), CERO)
    return Diario(leidos, total, total, recortado)


async def asiento(session: AsyncSession, alcance: Alcance, id_asiento: uuid.UUID) -> AsientoLeido:
    await exigir_ve(session, alcance)
    a = await session.get(AsientoModel, id_asiento)
    if a is None:
        raise NoExiste("El asiento no existe.")
    return (await _leer(session, [a]))[0]


# --- Asientos propuestos de Tesorería ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Propuesto:
    propuesta: AsientoMovimiento
    en_diario: AsientoModel | None


@dataclass(frozen=True, slots=True)
class Pendientes:
    cuenta: CuentaBancariaModel
    propuestos: list[Propuesto]
    sin_asiento: list[MovimientoModel]
    faltan: list[str]
    # Asientos vigentes de movimientos que Tesorería anuló después: hay que anularlos acá.
    movimiento_anulado: list[AsientoModel]


async def _cuenta_bancaria(session: AsyncSession, id_cuenta: uuid.UUID) -> CuentaBancariaModel:
    c = await session.get(CuentaBancariaModel, id_cuenta)
    if c is None:
        raise NoExiste("La cuenta bancaria no existe.")
    return c


async def en_diario(
    session: AsyncSession, ids_movimiento: list[uuid.UUID]
) -> dict[uuid.UUID, AsientoModel]:
    """El asiento vigente de cada movimiento del banco que ya pasó al diario."""
    if not ids_movimiento:
        return {}
    return {
        a.movimiento_id: a
        for a in (
            await session.execute(
                select(AsientoModel).where(
                    AsientoModel.movimiento_id.in_(ids_movimiento),
                    AsientoModel.anulado.is_(False),
                )
            )
        ).scalars()
        if a.movimiento_id is not None
    }


@dataclass(frozen=True, slots=True)
class AsientoDeMovimiento:
    """El asiento de un movimiento del libro banco, para verlo desde el libro.

    ``estado``: «diario» (ya registrado), «propuesto» (todavía no pasó al diario) o
    «sin_asiento» (``motivo`` dice por qué).
    """

    movimiento: MovimientoModel
    estado: str
    motivo: str
    diario: AsientoLeido | None
    propuesto: AsientoPropuesto | None


async def asiento_de_movimiento(
    session: AsyncSession, alcance: Alcance, id_movimiento: uuid.UUID
) -> AsientoDeMovimiento:
    """Lo ve quien ve el libro banco (Bancos), aunque no consulte el libro diario."""
    try:
        await bancos_servicio.exigir_ve(session, alcance)
    except bancos_servicio.SinPermisoBancos as exc:
        raise SinPermisoDiario(str(exc)) from exc
    mov = await session.get(MovimientoModel, id_movimiento)
    if mov is None:
        raise NoExiste("El movimiento no existe.")
    ya = (await en_diario(session, [mov.id])).get(mov.id)
    if ya is not None:
        leido = (await _leer(session, [ya]))[0]
        motivo = (
            "El movimiento está anulado: Contaduría tiene que anular este asiento."
            if mov.anulado
            else ""
        )
        return AsientoDeMovimiento(mov, "diario", motivo, leido, None)
    if mov.anulado:
        return AsientoDeMovimiento(
            mov, "sin_asiento", "El movimiento está anulado: no lleva asiento.", None, None
        )
    id_parte = (
        await session.execute(
            select(ParteMovimientoModel.parte_id).where(
                ParteMovimientoModel.movimiento_id == mov.id
            )
        )
    ).scalar_one_or_none()
    if id_parte is not None:
        del_parte = (
            await session.execute(
                select(AsientoModel).where(
                    AsientoModel.parte_id == id_parte, AsientoModel.anulado.is_(False)
                )
            )
        ).scalar_one_or_none()
        if del_parte is not None:
            leido = (await _leer(session, [del_parte]))[0]
            return AsientoDeMovimiento(
                mov,
                "diario",
                "Este crédito va dentro del asiento del parte diario de Tesorería.",
                leido,
                None,
            )
        return AsientoDeMovimiento(
            mov,
            "sin_asiento",
            "Este crédito va en el asiento del parte diario de Tesorería, que todavía no pasó "
            "al libro diario.",
            None,
            None,
        )
    p = await bancos_contable.propuestas(session, mov.cuenta_id, mov.fecha, mov.fecha)
    for x in p.asientos:
        if x.movimiento.id == mov.id:
            return AsientoDeMovimiento(mov, "propuesto", "", None, x.asiento)
    motivo = (
        "No lleva asiento propio: es una transferencia recibida de otra cuenta del municipio y el "
        "asiento sale del movimiento de la cuenta que la envió."
        if mov.tipo == Tipo.TRANSFERENCIA_ENTRADA.value
        else "No lleva asiento propio: es una transferencia entre cuentas del municipio sin la "
        "otra cuenta registrada."
    )
    return AsientoDeMovimiento(mov, "sin_asiento", motivo, None, None)


async def pendientes(
    session: AsyncSession, alcance: Alcance, id_cuenta: uuid.UUID, desde: date, hasta: date
) -> Pendientes:
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    cuenta = await _cuenta_bancaria(session, id_cuenta)
    p = await bancos_contable.propuestas(session, id_cuenta, desde, hasta)
    ya = await en_diario(session, [x.movimiento.id for x in p.asientos])
    anulados = list(
        (
            await session.execute(
                select(AsientoModel)
                .join(MovimientoModel, MovimientoModel.id == AsientoModel.movimiento_id)
                .where(
                    MovimientoModel.cuenta_id == id_cuenta,
                    MovimientoModel.anulado.is_(True),
                    AsientoModel.anulado.is_(False),
                )
                .order_by(AsientoModel.ejercicio, AsientoModel.numero)
            )
        ).scalars()
    )
    return Pendientes(
        cuenta,
        [Propuesto(x, ya.get(x.movimiento.id)) for x in p.asientos],
        p.sin_asiento,
        p.faltan,
        anulados,
    )


def concepto_movimiento(cuenta: CuentaBancariaModel, mov: MovimientoModel) -> str:
    partes = [
        f"{bancos_contable.nombre_banco(cuenta)}",
        ETIQUETA_TIPO[Tipo(mov.tipo)],
        mov.concepto,
    ]
    if mov.comprobante:
        partes.append(mov.comprobante)
    return " · ".join(partes)[:300]


async def pasar(
    session: AsyncSession,
    alcance: Alcance,
    id_cuenta: uuid.UUID,
    desde: date,
    hasta: date,
    ids_movimiento: list[uuid.UUID],
) -> list[AsientoModel]:
    """Pasa al diario los asientos propuestos de los movimientos elegidos.

    Las líneas se vuelven a armar acá, desde el libro banco y los vínculos vigentes: no se toman
    del navegador. Solo pasan asientos completos (todas las cuentas vinculadas) y balanceados;
    la fecha del asiento es la del movimiento.
    """
    await exigir_registra(session, alcance)
    _rango(desde, hasta)
    if not ids_movimiento:
        raise AsientoInvalido("Elegí al menos un movimiento para pasar al diario.")
    cuenta = await _cuenta_bancaria(session, id_cuenta)
    p = await bancos_contable.propuestas(session, id_cuenta, desde, hasta)
    por_id = {x.movimiento.id: x for x in p.asientos}
    elegidos = list(dict.fromkeys(ids_movimiento))
    faltantes = [i for i in elegidos if i not in por_id]
    if faltantes:
        raise AsientoInvalido(
            "Algún movimiento ya no está en el período o fue anulado: actualizá la página."
        )
    ya = await en_diario(session, elegidos)
    if ya:
        nums = ", ".join(f"{a.numero}/{a.ejercicio}" for a in ya.values())
        raise AsientoInvalido(f"Algún movimiento ya está en el diario (asiento {nums}).")
    hoy = _hoy()
    salida: list[AsientoModel] = []
    for i in sorted(
        elegidos, key=lambda x: (por_id[x].movimiento.fecha, por_id[x].movimiento.creado_en)
    ):
        x = por_id[i]
        mov = x.movimiento
        if not x.asiento.completo and not x.asiento.faltan and x.asiento.aviso:
            raise AsientoInvalido(
                f"{formatear_pesos(mov.importe)} del {mov.fecha:%d/%m/%Y} ({mov.concepto}): "
                f"{x.asiento.aviso}"
            )
        if not x.asiento.completo:
            que = ", ".join(x.asiento.faltan) or "el asiento no balancea"
            raise AsientoInvalido(
                f"{formatear_pesos(mov.importe)} del {mov.fecha:%d/%m/%Y} ({mov.concepto}): "
                f"falta vincular {que} en Tesorería → Configuración."
            )
        validar_fecha(mov.fecha, hoy)
        lineas = [
            LineaNueva(li.cuenta.id, li.debe, li.haber, li.que)  # type: ignore[union-attr]
            for li in x.asiento.lineas
        ]
        salida.append(
            await _registrar(
                session,
                alcance,
                fecha=mov.fecha,
                concepto=concepto_movimiento(cuenta, mov),
                lineas=_juntar(lineas),
                origen="banco",
                movimiento_id=mov.id,
            )
        )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Concurrencia(
            "Otra persona pasó alguno de estos movimientos al mismo tiempo: actualizá la página."
        ) from exc
    return salida


@dataclass(frozen=True, slots=True)
class CobroPropuesto:
    cobro: CobroTarjetaModel
    asiento: AsientoPropuesto
    en_diario: AsientoModel | None


@dataclass(frozen=True, slots=True)
class PendientesTarjetas:
    propuestos: list[CobroPropuesto]
    faltan: list[str]
    # Asientos vigentes de cobros que Tesorería anuló después: hay que anularlos acá.
    cobro_anulado: list[AsientoModel]


async def pendientes_tarjetas(
    session: AsyncSession, alcance: Alcance, desde: date, hasta: date
) -> PendientesTarjetas:
    """Asientos propuestos de los cobros con tarjeta del período (ver `bancos/.../tarjetas.py`)."""
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    cobros = await bancos_tarjetas.cobros_para_diario(session, desde, hasta)
    ya = await bancos_tarjetas.en_diario_cobros(session, [c.id for c, _ in cobros])
    faltan: list[str] = []
    for _, a in cobros:
        for f in a.faltan:
            if f not in faltan:
                faltan.append(f)
    anulados = list(
        (
            await session.execute(
                select(AsientoModel)
                .join(CobroTarjetaModel, CobroTarjetaModel.id == AsientoModel.cobro_tarjeta_id)
                .where(CobroTarjetaModel.anulado.is_(True), AsientoModel.anulado.is_(False))
                .order_by(AsientoModel.ejercicio, AsientoModel.numero)
            )
        ).scalars()
    )
    return PendientesTarjetas(
        [CobroPropuesto(c, a, ya.get(c.id)) for c, a in cobros], faltan, anulados
    )


async def pasar_tarjetas(
    session: AsyncSession,
    alcance: Alcance,
    desde: date,
    hasta: date,
    ids_cobro: list[uuid.UUID],
) -> list[AsientoModel]:
    """Pasa al diario los asientos de los cobros con tarjeta elegidos. Como en `pasar`, las
    líneas se arman acá, desde los cobros y los vínculos vigentes."""
    await exigir_registra(session, alcance)
    _rango(desde, hasta)
    if not ids_cobro:
        raise AsientoInvalido("Elegí al menos un cobro para pasar al diario.")
    cobros = {
        c.id: (c, a) for c, a in await bancos_tarjetas.cobros_para_diario(session, desde, hasta)
    }
    elegidos = list(dict.fromkeys(ids_cobro))
    if any(i not in cobros for i in elegidos):
        raise AsientoInvalido(
            "Algún cobro ya no está en el período o fue anulado: actualizá la página."
        )
    ya = await bancos_tarjetas.en_diario_cobros(session, elegidos)
    if ya:
        nums = ", ".join(f"{a.numero}/{a.ejercicio}" for a in ya.values())
        raise AsientoInvalido(f"Algún cobro ya está en el diario (asiento {nums}).")
    hoy = _hoy()
    salida: list[AsientoModel] = []
    for i in sorted(elegidos, key=lambda x: (cobros[x][0].fecha, cobros[x][0].creado_en)):
        cobro, asiento = cobros[i]
        if not asiento.completo:
            que = ", ".join(asiento.faltan) or "el asiento no balancea"
            raise AsientoInvalido(
                f"Cobro con tarjeta de {formatear_pesos(cobro.importe)} del "
                f"{cobro.fecha:%d/%m/%Y}: falta vincular {que} en Tesorería → Configuración."
            )
        validar_fecha(cobro.fecha, hoy)
        lineas = [
            LineaNueva(li.cuenta.id, li.debe, li.haber, li.que)  # type: ignore[union-attr]
            for li in asiento.lineas
        ]
        salida.append(
            await _registrar(
                session,
                alcance,
                fecha=cobro.fecha,
                concepto=bancos_tarjetas.describir_cobro(cobro),
                lineas=_juntar(lineas),
                origen="tarjeta",
                cobro_tarjeta_id=cobro.id,
            )
        )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Concurrencia(
            "Otra persona pasó alguno de estos cobros al mismo tiempo: actualizá la página."
        ) from exc
    return salida


@dataclass(frozen=True, slots=True)
class RendicionPropuesta:
    rendicion: RendicionColectorModel
    colector: ColectorModel
    asiento: AsientoPropuesto
    en_diario: AsientoModel | None


@dataclass(frozen=True, slots=True)
class PendientesColectores:
    propuestos: list[RendicionPropuesta]
    faltan: list[str]
    # Asientos vigentes de rendiciones que Tesorería anuló después: hay que anularlos acá.
    rendicion_anulada: list[AsientoModel]


async def pendientes_colectores(
    session: AsyncSession, alcance: Alcance, desde: date, hasta: date
) -> PendientesColectores:
    """Asientos de las rendiciones de colectores en efectivo o con tarjeta (las depositadas
    salen con el libro banco de su cuenta)."""
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    filas = await bancos_colectores.rendiciones_para_diario(session, desde, hasta)
    ya = await bancos_colectores.en_diario_rendiciones(session, [r.id for r, _, _ in filas])
    faltan: list[str] = []
    for _, _, a in filas:
        for f in a.faltan:
            if f not in faltan:
                faltan.append(f)
    anulados = list(
        (
            await session.execute(
                select(AsientoModel)
                .join(
                    RendicionColectorModel,
                    RendicionColectorModel.id == AsientoModel.rendicion_colector_id,
                )
                .where(RendicionColectorModel.anulado.is_(True), AsientoModel.anulado.is_(False))
                .order_by(AsientoModel.ejercicio, AsientoModel.numero)
            )
        ).scalars()
    )
    return PendientesColectores(
        [RendicionPropuesta(r, c, a, ya.get(r.id)) for r, c, a in filas], faltan, anulados
    )


async def pasar_colectores(
    session: AsyncSession,
    alcance: Alcance,
    desde: date,
    hasta: date,
    ids_rendicion: list[uuid.UUID],
) -> list[AsientoModel]:
    """Pasa al diario los asientos de las rendiciones elegidas (armados acá, como en `pasar`)."""
    await exigir_registra(session, alcance)
    _rango(desde, hasta)
    if not ids_rendicion:
        raise AsientoInvalido("Elegí al menos una rendición para pasar al diario.")
    filas = {
        r.id: (r, c, a)
        for r, c, a in await bancos_colectores.rendiciones_para_diario(session, desde, hasta)
    }
    elegidos = list(dict.fromkeys(ids_rendicion))
    if any(i not in filas for i in elegidos):
        raise AsientoInvalido(
            "Alguna rendición ya no está en el período o fue anulada: actualizá la página."
        )
    ya = await bancos_colectores.en_diario_rendiciones(session, elegidos)
    if ya:
        nums = ", ".join(f"{a.numero}/{a.ejercicio}" for a in ya.values())
        raise AsientoInvalido(f"Alguna rendición ya está en el diario (asiento {nums}).")
    hoy = _hoy()
    salida: list[AsientoModel] = []
    for i in sorted(elegidos, key=lambda x: (filas[x][0].fecha, filas[x][0].creado_en)):
        rend, col, asiento = filas[i]
        if not asiento.completo:
            que = ", ".join(asiento.faltan) or "el asiento no balancea"
            raise AsientoInvalido(
                f"Rendición de {formatear_pesos(rend.importe)} del {rend.fecha:%d/%m/%Y}: "
                f"falta vincular {que} en Tesorería → Configuración."
            )
        validar_fecha(rend.fecha, hoy)
        lineas = [
            LineaNueva(li.cuenta.id, li.debe, li.haber, li.que)  # type: ignore[union-attr]
            for li in asiento.lineas
        ]
        salida.append(
            await _registrar(
                session,
                alcance,
                fecha=rend.fecha,
                concepto=bancos_colectores.describir_rendicion(rend, col),
                lineas=_juntar(lineas),
                origen="colector",
                rendicion_colector_id=rend.id,
            )
        )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Concurrencia(
            "Otra persona pasó alguna de estas rendiciones al mismo tiempo: actualizá la página."
        ) from exc
    return salida


@dataclass(frozen=True, slots=True)
class PartePropuesto:
    parte: bancos_parte.ParteLeido
    en_diario: AsientoModel | None


@dataclass(frozen=True, slots=True)
class PendientesPartes:
    propuestos: list[PartePropuesto]
    faltan: list[str]
    # Asientos vigentes de partes que Tesorería anuló después: hay que anularlos acá.
    parte_anulado: list[AsientoModel]


async def pendientes_partes(
    session: AsyncSession, alcance: Alcance, desde: date, hasta: date
) -> PendientesPartes:
    """Asientos de los partes de transferencias y QR del período."""
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    filas = await bancos_parte.partes_para_diario(session, desde, hasta)
    ya = await bancos_parte.en_diario_partes(session, [x.parte.id for x in filas])
    faltan: list[str] = []
    for x in filas:
        for f in x.asiento.faltan:
            if f not in faltan:
                faltan.append(f)
    anulados = list(
        (
            await session.execute(
                select(AsientoModel)
                .join(ParteModel, ParteModel.id == AsientoModel.parte_id)
                .where(ParteModel.anulado.is_(True), AsientoModel.anulado.is_(False))
                .order_by(AsientoModel.ejercicio, AsientoModel.numero)
            )
        ).scalars()
    )
    return PendientesPartes(
        [PartePropuesto(x, ya.get(x.parte.id)) for x in filas], faltan, anulados
    )


async def pasar_partes(
    session: AsyncSession,
    alcance: Alcance,
    desde: date,
    hasta: date,
    ids_parte: list[uuid.UUID],
) -> list[AsientoModel]:
    """Pasa al diario los asientos de los partes elegidos (solo los que ya cierran)."""
    await exigir_registra(session, alcance)
    _rango(desde, hasta)
    if not ids_parte:
        raise AsientoInvalido("Elegí al menos un parte para pasar al diario.")
    filas = {x.parte.id: x for x in await bancos_parte.partes_para_diario(session, desde, hasta)}
    elegidos = list(dict.fromkeys(ids_parte))
    if any(i not in filas for i in elegidos):
        raise AsientoInvalido(
            "Algún parte ya no está en el período o fue anulado: actualizá la página."
        )
    ya = await bancos_parte.en_diario_partes(session, elegidos)
    if ya:
        nums = ", ".join(f"{a.numero}/{a.ejercicio}" for a in ya.values())
        raise AsientoInvalido(f"Algún parte ya está en el diario (asiento {nums}).")
    hoy = _hoy()
    salida: list[AsientoModel] = []
    for i in sorted(elegidos, key=lambda x: (filas[x].parte.fecha, filas[x].parte.creado_en)):
        x = filas[i]
        asiento = x.asiento
        if not asiento.completo:
            if asiento.aviso:
                que = asiento.aviso
            elif asiento.faltan:
                que = f"falta vincular {', '.join(asiento.faltan)} en Tesorería → Configuración."
            else:
                que = "el asiento no balancea."
            raise AsientoInvalido(f"Parte del {x.parte.fecha:%d/%m/%Y}: {que}")
        validar_fecha(x.parte.fecha, hoy)
        lineas = [
            LineaNueva(li.cuenta.id, li.debe, li.haber, li.que)  # type: ignore[union-attr]
            for li in asiento.lineas
        ]
        salida.append(
            await _registrar(
                session,
                alcance,
                fecha=x.parte.fecha,
                concepto=bancos_parte.describir_parte(x.parte, x.cuenta),
                lineas=_juntar(lineas),
                origen="parte",
                parte_id=x.parte.id,
            )
        )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise Concurrencia(
            "Otra persona pasó alguno de estos partes al mismo tiempo: actualizá la página."
        ) from exc
    return salida


def _juntar(lineas: list[LineaNueva]) -> list[LineaNueva]:
    """Una cuenta vinculada dos veces del mismo lado (por ejemplo, dos retenciones a la misma
    cuenta) se suma en una línea."""
    salida: dict[tuple[str, bool], LineaNueva] = {}
    for li in lineas:
        clave = (li.cuenta, li.debe > CERO)
        previa = salida.get(clave)
        if previa is None:
            salida[clave] = li
        else:
            detalle = f"{previa.detalle}; {li.detalle}"[:200]
            salida[clave] = LineaNueva(
                li.cuenta, previa.debe + li.debe, previa.haber + li.haber, detalle
            )
    return list(salida.values())


# --- Libro mayor -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RenglonMayorLeido:
    renglon: RenglonMayor
    asiento: AsientoModel
    detalle: str


@dataclass(frozen=True, slots=True)
class Mayor:
    cuenta: OpcionContable
    saldo_anterior: Decimal
    renglones: list[RenglonMayorLeido]
    debe: Decimal
    haber: Decimal
    saldo_final: Decimal


def _filtro_cuenta(id_opcion: str):  # type: ignore[no-untyped-def]
    tipo, _, valor = id_opcion.partition(":")
    if tipo == "cuenta":
        return AsientoLineaModel.cuenta_id == uuid.UUID(valor)
    return AsientoLineaModel.partida_codigo == valor


async def libro_mayor(
    session: AsyncSession, alcance: Alcance, id_opcion: str, desde: date, hasta: date
) -> Mayor:
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    cuenta = (await _resolver(session, {id_opcion}, exigir_vigente=False))[id_opcion]
    filtro = _filtro_cuenta(id_opcion)
    anterior = (
        await session.execute(
            select(func.coalesce(func.sum(AsientoLineaModel.debe - AsientoLineaModel.haber), 0))
            .join(AsientoModel, AsientoModel.id == AsientoLineaModel.asiento_id)
            .where(filtro, AsientoModel.fecha < desde)
        )
    ).scalar_one()
    saldo_anterior = Decimal(anterior).quantize(CERO)
    filas = (
        (
            await session.execute(
                select(AsientoLineaModel, AsientoModel)
                .join(AsientoModel, AsientoModel.id == AsientoLineaModel.asiento_id)
                .where(filtro, AsientoModel.fecha >= desde, AsientoModel.fecha <= hasta)
                .order_by(
                    AsientoModel.fecha,
                    AsientoModel.ejercicio,
                    AsientoModel.numero,
                    AsientoLineaModel.orden,
                )
            )
        )
        .tuples()
        .all()
    )
    movs = [MovimientoMayor(a.fecha, a.numero, li.debe, li.haber) for li, a in filas]
    renglones = mayor(saldo_anterior, movs)
    debe = sum((m.debe for m in movs), CERO)
    haber = sum((m.haber for m in movs), CERO)
    return Mayor(
        cuenta,
        saldo_anterior,
        [RenglonMayorLeido(r, a, li.detalle) for r, (li, a) in zip(renglones, filas, strict=True)],
        debe,
        haber,
        saldo_anterior + debe - haber,
    )


# --- Balance de sumas y saldos -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RenglonBalanceLeido:
    id: str
    codigo: str
    nombre: str
    grupo: str
    renglon: RenglonBalance


@dataclass(frozen=True, slots=True)
class Balance:
    renglones: list[RenglonBalanceLeido]
    totales: TotalesBalance


async def balance(session: AsyncSession, alcance: Alcance, desde: date, hasta: date) -> Balance:
    await exigir_ve(session, alcance)
    _rango(desde, hasta)
    filas = (
        (
            await session.execute(
                select(
                    AsientoLineaModel.cuenta_id,
                    AsientoLineaModel.partida_codigo,
                    func.sum(AsientoLineaModel.debe),
                    func.sum(AsientoLineaModel.haber),
                )
                .join(AsientoModel, AsientoModel.id == AsientoLineaModel.asiento_id)
                .where(AsientoModel.fecha >= desde, AsientoModel.fecha <= hasta)
                .group_by(AsientoLineaModel.cuenta_id, AsientoLineaModel.partida_codigo)
            )
        )
        .tuples()
        .all()
    )
    ids = {f"cuenta:{c}" if c else f"partida:{p}" for c, p, _d, _h in filas}
    opciones_ = await _resolver(session, ids, exigir_vigente=False)
    renglones = [
        RenglonBalanceLeido(
            id=k,
            codigo=opciones_[k].codigo,
            nombre=opciones_[k].nombre,
            grupo=opciones_[k].grupo,
            renglon=RenglonBalance(k, Decimal(d).quantize(CERO), Decimal(h).quantize(CERO)),
        )
        for c, p, d, h in filas
        for k in [f"cuenta:{c}" if c else f"partida:{p}"]
    ]
    renglones.sort(key=lambda r: (r.grupo, r.codigo))
    return Balance(renglones, totales([r.renglon for r in renglones]))
