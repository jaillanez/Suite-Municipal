"""Conciliación bancaria (etapa 14). Ver `domain/reglas.py`.

La hace la oficina de Tesorería, por cuenta y período: carga el extracto (saldos y renglones), el
sistema propone los pares con el libro, Tesorería confirma o elige a mano, registra en el libro lo
que solo está en el banco y cierra. Una conciliación cerrada no se modifica.

Una cuenta puede tener varios períodos abiertos a la vez, sin superponerse. Se cierran en orden,
del más viejo al más nuevo, porque cada uno parte del saldo final del anterior.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import case, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.bancos.application import registro
from municipal.modules.bancos.application.canales import activos as canales_activos
from municipal.modules.bancos.application.canales import canal_activo
from municipal.modules.bancos.application.comision_lotes import (
    ComisionLote,
    comisiones_por_lote,
)
from municipal.modules.bancos.application.servicio import (
    CERO,
    NoExiste,
    SinPermisoBancos,
    _bloquear_cuenta,
    _cuenta,
    _libro,
    _motivo,
    acceso,
    configuracion,
    exigir_opera,
    exigir_ve,
    saldo_al,
)
from municipal.modules.bancos.domain.anulaciones import Asiento, aparear_anulaciones
from municipal.modules.bancos.domain.correo import INICIO_ADJUNTO, tipo_real
from municipal.modules.bancos.domain.diferencias import leer_nota
from municipal.modules.bancos.domain.especies import Especie
from municipal.modules.bancos.domain.libro_anterior import es_comision_bancaria
from municipal.modules.bancos.domain.pdf import texto_pdf
from municipal.modules.bancos.domain.planilla import leer_planilla
from municipal.modules.bancos.domain.recaudacion import (
    Acredita,
    Canal,
    Clase,
    Clasificado,
    RenglonBanco,
    aparear_por_porcentaje,
    canal_del_libro,
    clasificar,
    coincide_comision,
    leer_bruto,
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
    _normalizar,
    con_signo,
    cuenta_del_encabezado,
    leer_extracto,
    leer_filas,
    leer_importe_firmado,
    leer_saldo,
    proponer_casi_iguales,
    proponer_grupos,
    proponer_pares,
    resumir,
    transferencia_propia,
    validar_comprobante,
    validar_concepto,
    validar_grupo,
    validar_periodo,
)
from municipal.modules.bancos.domain.resumen_banco import elegir, leer_resumenes, solo_digitos
from municipal.modules.bancos.domain.resumen_bbva import es_resumen_bbva, leer_resumen_bbva
from municipal.modules.bancos.domain.resumen_nacion import (
    es_resumen_nacion,
    es_ultimos_movimientos_nacion,
    leer_resumenes_nacion,
    leer_ultimos_movimientos_nacion,
)
from municipal.modules.bancos.domain.resumen_santander import (
    es_resumen_santander,
    leer_resumenes_santander,
)
from municipal.modules.bancos.infrastructure.models import (
    CanalModel,
    CorreoAdjuntoModel,
    CorreoMensajeModel,
    DepositoAnteriorModel,
    ExtractoModel,
    GrupoModel,
    LibroModel,
    MovimientoModel,
    PendienteModel,
    RenglonModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.tesoreria.infrastructure.models import ConfiguracionModel as TesoreriaConfig
from municipal.modules.tesoreria.infrastructure.models import CuentaModel
from municipal.shared.domain.dinero import formatear_pesos
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha

# Lo que se puede registrar en el libro desde un renglón del extracto, según su signo.
TIPOS_DESDE_RENGLON: dict[Sentido, tuple[Tipo, ...]] = {
    Sentido.INGRESO: (
        Tipo.RECAUDACION,
        Tipo.TRANSFERENCIA_RECIBIDA,
        Tipo.CREDITO_BANCARIO,
        Tipo.DEPOSITO,
    ),
    Sentido.EGRESO: (Tipo.DEBITO_BANCARIO, Tipo.COMISION_RECAUDACION),
}
TIPOS_CON_CANAL = (Tipo.RECAUDACION, Tipo.COMISION_RECAUDACION)
# Cómo se nombra el grupo de las comisiones del banco conciliadas por el total del mes: es el que
# tiene diferencia y no tiene canal.
COMISIONES_DEL_MES = "Comisiones del banco"
DIFERENCIAS_REVISADAS = "Diferencias revisadas"
TIPOS_AJUSTE = (Tipo.AJUSTE_INGRESO.value, Tipo.AJUSTE_EGRESO.value)
# El banco puede acreditar lo cobrado por un canal en varios lotes y unos días después: dentro de un
# mismo canal se buscan sumas exactas hasta esta distancia.
DIAS_CANAL = 10
MOTIVO_AJUSTE = "Se deshizo la conciliación de la pareja casi igual."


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


# --- Varios períodos de la misma cuenta --------------------------------------------------------


def _periodo(ext: ExtractoModel) -> str:
    return f"del {formatear_fecha(ext.desde)} al {formatear_fecha(ext.hasta)}"


async def _conciliada_hasta(session: AsyncSession, id_cuenta: uuid.UUID) -> date | None:
    ultima: date | None = await session.scalar(
        select(func.max(ExtractoModel.hasta)).where(
            ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.cerrado.is_(True)
        )
    )
    return ultima


async def _pegado_antes(
    session: AsyncSession, id_cuenta: uuid.UUID, desde: date
) -> ExtractoModel | None:
    """El período que termina justo el día anterior, abierto o cerrado."""
    ext: ExtractoModel | None = await session.scalar(
        select(ExtractoModel).where(
            ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.hasta == desde - timedelta(days=1)
        )
    )
    return ext


async def _pegado_despues(
    session: AsyncSession, id_cuenta: uuid.UUID, hasta: date
) -> ExtractoModel | None:
    """El período que empieza justo el día siguiente."""
    ext: ExtractoModel | None = await session.scalar(
        select(ExtractoModel).where(
            ExtractoModel.cuenta_id == id_cuenta, ExtractoModel.desde == hasta + timedelta(days=1)
        )
    )
    return ext


def _exigir_saldo_inicial(anterior: ExtractoModel | None, saldo_inicial: Decimal) -> None:
    if anterior is not None and saldo_inicial != anterior.saldo_final:
        raise BancoInvalido(
            f"El saldo inicial tiene que ser el saldo final del extracto anterior, "
            f"{_periodo(anterior)} ({formatear_pesos(anterior.saldo_final)})."
        )


async def _abiertos_antes(session: AsyncSession, ext: ExtractoModel) -> list[ExtractoModel]:
    """Los períodos anteriores de la cuenta que siguen abiertos, del más viejo al más nuevo."""
    return list(
        (
            await session.execute(
                select(ExtractoModel)
                .where(
                    ExtractoModel.cuenta_id == ext.cuenta_id,
                    ExtractoModel.cerrado.is_(False),
                    ExtractoModel.hasta < ext.desde,
                )
                .order_by(ExtractoModel.desde)
            )
        ).scalars()
    )


async def _huecos_antes(
    session: AsyncSession, ext: ExtractoModel, lib: LibroModel
) -> list[tuple[date, date]]:
    """Fechas del libro anteriores al período que no están en ninguna conciliación."""
    periodos = (
        await session.execute(
            select(ExtractoModel.desde, ExtractoModel.hasta)
            .where(ExtractoModel.cuenta_id == ext.cuenta_id, ExtractoModel.hasta < ext.desde)
            .order_by(ExtractoModel.desde)
        )
    ).all()
    huecos = []
    sigue = lib.fecha_inicio
    for desde, hasta in [*((d, h) for d, h in periodos), (ext.desde, ext.hasta)]:
        if desde > sigue:
            huecos.append((sigue, desde - timedelta(days=1)))
        sigue = max(sigue, hasta + timedelta(days=1))
    return huecos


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
    cerrada = await _conciliada_hasta(session, cuenta.id)
    if cerrada is not None and desde <= cerrada:
        raise BancoInvalido(
            f"La cuenta ya está conciliada hasta el {formatear_fecha(cerrada)}: el extracto tiene "
            "que empezar después."
        )
    superpuesto = await session.scalar(
        select(ExtractoModel)
        .where(
            ExtractoModel.cuenta_id == cuenta.id,
            ExtractoModel.desde <= hasta,
            ExtractoModel.hasta >= desde,
        )
        .order_by(ExtractoModel.desde)
        .limit(1)
    )
    if superpuesto is not None:
        raise BancoInvalido(
            f"La cuenta ya tiene en curso la conciliación {_periodo(superpuesto)}: elegí un "
            "período que no se superponga."
        )
    s_inicial = leer_saldo(saldo_inicial, "el saldo inicial del extracto")
    s_final = leer_saldo(saldo_final, "el saldo final del extracto")
    _exigir_saldo_inicial(await _pegado_antes(session, cuenta.id, desde), s_inicial)
    siguiente = await _pegado_despues(session, cuenta.id, hasta)
    if siguiente is not None and s_final != siguiente.saldo_inicial:
        raise BancoInvalido(
            f"El saldo final tiene que ser el saldo inicial de la conciliación "
            f"{_periodo(siguiente)} ({formatear_pesos(siguiente.saldo_inicial)})."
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
    _exigir_saldo_inicial(await _pegado_antes(session, ext.cuenta_id, ext.desde), s_inicial)
    previo = {"saldo_inicial": str(ext.saldo_inicial), "saldo_final": str(ext.saldo_final)}
    ext.saldo_inicial = s_inicial
    ext.saldo_final = leer_saldo(saldo_final, "el saldo final del extracto")
    # Si el período siguiente ya está abierto, arranca con este saldo: se corrige junto.
    siguiente = await _pegado_despues(session, ext.cuenta_id, ext.hasta)
    if siguiente is not None and siguiente.saldo_inicial != ext.saldo_final:
        _evento(
            session,
            alcance.actor,
            "bancos.conciliacion.saldos",
            "extracto",
            str(siguiente.id),
            {
                "anterior": {"saldo_inicial": str(siguiente.saldo_inicial)},
                "saldo_inicial": str(ext.saldo_final),
                "por_extracto_anterior": str(ext.id),
            },
        )
        siguiente.saldo_inicial = ext.saldo_final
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


async def corregir_saldo_libro(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    saldo_visto: str,
    saldo_correcto: str,
    motivo: str,
) -> LibroModel:
    """Corrige el saldo del libro al final del período cambiando el saldo inicial del libro, que es
    lo único que no sale de los movimientos: se mueven por igual todos los períodos de la cuenta.
    Por eso no se puede con una conciliación cerrada, que quedaría con otro saldo.

    ``saldo_visto`` es el que tenía la pantalla: si el libro cambió mientras tanto, se avisa."""
    a = await acceso(session, alcance)
    if not a.administra:
        raise SinPermisoBancos("El saldo del libro lo corrige Tesorería o un administrador.")
    ext = await _extracto(session, id_extracto)
    await _bloquear_cuenta(session, ext.cuenta_id)
    lib = await _libro(session, ext.cuenta_id, bloquear=True)
    cerrada = await _conciliada_hasta(session, ext.cuenta_id)
    if cerrada is not None:
        raise BancoInvalido(
            f"La cuenta ya está conciliada hasta el {formatear_fecha(cerrada)}: cambiar el saldo "
            "inicial del libro cambiaría esos meses. Si falta un movimiento, registralo en el "
            "libro banco con una fecha posterior."
        )
    texto_motivo = _motivo(motivo)
    actual = await saldo_al(session, lib, ext.hasta)
    if leer_saldo(saldo_visto, "el saldo del libro") != actual:
        raise BancoInvalido(
            f"El libro cambió mientras tenías abierta la ventana: ahora da "
            f"{formatear_pesos(actual)}. Actualizá la página y revisalo de nuevo."
        )
    diferencia = leer_saldo(saldo_correcto, "el saldo correcto del libro") - actual
    if diferencia == 0:
        raise BancoInvalido("El saldo que escribiste es el que ya tiene el libro.")
    anterior = lib.saldo_inicial
    lib.saldo_inicial = anterior + diferencia
    lib.actualizado_en = ahora_utc()
    lib.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "bancos.libro.saldo_corregido",
        "libro",
        str(ext.cuenta_id),
        {
            "extracto": str(ext.id),
            "al": str(ext.hasta),
            "saldo_anterior": str(actual),
            "saldo_correcto": str(actual + diferencia),
            "saldo_inicial_anterior": str(anterior),
            "saldo_inicial": str(lib.saldo_inicial),
            "motivo": texto_motivo,
        },
    )
    await session.commit()
    return lib


async def _siguiente_orden(session: AsyncSession, ext: ExtractoModel) -> int:
    ultimo = await session.scalar(
        select(func.max(RenglonModel.orden)).where(RenglonModel.extracto_id == ext.id)
    )
    return int(ultimo or 0) + 1


async def _primer_dia(session: AsyncSession, ext: ExtractoModel) -> date:
    """El banco a veces trae en el resumen movimientos de días anteriores al período (por ejemplo,
    del 30/09 en el de octubre): se aceptan hasta los días de tolerancia de la conciliación."""
    return ext.desde - timedelta(days=(await configuracion(session)).tolerancia_dias)


async def _exigir_en_periodo(session: AsyncSession, ext: ExtractoModel, fecha: date) -> None:
    primero = await _primer_dia(session, ext)
    if not primero <= fecha <= ext.hasta:
        raise BancoInvalido(
            f"La fecha del renglón tiene que estar entre el {formatear_fecha(primero)} y el "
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
    await _exigir_en_periodo(session, ext, fecha)
    r = RenglonModel(
        id=uuid.uuid4(),
        extracto_id=ext.id,
        orden=await _siguiente_orden(session, ext),
        fecha=fecha,
        concepto=validar_concepto(concepto),
        comprobante=validar_comprobante(comprobante),
        importe=leer_importe_firmado(importe),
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


def _base64(valor: str, mensaje: str) -> bytes:
    try:
        return base64.b64decode(valor, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BancoInvalido(mensaje) from exc


async def importar_renglones(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    texto: str = "",
    xlsx: str = "",
    pdf: str = "",
) -> int:
    """Renglones pegados de una planilla, o el archivo del banco (CSV, Excel .xlsx o .xls, o el
    resumen en PDF del Banco San Juan, del BBVA, del Santander o del Banco Nación). Todo o nada."""
    ext, _ = await _abierto(session, alcance, id_extracto)
    que = "Fila"
    if pdf:
        datos = _base64(pdf, "No se pudo leer el PDF.")
        numero = (await _cuenta(session, ext.cuenta_id)).numero
        texto_columnas = texto_pdf(datos)
        resumen = None
        if "MOVIMIENTOS DE CUENTA CORRIENTE" not in texto_columnas:
            plano = texto_pdf(datos, columnas=False)
            if es_resumen_bbva(plano):
                resumen = leer_resumen_bbva(
                    plano, numero_cuenta=numero, desde=ext.desde, hasta=ext.hasta
                )
            elif es_resumen_santander(plano):
                resumen = elegir(
                    leer_resumenes_santander(plano, numero_cuenta=numero),
                    numero_cuenta=numero,
                    desde=ext.desde,
                    hasta=ext.hasta,
                )
            elif es_resumen_nacion(plano):
                resumen = elegir(
                    leer_resumenes_nacion(plano),
                    numero_cuenta=numero,
                    desde=ext.desde,
                    hasta=ext.hasta,
                )
            elif es_ultimos_movimientos_nacion(plano):
                resumen = leer_ultimos_movimientos_nacion(plano, desde=ext.desde, hasta=ext.hasta)
        if resumen is None:
            resumen = elegir(
                leer_resumenes(texto_columnas),
                numero_cuenta=numero,
                desde=ext.desde,
                hasta=ext.hasta,
            )
        if (resumen.saldo_inicial, resumen.saldo_final) != (ext.saldo_inicial, ext.saldo_final):
            raise BancoInvalido(
                f"Según el PDF, del {formatear_fecha(resumen.desde)} al "
                f"{formatear_fecha(resumen.hasta)} el saldo inicial es "
                f"{formatear_pesos(resumen.saldo_inicial)} y el final "
                f"{formatear_pesos(resumen.saldo_final)}; la conciliación tiene "
                f"{formatear_pesos(ext.saldo_inicial)} y {formatear_pesos(ext.saldo_final)}. "
                "Corregí los saldos de la conciliación o subí el PDF que corresponde."
            )
        leidos, que = resumen.renglones, "Renglón"
    elif xlsx:
        filas = leer_planilla(_base64(xlsx, "No se pudo leer el archivo de Excel."))
        leidos = leer_filas(filas)
        de_la_planilla = cuenta_del_encabezado(filas)
        if de_la_planilla:
            numero = (await _cuenta(session, ext.cuenta_id)).numero
            a, b = solo_digitos(de_la_planilla), solo_digitos(numero)
            if a and b and a not in b and b not in a:
                raise BancoInvalido(
                    f"La planilla es de la cuenta {de_la_planilla} y la conciliación es de la "
                    f"cuenta n.º {numero}."
                )
    else:
        leidos = leer_extracto(texto)
    primero = await _primer_dia(session, ext)
    for r in leidos:
        if not primero <= r.fecha <= ext.hasta:
            raise BancoInvalido(
                f"{que} {r.fila}: la fecha {formatear_fecha(r.fecha)} está fuera del período del "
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
    if r.grupo_id is not None:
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
    """Movimientos vigentes del libro hasta el fin del período que no están conciliados."""
    return list(
        (
            await session.execute(
                select(MovimientoModel)
                .where(
                    MovimientoModel.cuenta_id == ext.cuenta_id,
                    MovimientoModel.anulado.is_(False),
                    MovimientoModel.fecha >= lib.fecha_inicio,
                    MovimientoModel.fecha <= ext.hasta,
                    MovimientoModel.grupo_id.is_(None),
                )
                .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
            )
        ).scalars()
    )


async def _del_periodo(
    session: AsyncSession, ext: ExtractoModel, libres: list[MovimientoModel]
) -> list[MovimientoModel]:
    """De los movimientos libres, los que el sistema puede proponer en este período: los de un
    período anterior todavía abierto se dejan para ese (a mano sí se pueden elegir)."""
    antes = await _abiertos_antes(session, ext)
    if not antes:
        return libres
    return [m for m in libres if m.fecha > antes[-1].hasta]


async def _conciliados_despues(
    session: AsyncSession, ext: ExtractoModel, lib: LibroModel
) -> list[MovimientoModel]:
    """Movimientos del libro hasta el fin del período que el banco registró en un período
    posterior, ya conciliados ahí (un cheque de enero que se debitó en febrero). Para este
    período son partidas pendientes, aunque no estén libres."""
    return list(
        (
            await session.execute(
                select(MovimientoModel)
                .join(GrupoModel, GrupoModel.id == MovimientoModel.grupo_id)
                .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
                .where(
                    MovimientoModel.cuenta_id == ext.cuenta_id,
                    MovimientoModel.anulado.is_(False),
                    MovimientoModel.fecha >= lib.fecha_inicio,
                    MovimientoModel.fecha <= ext.hasta,
                    ExtractoModel.desde > ext.hasta,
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


def _agrupar(
    session: AsyncSession,
    ext: ExtractoModel,
    renglones: list[RenglonModel],
    movimientos: list[MovimientoModel],
    *,
    automatico: bool,
    firma: str,
    ahora: datetime,
) -> GrupoModel:
    """Concilia renglones con movimientos ya validados como libres."""
    validar_grupo([r.importe for r in renglones], [_signo(m) for m in movimientos])
    grupo = GrupoModel(
        id=uuid.uuid4(),
        extracto_id=ext.id,
        automatico=automatico,
        conciliado_por=firma,
        conciliado_en=ahora,
    )
    session.add(grupo)
    for r in renglones:
        r.grupo_id = grupo.id
    for m in movimientos:
        m.grupo_id = grupo.id
    return grupo


async def _movimientos_libres(
    session: AsyncSession, ext: ExtractoModel, lib: LibroModel, ids: list[uuid.UUID]
) -> list[MovimientoModel]:
    movs = []
    for id_m in dict.fromkeys(ids):
        mov = await session.get(MovimientoModel, id_m, with_for_update=True)
        if mov is None or mov.cuenta_id != ext.cuenta_id:
            raise NoExiste("El movimiento no existe en el libro de esta cuenta.")
        if mov.anulado:
            raise BancoInvalido("El movimiento está anulado.")
        if not lib.fecha_inicio <= mov.fecha <= ext.hasta:
            raise BancoInvalido(
                "El movimiento tiene que tener fecha dentro del libro y hasta el fin del período."
            )
        if mov.grupo_id is not None:
            raise BancoInvalido(f"El movimiento «{mov.concepto}» ya está conciliado.")
        movs.append(mov)
    return movs


async def _renglones_sueltos(
    session: AsyncSession, ext: ExtractoModel, ids: list[uuid.UUID]
) -> list[RenglonModel]:
    renglones = []
    for id_r in dict.fromkeys(ids):
        r = await _renglon(session, ext, id_r)
        if r.grupo_id is not None:
            raise BancoInvalido(f"El renglón «{r.concepto}» ya está conciliado.")
        renglones.append(r)
    return renglones


@dataclass(frozen=True, slots=True)
class Automatico:
    pares: int  # renglones conciliados con el libro (pares y agrupamientos)
    comisiones: int  # comisiones e IVA de los canales registradas en el libro
    casi_iguales: int  # parejas casi iguales conciliadas con su ajuste
    comisiones_del_mes: int = 0  # comisiones e IVA conciliadas por total, sin tocar el libro
    con_comision: int = 0  # cobros de empresas que descuentan, por su porcentaje
    anulaciones: int = 0  # movimientos del libro conciliados con su anulación

    @property
    def total(self) -> int:
        return (
            self.pares
            + self.comisiones
            + self.casi_iguales
            + self.comisiones_del_mes
            + self.con_comision
        )


async def _conciliar_anulaciones(
    session: AsyncSession, alcance: Alcance, ext: ExtractoModel, lib: LibroModel
) -> int:
    """Concilia entre sí cada movimiento del libro y su anulación. Quedan en el período del último
    de los dos: si el pago es de un mes y la anulación del siguiente, al fin del primero el pago
    todavía era una partida pendiente."""
    libres = {m.id: m for m in await _libres(session, ext, lib)}
    propios = {m.id for m in await _del_periodo(session, ext, list(libres.values()))}
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    ids = []
    for a, b in aparear_anulaciones(
        Asiento(m.id, m.fecha, _signo(m), m.concepto, m.comprobante) for m in libres.values()
    ):
        par = [libres[a], libres[b]]  # type: ignore[index]
        if max(par, key=lambda m: m.fecha).id not in propios:
            continue
        grupo = GrupoModel(
            id=uuid.uuid4(),
            extracto_id=ext.id,
            automatico=True,
            conciliado_por=firma,
            conciliado_en=ahora,
            especie=Especie.ANULACION.value,
        )
        session.add(grupo)
        await session.flush()
        for m in par:
            m.grupo_id = grupo.id
        ids.append(str(grupo.id))
    if ids:
        _evento(
            session,
            alcance.actor,
            "bancos.conciliacion.anulaciones",
            "extracto",
            str(ext.id),
            {"grupos": ids},
        )
    await session.flush()
    return len(ids)


async def _exactos_por_canal(
    session: AsyncSession, alcance: Alcance, ext: ExtractoModel, lib: LibroModel, dias: int
) -> int:
    """Pares y agrupamientos que suman exacto entre los cobros de un mismo canal. Mirando la cuenta
    entera hay demasiados candidatos por fecha para probar sumas; dentro del canal son pocos.

    Primero con la tolerancia de días de la configuración y después hasta ``DIAS_CANAL``. Devuelve
    cuántos renglones del banco concilió."""
    canales = await canales_activos(session)
    renglones = await _renglones(session, ext)
    clases = _clasificar(renglones, canales, await _cuit_municipio(session))
    libres = await _del_periodo(session, ext, await _libres(session, ext, lib))
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    total = 0
    for c in canales:
        if not c.frases_libro:
            continue
        rs: dict[object, RenglonModel] = {
            r.id: r
            for r in renglones
            if r.grupo_id is None
            and r.importe > 0
            and (h := clases.get(r.id)) is not None
            and h.canal.id == c.id
        }
        ms: dict[object, MovimientoModel] = {
            m.id: m
            for m in libres
            if m.sentido == Sentido.INGRESO.value
            and (hallado := canal_del_libro(m.concepto, canales)) is not None
            and hallado.id == c.id
        }
        for distancia in sorted({dias, max(dias, DIAS_CANAL)}):
            banco = [
                Candidato(r.id, r.fecha, r.importe, r.comprobante, r.concepto)
                for r in rs.values()
                if r.grupo_id is None
            ]
            libro = [
                Candidato(m.id, m.fecha, m.importe, m.comprobante, m.concepto)
                for m in ms.values()
                if m.grupo_id is None
            ]
            grupos: list[tuple[list[object], list[object]]] = [
                ([a], [b]) for a, b in proponer_pares(banco, libro, distancia)
            ]
            en_pares = {i for ids_r, ids_m in grupos for i in (*ids_r, *ids_m)}
            grupos += proponer_grupos(
                [x for x in banco if x.id not in en_pares],
                [x for x in libro if x.id not in en_pares],
                distancia,
            )
            for ids_r, ids_m in grupos:
                _agrupar(
                    session,
                    ext,
                    [rs[i] for i in ids_r],
                    [ms[i] for i in ids_m],
                    automatico=True,
                    firma=firma,
                    ahora=ahora,
                )
                total += len(ids_r)
    await session.flush()
    return total


async def _con_comision(
    session: AsyncSession, alcance: Alcance, ext: ExtractoModel, lib: LibroModel
) -> int:
    """Concilia los cobros de las empresas que descuentan un porcentaje conocido: cada acreditación
    con el cobro del libro del que se descontó justo eso, si no hay dudas. La diferencia queda
    registrada como comisión de la empresa, sin agregar nada al libro."""
    canales = await canales_activos(session)
    renglones = await _renglones(session, ext)
    clases = _clasificar(renglones, canales, await _cuit_municipio(session))
    libres = await _del_periodo(session, ext, await _libres(session, ext, lib))
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    total = 0
    for c in canales:
        if c.porcentaje is None or c.acredita != Acredita.NETO:
            continue
        assert isinstance(c.id, uuid.UUID)
        rs = {
            r.id: r
            for r in renglones
            if r.grupo_id is None
            and r.importe > 0
            and (h := clases.get(r.id)) is not None
            and h.canal.id == c.id
        }
        ms = {
            m.id: m
            for m in libres
            if m.sentido == Sentido.INGRESO.value
            and (hallado := canal_del_libro(m.concepto, canales)) is not None
            and hallado.id == c.id
        }
        parejas = aparear_por_porcentaje(
            [(r.id, r.fecha, r.importe) for r in rs.values()],
            [(m.id, m.fecha, m.importe) for m in ms.values()],
            c.porcentaje,
        )
        comision = CERO
        for id_r, id_m in parejas:
            r, m = rs[id_r], ms[id_m]  # type: ignore[index]
            grupo = GrupoModel(
                id=uuid.uuid4(),
                extracto_id=ext.id,
                automatico=True,
                conciliado_por=firma,
                conciliado_en=ahora,
                canal_id=c.id,
                diferencia=m.importe - r.importe,
                es_comision=True,
            )
            session.add(grupo)
            r.grupo_id = m.grupo_id = grupo.id
            comision += m.importe - r.importe
        if parejas:
            _evento(
                session,
                alcance.actor,
                "bancos.conciliacion.con_comision",
                "extracto",
                str(ext.id),
                {
                    "canal": str(c.id),
                    "cobros": len(parejas),
                    "porcentaje": str(c.porcentaje),
                    "comision": str(comision),
                },
            )
        total += len(parejas)
    await session.flush()
    return total


async def conciliar_automatico(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID
) -> Automatico:
    """Todo lo seguro de una vez: los movimientos del libro con su anulación, pares y agrupamientos
    sin dudas (en toda la cuenta y después
    dentro de cada canal), las comisiones (e IVA) de los
    canales reconocidos, los cobros de empresas que descuentan un porcentaje conocido y las parejas
    casi iguales sin dudas, cada una con su ajuste. Lo dudoso queda para Tesorería.

    Las comisiones se registran en el libro solo si no viene del sistema anterior: ese las carga
    juntas, después, y registrarlas acá las duplicaría (ver `_comisiones_del_mes`)."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    # Antes que nada: un pago anulado no pasó por el banco y no tiene que competir con los demás.
    anulaciones = await _conciliar_anulaciones(session, alcance, ext, lib)
    tolerancia = (await configuracion(session)).tolerancia_dias
    todos_r = {r.id: r for r in await _renglones(session, ext) if r.grupo_id is None}
    propios = await _del_periodo(session, ext, await _libres(session, ext, lib))
    todos_m = {m.id: m for m in propios}
    sueltos, libres = dict(todos_r), dict(todos_m)
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    pares = proponer_pares(
        [Candidato(r.id, r.fecha, r.importe, r.comprobante, r.concepto) for r in sueltos.values()],
        [Candidato(m.id, m.fecha, _signo(m), m.comprobante, m.concepto) for m in libres.values()],
        tolerancia,
    )
    grupos: list[tuple[list[object], list[object]]] = [([a], [b]) for a, b in pares]
    for id_r, id_m in pares:
        sueltos.pop(id_r)  # type: ignore[call-overload]
        libres.pop(id_m)  # type: ignore[call-overload]
    grupos += proponer_grupos(
        [Candidato(r.id, r.fecha, r.importe, r.comprobante, r.concepto) for r in sueltos.values()],
        [Candidato(m.id, m.fecha, _signo(m), m.comprobante, m.concepto) for m in libres.values()],
        tolerancia,
    )
    conciliados = 0
    for ids_r, ids_m in grupos:
        _agrupar(
            session,
            ext,
            [todos_r[i] for i in ids_r],  # type: ignore[index]
            [todos_m[i] for i in ids_m],  # type: ignore[index]
            automatico=True,
            firma=firma,
            ahora=ahora,
        )
        conciliados += len(ids_r)
    await session.flush()
    por_canal = await _exactos_por_canal(session, alcance, ext, lib, tolerancia)
    conciliados += por_canal
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.automatica",
        "extracto",
        str(ext.id),
        {
            "renglones": conciliados,
            "grupos": len(grupos),
            "pares": len(pares),
            "por_canal": por_canal,
        },
    )
    await session.flush()
    con_comision = await _con_comision(session, alcance, ext, lib)
    registradas = del_mes = 0
    if await _comisiones_en_libro_anterior(session, ext):
        await session.flush()
        del_mes = await _comisiones_del_mes(session, alcance, ext, lib)
    else:
        cuentas = await _registrar_canales(session, alcance, ext, lib, solo_comisiones=True)
        registradas = cuentas[Clase.COMISION]
    cfg = await configuracion(session)
    sueltos_r = [r for r in await _renglones(session, ext) if r.grupo_id is None]
    propios = await _del_periodo(session, ext, await _libres(session, ext, lib))
    parejas = _casi_iguales(sueltos_r, propios, cfg.tolerancia_importe)
    for p in parejas:
        await _con_ajuste(session, ext, p, firma=firma, ahora=ahora, automatico=True)
    if parejas:
        _evento(
            session,
            alcance.actor,
            "bancos.conciliacion.casi_iguales",
            "extracto",
            str(ext.id),
            {"parejas": len(parejas), "automatico": True},
        )
    await session.commit()
    return Automatico(conciliados, registradas, len(parejas), del_mes, con_comision, anulaciones)


async def conciliar(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    renglones: list[uuid.UUID],
    movimientos: list[uuid.UUID],
) -> GrupoModel:
    """A mano: un renglón con uno o varios movimientos, o varios renglones con un movimiento.
    Tienen que sumar lo mismo."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    rs = await _renglones_sueltos(session, ext, renglones)
    ms = await _movimientos_libres(session, ext, lib, movimientos)
    grupo = _agrupar(
        session, ext, rs, ms, automatico=False, firma=_firma(alcance.actor), ahora=ahora_utc()
    )
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.par",
        "grupo",
        str(grupo.id),
        {"renglones": [str(r.id) for r in rs], "movimientos": [str(m.id) for m in ms]},
    )
    await session.commit()
    return grupo


async def desvincular(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, id_renglon: uuid.UUID
) -> None:
    """Deshace la conciliación del renglón: todo su grupo queda suelto."""
    ext, _ = await _abierto(session, alcance, id_extracto)
    r = await _renglon(session, ext, id_renglon)
    if r.grupo_id is None:
        raise BancoInvalido("El renglón no está conciliado.")
    grupo = await session.get(GrupoModel, r.grupo_id, with_for_update=True)
    assert grupo is not None
    if grupo.especie is not None:
        await _deshacer_especie(session, alcance, grupo)
        return
    if grupo.revision is not None or grupo.revisado_en_id is not None:
        raise BancoInvalido(
            "Su diferencia ya se revisó: primero deshacé esa revisión en Tesorería → Diferencias."
        )
    rs = list(
        (await session.execute(select(RenglonModel).where(RenglonModel.grupo_id == grupo.id)))
        .scalars()
        .all()
    )
    ms = list(
        (await session.execute(select(MovimientoModel).where(MovimientoModel.grupo_id == grupo.id)))
        .scalars()
        .all()
    )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    ajustes = []
    for x in rs:
        x.grupo_id = None
    for m in ms:
        m.grupo_id = None
        if m.tipo in TIPOS_AJUSTE and m.origen == Origen.EXTRACTO.value:
            # La diferencia de una pareja casi igual solo existe por esa pareja.
            m.anulado = True
            m.motivo_anulacion = MOTIVO_AJUSTE
            m.anulado_por = firma
            m.anulado_en = ahora
            ajustes.append(str(m.id))
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.par.quitado",
        "grupo",
        str(grupo.id),
        {
            "renglones": [str(x.id) for x in rs],
            "movimientos": [str(m.id) for m in ms],
            "ajustes_anulados": ajustes,
            "canal": str(grupo.canal_id) if grupo.canal_id else None,
        },
    )
    await session.delete(grupo)
    await session.commit()


async def _deshacer_especie(session: AsyncSession, alcance: Alcance, grupo: GrupoModel) -> None:
    """Deshace una anulación, un cobro armado (en todos sus períodos) o un cobro repetido."""
    if grupo.revisado_en_id is not None:
        raise BancoInvalido(
            "Su diferencia ya se revisó: primero deshacé esa revisión en Tesorería → Diferencias."
        )
    condicion = (
        GrupoModel.cobro_id == grupo.cobro_id if grupo.cobro_id else GrupoModel.id == grupo.id
    )
    filas = (
        await session.execute(
            select(GrupoModel.id, ExtractoModel)
            .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
            .where(condicion)
            .order_by(ExtractoModel.desde)
        )
    ).all()
    for _, ext in filas:
        if ext.cerrado:
            raise BancoInvalido(
                f"Una parte está en la conciliación {_periodo(ext)}, que ya está cerrada: no se "
                "modifica."
            )
    ids = [i for i, _ in filas]
    sueltos: dict[str, list[str]] = {}
    for nombre, modelo in (
        ("renglones", RenglonModel),
        ("movimientos", MovimientoModel),
        ("depositos_anteriores", DepositoAnteriorModel),
    ):
        x: RenglonModel | MovimientoModel | DepositoAnteriorModel
        for x in await session.scalars(select(modelo).where(modelo.grupo_id.in_(ids))):  # type: ignore[assignment]
            x.grupo_id = None
            sueltos.setdefault(nombre, []).append(str(x.id))
    await session.flush()
    _evento(
        session,
        alcance.actor,
        f"bancos.conciliacion.{grupo.especie}.deshecha",
        "grupo",
        str(grupo.cobro_id or grupo.id),
        dict(sueltos),
    )
    # Todos juntos: los de un cobro se nombran entre sí.
    await session.execute(delete(GrupoModel).where(GrupoModel.id.in_(ids)))
    await session.commit()


async def deshacer_especie(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID, id_grupo: uuid.UUID
) -> None:
    await _abierto(session, alcance, id_extracto)
    grupo = await session.get(GrupoModel, id_grupo, with_for_update=True, populate_existing=True)
    if grupo is None or grupo.extracto_id != id_extracto or grupo.especie is None:
        raise NoExiste("La conciliación ya se deshizo: actualizá la página.")
    await _deshacer_especie(session, alcance, grupo)


async def registrar_desde_renglon(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_renglon: uuid.UUID,
    *,
    tipo: str,
    concepto: str,
    canal: str | None = None,
    bruto: str | None = None,
) -> MovimientoModel:
    """Lo que el banco registró y el libro no (comisiones, impuestos, intereses, transferencias
    recibidas, recaudación por canal): se agrega al libro con la fecha y el importe del renglón,
    ya conciliado. La recaudación y su comisión llevan canal; la recaudación, opcionalmente, el
    bruto de la liquidación."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    r = await _renglon(session, ext, id_renglon)
    if r.grupo_id is not None:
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
    canal_id: uuid.UUID | None = None
    importe_bruto: Decimal | None = None
    if t in TIPOS_CON_CANAL:
        c = await canal_activo(session, canal)
        canal_id = c.id
        if t == Tipo.RECAUDACION:
            importe_bruto = leer_bruto(bruto, abs(r.importe))
    elif (canal or "").strip() or (bruto or "").strip():
        raise BancoInvalido("El canal y el bruto son solo para la recaudación por canal.")
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    texto = validar_concepto(concepto) if (concepto or "").strip() else r.concepto
    mov = registro.nuevo(
        canal_id=canal_id,
        bruto=importe_bruto,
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
    _agrupar(session, ext, [r], [mov], automatico=False, firma=firma, ahora=ahora)
    _evento(
        session,
        alcance.actor,
        "bancos.movimiento.desde_extracto",
        "movimiento",
        str(mov.id),
        {
            "renglon": str(r.id),
            "tipo": t.value,
            "importe": str(mov.importe),
            "canal": str(canal_id) if canal_id else None,
            "bruto": str(importe_bruto) if importe_bruto is not None else None,
        },
    )
    await session.commit()
    return mov


# --- Detalle y cierre --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FilaRenglon:
    renglon: RenglonModel
    grupo: GrupoModel | None
    movimientos: list[MovimientoModel]  # con los que concilia (vacío si está suelto)
    renglones_del_grupo: int  # cuántos renglones del extracto forman el grupo
    candidatos: list[MovimientoModel]  # mismo importe, para elegir (solo si está suelto)
    canal: Clasificado | None = None  # canal de recaudación que se reconoce en el concepto
    canal_del_grupo: str = ""  # nombre del canal si el grupo es un total del mes
    # Pistas para encontrar la falla (solo si está suelto):
    parecido: MovimientoModel | None = None  # importe casi igual en el libro
    diferencia_parecido: Decimal | None = None  # banco − libro
    dia: DiaCanal | None = None  # lo del canal ese día en el banco y en el libro
    comision: ComisionLote | None = None  # la que el banco debitó por ese depósito
    primero_del_dia: bool = False  # el primer renglón de ese canal y día (lleva el botón)


@dataclass(frozen=True, slots=True)
class DiaCanal:
    """Los cobros sueltos de un canal en un día: los lotes del banco y lo que carga el libro."""

    canal_id: uuid.UUID
    nombre: str
    fecha: date
    renglones: int
    total_banco: Decimal
    movimientos: int
    total_libro: Decimal

    @property
    def diferencia(self) -> Decimal:
        """Libro − banco."""
        return self.total_libro - self.total_banco


@dataclass(frozen=True, slots=True)
class PistaLibro:
    """Pistas de un movimiento del libro que el banco no tiene."""

    parecido: RenglonModel | None = None  # importe casi igual en el banco
    diferencia_parecido: Decimal | None = None  # banco − libro
    dia: DiaCanal | None = None


@dataclass(frozen=True, slots=True)
class CasiIgual:
    """Una pareja del mismo día cuyo importe difiere en unos centavos o pesos."""

    renglon: RenglonModel
    movimiento: MovimientoModel
    diferencia: Decimal  # banco − libro, con signo


@dataclass(frozen=True, slots=True)
class CanalDelMes:
    """Los cobros sueltos de un canal en el banco y en el libro, para conciliarlos por total."""

    canal_id: uuid.UUID
    nombre: str
    renglones: list[RenglonModel]  # créditos del banco reconocidos como de este canal
    movimientos: list[MovimientoModel]  # cobros del libro con las frases del libro del canal
    diferencia_anterior: Decimal  # acumulada de los meses anteriores para este canal

    @property
    def total_banco(self) -> Decimal:
        return sum((r.importe for r in self.renglones), CERO)

    @property
    def total_libro(self) -> Decimal:
        return sum((m.importe for m in self.movimientos), CERO)

    @property
    def diferencia(self) -> Decimal:
        """Libro − banco de este mes."""
        return self.total_libro - self.total_banco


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
    cuit_municipio: str  # para reconocer transferencias entre sus propias cuentas
    casi_iguales: list[CasiIgual] = field(default_factory=list)
    canales_mes: list[CanalDelMes] = field(default_factory=list)
    tolerancia_importe: Decimal = Decimal("1.00")
    libro_importado: bool = False  # el libro del período viene del sistema anterior
    pistas_libro: dict[uuid.UUID, PistaLibro] = field(default_factory=dict)
    # Canal de cada cobro pendiente del libro (por sus frases del libro), para «Ver el día».
    canal_libro: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    liquidaciones: list[LiquidacionCanal] = field(default_factory=list)
    # En el libro hasta este período, y en el banco en uno posterior que ya los concilió.
    conciliados_despues: list[MovimientoModel] = field(default_factory=list)
    # Períodos anteriores todavía abiertos: se cierran antes que este.
    abiertos_antes: list[ExtractoModel] = field(default_factory=list)
    # Fechas anteriores del libro sin ninguna conciliación.
    huecos_antes: list[tuple[date, date]] = field(default_factory=list)
    puede_corregir_libro: bool = False


@dataclass(frozen=True, slots=True)
class LiquidacionCanal:
    """Una liquidación de la bandeja (subida a mano o llegada por correo) de un canal."""

    canal_id: uuid.UUID
    mensaje_id: uuid.UUID
    asunto: str
    recibido_en: datetime | None
    adjuntos: list[tuple[uuid.UUID, str, str]]  # id, nombre, tipo
    texto: str = ""  # el cuerpo del correo (los avisos diarios traen el detalle ahí)


MAXIMO_LIQUIDACIONES_CANAL = 10
TEXTO_LIQUIDACION = 20_000


def _clave_canal(nombre: str) -> str:
    """«Plus Pago (botón de pago)» → «plus pago»: lo que se busca en la carpeta o el asunto."""
    return _normalizar(nombre.split("(")[0]).strip()


async def _liquidaciones(
    session: AsyncSession, canales: list[Canal], con_cobros: set[object]
) -> list[LiquidacionCanal]:
    """Las últimas liquidaciones de la bandeja de cada canal que tiene cobros sueltos."""
    claves = [(c, _clave_canal(c.nombre)) for c in canales if c.id in con_cobros]
    claves = [(c, k) for c, k in claves if k]
    if not claves:
        return []
    mensajes = list(
        (
            await session.execute(
                select(CorreoMensajeModel)
                .where(CorreoMensajeModel.estado != "descartado")
                .order_by(CorreoMensajeModel.recibido_en.desc().nulls_last())
                .limit(500)
            )
        ).scalars()
    )
    elegidos: list[tuple[uuid.UUID, CorreoMensajeModel]] = []
    cuenta: dict[object, int] = {}
    for m in mensajes:
        lugar = _normalizar(f"{m.carpeta} {m.asunto}")
        for c, k in claves:
            if k in lugar and cuenta.get(c.id, 0) < MAXIMO_LIQUIDACIONES_CANAL:
                assert isinstance(c.id, uuid.UUID)
                cuenta[c.id] = cuenta.get(c.id, 0) + 1
                elegidos.append((c.id, m))
                break
    if not elegidos:
        return []
    adjuntos: dict[uuid.UUID, list[tuple[uuid.UUID, str, str]]] = {}
    for a_id, mensaje_id, nombre, tipo, inicio in (
        await session.execute(
            select(
                CorreoAdjuntoModel.id,
                CorreoAdjuntoModel.mensaje_id,
                CorreoAdjuntoModel.nombre,
                CorreoAdjuntoModel.tipo,
                func.substr(CorreoAdjuntoModel.contenido, 1, INICIO_ADJUNTO),
            )
            .where(CorreoAdjuntoModel.mensaje_id.in_([m.id for _, m in elegidos]))
            .order_by(CorreoAdjuntoModel.nombre)
        )
    ).all():
        adjuntos.setdefault(mensaje_id, []).append((a_id, nombre, tipo_real(tipo, inicio)))
    return [
        LiquidacionCanal(
            c_id, m.id, m.asunto, m.recibido_en, adjuntos.get(m.id, []), m.texto[:TEXTO_LIQUIDACION]
        )
        for c_id, m in elegidos
    ]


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


async def _diferencias_canal(session: AsyncSession, ext: ExtractoModel) -> Decimal:
    """Lo acumulado de los canales y de las comisiones conciliados por total del mes en esta
    cuenta, hasta este período inclusive: lo que el libro tiene de más que el banco (cobrado y
    todavía no acreditado, comisión descontada o debitada y todavía no cargada en el libro). Se
    compensa solo cuando se acredita o cuando el libro trae la comisión."""
    total = await session.scalar(
        select(func.coalesce(func.sum(GrupoModel.diferencia), 0))
        .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
        .where(
            ExtractoModel.cuenta_id == ext.cuenta_id,
            ExtractoModel.hasta <= ext.hasta,
            GrupoModel.diferencia.is_not(None),
        )
    )
    return Decimal(total or 0) + CERO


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
            diferencias_canal=ext.diferencias_canal or CERO,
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
        diferencias_canal=await _diferencias_canal(session, ext),
    )


async def detalle(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> Detalle:
    a = await exigir_ve(session, alcance)
    ext = await _extracto(session, id_extracto)
    cuenta = await _cuenta(session, ext.cuenta_id)
    lib = await _libro(session, ext.cuenta_id)
    renglones = await _renglones(session, ext)
    ids_grupo = {r.grupo_id for r in renglones if r.grupo_id is not None}
    grupos = {
        g.id: g
        for g in (
            await session.execute(select(GrupoModel).where(GrupoModel.id.in_(ids_grupo)))
        ).scalars()
    }
    movs_por_grupo: dict[uuid.UUID, list[MovimientoModel]] = {}
    for m in (
        await session.execute(
            select(MovimientoModel)
            .where(MovimientoModel.grupo_id.in_(ids_grupo))
            .order_by(MovimientoModel.fecha, MovimientoModel.creado_en)
        )
    ).scalars():
        assert m.grupo_id is not None
        movs_por_grupo.setdefault(m.grupo_id, []).append(m)
    renglones_por_grupo: dict[uuid.UUID, int] = {}
    for r in renglones:
        if r.grupo_id is not None:
            renglones_por_grupo[r.grupo_id] = renglones_por_grupo.get(r.grupo_id, 0) + 1
    if ext.cerrado:
        pendientes = await _pendientes_guardados(session, ext)
        libres: list[MovimientoModel] = []
        despues: list[MovimientoModel] = []
    else:
        libres = await _libres(session, ext, lib)
        pendientes = libres
        despues = await _conciliados_despues(session, ext, lib)
    cuit = await _cuit_municipio(session)
    canales = await canales_activos(session)
    clases = _clasificar(renglones, canales, cuit)
    cfg = await configuracion(session)
    nombres_canal = {c.id: c.nombre for c in (await session.execute(select(CanalModel))).scalars()}
    casi: list[CasiIgual] = []
    por_canal: list[CanalDelMes] = []
    pistas = _Pistas()
    if not ext.cerrado:
        sueltos = [r for r in renglones if r.grupo_id is None]
        propios = await _del_periodo(session, ext, libres)
        casi = _casi_iguales(sueltos, propios, cfg.tolerancia_importe)
        por_canal = await _canales_del_mes(session, ext, sueltos, propios, canales, clases)
        pistas = _pistas(
            sueltos, propios, canales, clases, cfg.tolerancia_importe, cfg.tolerancia_dias
        )
    canal_libro: dict[uuid.UUID, uuid.UUID] = {}
    for m in libres:
        if m.sentido == Sentido.INGRESO.value and (c := canal_del_libro(m.concepto, canales)):
            assert isinstance(c.id, uuid.UUID)
            canal_libro[m.id] = c.id
    comision_de = {i: x for x in comisiones_por_lote(renglones, clases) for i in x.lotes}
    filas = []
    for r in renglones:
        g = grupos.get(r.grupo_id) if r.grupo_id else None
        parecido = pistas.parecido_r.get(r.id)
        dia = pistas.dia_r.get(r.id)
        candidatos = (
            [m for m in libres if _signo(m) == r.importe] if g is None and not ext.cerrado else []
        )
        filas.append(
            FilaRenglon(
                r,
                g,
                movs_por_grupo.get(g.id, []) if g and g.diferencia is None else [],
                renglones_por_grupo.get(g.id, 0) if g else 0,
                candidatos,
                clases.get(r.id),
                _nombre_del_total(g, nombres_canal),
                parecido[0] if parecido else None,
                parecido[1] if parecido else None,
                dia,
                comision_de.get(r.id),
                r.id in pistas.primeros,
            )
        )
    con_cobros: set[object] = {
        f.canal.canal.id
        for f in filas
        if f.renglon.grupo_id is None
        and f.canal is not None
        and f.canal.clase == Clase.RECAUDACION
        and f.renglon.importe > 0
    }
    return Detalle(
        ext,
        cuenta,
        lib,
        filas,
        pendientes,
        await _resumen(session, ext, lib, renglones, pendientes + despues),
        cfg.tolerancia_dias,
        a.opera and not ext.cerrado,
        cuit,
        casi,
        por_canal,
        cfg.tolerancia_importe,
        await _libro_importado(session, ext),
        {
            m.id: PistaLibro(
                pistas.parecido_m[m.id][0] if m.id in pistas.parecido_m else None,
                pistas.parecido_m[m.id][1] if m.id in pistas.parecido_m else None,
                pistas.dia_m.get(m.id),
            )
            for m in libres
            if m.id in pistas.parecido_m or m.id in pistas.dia_m
        },
        canal_libro,
        await _liquidaciones(session, canales, con_cobros),
        despues,
        [] if ext.cerrado else await _abiertos_antes(session, ext),
        [] if ext.cerrado else await _huecos_antes(session, ext, lib),
        a.administra and await _conciliada_hasta(session, ext.cuenta_id) is None,
    )


async def _libro_importado(session: AsyncSession, ext: ExtractoModel) -> bool:
    """El libro del período viene del sistema anterior (ya trae los cobros como total del día):
    registrar los créditos del banco como recaudación los duplicaría."""
    return bool(
        await session.scalar(
            select(func.count(MovimientoModel.id)).where(
                MovimientoModel.cuenta_id == ext.cuenta_id,
                MovimientoModel.origen == Origen.IMPORTADO.value,
                MovimientoModel.anulado.is_(False),
                MovimientoModel.fecha >= ext.desde,
                MovimientoModel.fecha <= ext.hasta,
            )
        )
    )


def _nombre_del_total(grupo: GrupoModel | None, nombres_canal: dict[uuid.UUID, str]) -> str:
    """Qué se concilió por el total del mes (vacío si el grupo suma lo mismo de los dos lados)."""
    if grupo is None or grupo.diferencia is None:
        return ""
    if grupo.revision is not None:
        return DIFERENCIAS_REVISADAS
    if grupo.canal_id is None:
        return COMISIONES_DEL_MES
    return nombres_canal.get(grupo.canal_id, "")


async def _comisiones_en_libro_anterior(session: AsyncSession, ext: ExtractoModel) -> bool:
    """El libro del sistema anterior carga las comisiones del banco (juntas, a fin de mes o meses
    después). Vale si el libro del período viene de ahí, o si la cuenta lo usa y el del período
    todavía no se cargó (lo único que hay salió del propio extracto)."""
    if await _libro_importado(session, ext):
        return True
    de_la_cuenta = select(func.count(MovimientoModel.id)).where(
        MovimientoModel.cuenta_id == ext.cuenta_id, MovimientoModel.anulado.is_(False)
    )
    importados = await session.scalar(
        de_la_cuenta.where(MovimientoModel.origen == Origen.IMPORTADO.value)
    )
    propios = await session.scalar(
        de_la_cuenta.where(
            MovimientoModel.origen != Origen.EXTRACTO.value,
            MovimientoModel.fecha >= ext.desde,
            MovimientoModel.fecha <= ext.hasta,
        )
    )
    return bool(importados) and not propios


async def _comisiones_del_mes(
    session: AsyncSession, alcance: Alcance, ext: ExtractoModel, lib: LibroModel
) -> int:
    """Concilia por el total del mes las comisiones (e IVA) sueltas del banco con las que trae el
    libro del sistema anterior en el período, aunque no sumen lo mismo y aunque todavía no haya
    ninguna. No agrega nada al libro: la diferencia (libro − banco) queda en el resumen y se
    arrastra hasta que el libro las trae. Si el período ya tiene el grupo, lo completa.

    Devuelve cuántos renglones del banco concilió."""
    renglones = await _renglones(session, ext)
    clases = _clasificar(renglones, await canales_activos(session), await _cuit_municipio(session))
    nuevos_r = [
        r
        for r in renglones
        if r.grupo_id is None and (h := clases.get(r.id)) is not None and h.clase == Clase.COMISION
    ]
    nuevos_m = [
        m
        for m in await _del_periodo(session, ext, await _libres(session, ext, lib))
        if m.origen == Origen.IMPORTADO.value
        and m.sentido == Sentido.EGRESO.value
        and es_comision_bancaria(m.concepto)
    ]
    grupo = await session.scalar(
        select(GrupoModel)
        .where(
            GrupoModel.extracto_id == ext.id,
            GrupoModel.canal_id.is_(None),
            GrupoModel.diferencia.is_not(None),
            GrupoModel.revision.is_(None),
            GrupoModel.especie.is_(None),
            GrupoModel.revisado_en_id.is_(None),  # ya revisada: no se le suma nada
        )
        .limit(1)
    )
    # Sin renglones del banco no hay desde dónde deshacer el grupo.
    if not nuevos_r and (grupo is None or not nuevos_m):
        return 0
    if grupo is None:
        grupo = GrupoModel(
            id=uuid.uuid4(),
            extracto_id=ext.id,
            automatico=True,
            conciliado_por=_firma(alcance.actor),
            conciliado_en=ahora_utc(),
            diferencia=CERO,
        )
        session.add(grupo)
        await session.flush()
    total_banco = sum((r.importe for r in nuevos_r), CERO)
    total_libro = sum((_signo(m) for m in nuevos_m), CERO)
    grupo.diferencia = (grupo.diferencia or CERO) + total_libro - total_banco
    for r in nuevos_r:
        r.grupo_id = grupo.id
    for m in nuevos_m:
        m.grupo_id = grupo.id
    await session.flush()
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.comisiones_mes",
        "grupo",
        str(grupo.id),
        {
            "renglones": len(nuevos_r),
            "movimientos": len(nuevos_m),
            "total_banco": str(total_banco),
            "total_libro": str(total_libro),
            "diferencia": str(grupo.diferencia),
        },
    )
    return len(nuevos_r)


@dataclass(slots=True)
class _Pistas:
    parecido_r: dict[uuid.UUID, tuple[MovimientoModel, Decimal]] = field(default_factory=dict)
    parecido_m: dict[uuid.UUID, tuple[RenglonModel, Decimal]] = field(default_factory=dict)
    dia_r: dict[uuid.UUID, DiaCanal] = field(default_factory=dict)
    dia_m: dict[uuid.UUID, DiaCanal] = field(default_factory=dict)
    primeros: set[uuid.UUID] = field(default_factory=set)


def _pistas(
    sueltos: list[RenglonModel],
    libres: list[MovimientoModel],
    canales: list[Canal],
    clases: dict[object, Clasificado],
    tolerancia_importe: Decimal,
    tolerancia_dias: int,
) -> _Pistas:
    """Para cada renglón suelto y cada movimiento del libro sin conciliar: el más parecido del
    otro lado (mismo signo, importe distinto por no más de la tolerancia, fecha cercana) y, si es
    un cobro de un canal, lo de ese canal ese día en el banco y en el libro."""
    p = _Pistas()
    for r in sueltos:
        mejor: tuple[Decimal, int, MovimientoModel] | None = None
        for m in libres:
            dif = r.importe - _signo(m)
            dias = abs((r.fecha - m.fecha).days)
            if (
                dif != 0
                and (r.importe > 0) == (_signo(m) > 0)
                and abs(dif) <= tolerancia_importe
                and dias <= tolerancia_dias
                and (mejor is None or (abs(dif), dias) < (mejor[0], mejor[1]))
            ):
                mejor = (abs(dif), dias, m)
        if mejor is not None:
            m = mejor[2]
            p.parecido_r[r.id] = (m, r.importe - _signo(m))
            actual = p.parecido_m.get(m.id)
            if actual is None or abs(r.importe - _signo(m)) < abs(actual[1]):
                p.parecido_m[m.id] = (r, r.importe - _signo(m))
    # Los que descuentan la comisión también, aunque el libro no los nombre: en «Ver el día» se
    # eligen a mano entre los demás cobros.
    con_libro = {c.id: c for c in canales if c.frases_libro or c.acredita == Acredita.NETO}
    banco: dict[tuple[object, date], list[RenglonModel]] = {}
    for r in sueltos:
        h = clases.get(r.id)
        if (
            r.importe > 0
            and h is not None
            and h.clase == Clase.RECAUDACION
            and h.canal.id in con_libro
        ):
            banco.setdefault((h.canal.id, r.fecha), []).append(r)
    libro: dict[tuple[object, date], list[MovimientoModel]] = {}
    for m in libres:
        if m.sentido != Sentido.INGRESO.value:
            continue
        c = canal_del_libro(m.concepto, list(con_libro.values()))
        if c is not None:
            libro.setdefault((c.id, m.fecha), []).append(m)
    for clave in set(banco) | set(libro):
        rs, ms = banco.get(clave, []), libro.get(clave, [])
        id_canal, fecha = clave
        assert isinstance(id_canal, uuid.UUID)
        dia = DiaCanal(
            id_canal,
            con_libro[id_canal].nombre,
            fecha,
            len(rs),
            sum((r.importe for r in rs), CERO),
            len(ms),
            sum((m.importe for m in ms), CERO),
        )
        for r in rs:
            p.dia_r[r.id] = dia
        for m in ms:
            p.dia_m[m.id] = dia
        if rs:
            p.primeros.add(rs[0].id)
    return p


def _clasificar(
    renglones: list[RenglonModel], canales: list[Canal], cuit_municipio: str
) -> dict[object, Clasificado]:
    return clasificar(
        [RenglonBanco(r.id, r.fecha, r.concepto, r.importe, r.comprobante) for r in renglones],
        canales,
        lambda concepto: transferencia_propia(concepto, cuit_municipio),
    )


async def registrar_recaudacion(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    *,
    solo_comisiones: bool = False,
) -> tuple[int, int]:
    """Registra en el libro, ya conciliados, todos los renglones sueltos en los que se reconoce
    un canal: los créditos como recaudación y los débitos como comisión de ese canal.

    ``solo_comisiones``: solo los débitos (comisión e IVA). Sirve cuando el libro ya trae la
    recaudación pero no las comisiones: registrar también los créditos la duplicaría.

    Con el libro del sistema anterior no se registra nada: ya trae los cobros y las comisiones.

    Devuelve (recaudaciones, comisiones). El bruto de los canales que acreditan el neto se carga
    después en cada movimiento, con la liquidación a la vista.
    """
    ext, lib = await _abierto(session, alcance, id_extracto)
    if not solo_comisiones and await _libro_importado(session, ext):
        raise BancoInvalido(
            "El libro de este período viene del sistema anterior y ya trae los cobros: "
            "registrarlos de nuevo los duplicaría."
        )
    if await _comisiones_en_libro_anterior(session, ext):
        raise BancoInvalido(
            "El libro de esta cuenta viene del sistema anterior, que carga las comisiones del "
            "banco juntas: registrarlas acá las duplicaría. «Conciliar automáticamente» las "
            "concilia por el total del mes."
        )
    cuentas = await _registrar_canales(session, alcance, ext, lib, solo_comisiones=solo_comisiones)
    total = cuentas[Clase.RECAUDACION] + cuentas[Clase.COMISION]
    if total == 0:
        if solo_comisiones:
            raise BancoInvalido(
                "No quedan comisiones sueltas de un canal reconocido dentro del período del "
                "libro. Revisá las frases de comisión de los canales en Tesorería → "
                "Configuración."
            )
        raise BancoInvalido(
            "No quedan renglones sueltos con un canal de recaudación reconocido. Revisá las "
            "frases de los canales en Tesorería → Configuración."
        )
    await session.commit()
    return cuentas[Clase.RECAUDACION], cuentas[Clase.COMISION]


async def _registrar_canales(
    session: AsyncSession,
    alcance: Alcance,
    ext: ExtractoModel,
    lib: LibroModel,
    *,
    solo_comisiones: bool,
) -> dict[Clase, int]:
    """Registra y concilia los renglones sueltos con canal reconocido (sin confirmar)."""
    cerrada = await session.scalar(
        select(func.max(ExtractoModel.hasta)).where(
            ExtractoModel.cuenta_id == ext.cuenta_id, ExtractoModel.cerrado.is_(True)
        )
    )
    renglones = await _renglones(session, ext)
    clases = _clasificar(renglones, await canales_activos(session), await _cuit_municipio(session))
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    cuentas = {Clase.RECAUDACION: 0, Clase.COMISION: 0}
    for r in renglones:
        hallado = clases.get(r.id)
        if hallado is None or r.grupo_id is not None:
            continue
        if solo_comisiones and hallado.clase != Clase.COMISION:
            continue
        if r.fecha < lib.fecha_inicio or (cerrada is not None and r.fecha <= cerrada):
            continue
        tipo = Tipo.RECAUDACION if hallado.clase == Clase.RECAUDACION else Tipo.COMISION_RECAUDACION
        assert isinstance(hallado.canal.id, uuid.UUID)
        mov = registro.nuevo(
            cuenta_id=ext.cuenta_id,
            fecha=r.fecha,
            tipo=tipo,
            importe=abs(r.importe),
            concepto=r.concepto,
            comprobante=r.comprobante,
            origen=Origen.EXTRACTO,
            firma=firma,
            ahora=ahora,
            canal_id=hallado.canal.id,
        )
        session.add(mov)
        await session.flush()
        _agrupar(session, ext, [r], [mov], automatico=True, firma=firma, ahora=ahora)
        cuentas[hallado.clase] += 1
    if cuentas[Clase.RECAUDACION] + cuentas[Clase.COMISION] == 0:
        return cuentas
    _evento(
        session,
        alcance.actor,
        "bancos.recaudacion.desde_extracto",
        "extracto",
        str(ext.id),
        {
            "recaudaciones": cuentas[Clase.RECAUDACION],
            "comisiones": cuentas[Clase.COMISION],
            "solo_comisiones": solo_comisiones,
        },
    )
    return cuentas


# --- Parejas casi iguales ----------------------------------------------------------------------


def _casi_iguales(
    sueltos: list[RenglonModel], libres: list[MovimientoModel], tolerancia: Decimal
) -> list[CasiIgual]:
    por_id_r = {r.id: r for r in sueltos}
    por_id_m = {m.id: m for m in libres}
    return [
        CasiIgual(por_id_r[id_r], por_id_m[id_m], dif)  # type: ignore[index]
        for id_r, id_m, dif in proponer_casi_iguales(
            [Candidato(r.id, r.fecha, r.importe, r.comprobante, r.concepto) for r in sueltos],
            [Candidato(m.id, m.fecha, _signo(m), m.comprobante, m.concepto) for m in libres],
            tolerancia,
        )
    ]


async def _con_ajuste(
    session: AsyncSession,
    ext: ExtractoModel,
    p: CasiIgual,
    *,
    firma: str,
    ahora: datetime,
    automatico: bool,
) -> None:
    """Concilia la pareja con un movimiento de ajuste por la diferencia (fecha del renglón)."""
    tipo = Tipo.AJUSTE_INGRESO if p.diferencia > 0 else Tipo.AJUSTE_EGRESO
    ajuste = registro.nuevo(
        cuenta_id=ext.cuenta_id,
        fecha=p.renglon.fecha,
        tipo=tipo,
        importe=abs(p.diferencia),
        concepto=f"Ajuste: banco {formatear_pesos(p.renglon.importe)}, libro "
        f"{formatear_pesos(_signo(p.movimiento))} ({p.movimiento.concepto})",
        comprobante=p.renglon.comprobante,
        origen=Origen.EXTRACTO,
        firma=firma,
        ahora=ahora,
    )
    session.add(ajuste)
    await session.flush()
    _agrupar(
        session,
        ext,
        [p.renglon],
        [p.movimiento, ajuste],
        automatico=automatico,
        firma=firma,
        ahora=ahora,
    )


async def conciliar_con_ajuste(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_renglon: uuid.UUID,
    id_movimiento: uuid.UUID,
) -> GrupoModel | None:
    """A mano: un renglón con un movimiento del libro de importe parecido (la pista «casi
    igual»), con un ajuste por la diferencia."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    cfg = await configuracion(session)
    (r,) = await _renglones_sueltos(session, ext, [id_renglon])
    (m,) = await _movimientos_libres(session, ext, lib, [id_movimiento])
    diferencia = r.importe - _signo(m)
    if (r.importe > 0) != (_signo(m) > 0) or diferencia == 0:
        raise BancoInvalido(
            "El renglón y el movimiento tienen que ser del mismo signo y distinto importe."
        )
    if abs(diferencia) > cfg.tolerancia_importe:
        raise BancoInvalido(
            f"La diferencia ({formatear_pesos(diferencia)}) supera la máxima de "
            f"{formatear_pesos(cfg.tolerancia_importe)} (Tesorería → Configuración)."
        )
    if abs((r.fecha - m.fecha).days) > cfg.tolerancia_dias:
        raise BancoInvalido(
            f"Las fechas se separan más de {cfg.tolerancia_dias} día(s) de tolerancia."
        )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    await _con_ajuste(
        session, ext, CasiIgual(r, m, diferencia), firma=firma, ahora=ahora, automatico=False
    )
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.con_ajuste",
        "extracto",
        str(ext.id),
        {"renglon": str(r.id), "movimiento": str(m.id), "diferencia": str(diferencia)},
    )
    await session.commit()
    return None


async def conciliar_casi_iguales(
    session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID
) -> int:
    """Concilia las parejas casi iguales que propone el sistema: cada una con un movimiento de
    ajuste en el libro por la diferencia (con la fecha del renglón), para que sumen lo mismo.
    Devuelve cuántas parejas concilió."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    tolerancia = (await configuracion(session)).tolerancia_importe
    sueltos = [r for r in await _renglones(session, ext) if r.grupo_id is None]
    propios = await _del_periodo(session, ext, await _libres(session, ext, lib))
    parejas = _casi_iguales(sueltos, propios, tolerancia)
    if not parejas:
        raise BancoInvalido(
            "No hay parejas casi iguales para conciliar: mismo día, mismo signo y una "
            f"diferencia de hasta {formatear_pesos(tolerancia)}."
        )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    total = CERO
    for p in parejas:
        await _con_ajuste(session, ext, p, firma=firma, ahora=ahora, automatico=False)
        total += p.diferencia
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.casi_iguales",
        "extracto",
        str(ext.id),
        {"parejas": len(parejas), "ajuste_neto": str(total), "tolerancia": str(tolerancia)},
    )
    await session.commit()
    return len(parejas)


# --- Cobros por canal: total del mes -----------------------------------------------------------


async def _canales_del_mes(
    session: AsyncSession,
    ext: ExtractoModel,
    sueltos: list[RenglonModel],
    libres: list[MovimientoModel],
    canales: list[Canal],
    clases: dict[object, Clasificado],
    fecha: date | None = None,
) -> list[CanalDelMes]:
    """Por canal: los créditos sueltos del banco que se reconocen como de ese canal y los cobros
    sueltos del libro con sus frases del libro (de un día, si se pasa `fecha`). Solo los canales
    que tienen las dos cosas."""
    if fecha is not None:
        sueltos = [r for r in sueltos if r.fecha == fecha]
        libres = [m for m in libres if m.fecha == fecha]
    salida = []
    for c in canales:
        if not c.frases_libro:
            continue
        rs = [
            r
            for r in sueltos
            if r.importe > 0
            and (h := clases.get(r.id)) is not None
            and h.clase == Clase.RECAUDACION
            and h.canal.id == c.id
        ]
        ms = [
            m
            for m in libres
            if m.sentido == Sentido.INGRESO.value
            and (hallado := canal_del_libro(m.concepto, canales)) is not None
            and hallado.id == c.id
        ]
        if not rs or not ms:
            continue
        assert isinstance(c.id, uuid.UUID)
        anterior = await session.scalar(
            select(func.coalesce(func.sum(GrupoModel.diferencia), 0))
            .join(ExtractoModel, ExtractoModel.id == GrupoModel.extracto_id)
            .where(
                ExtractoModel.cuenta_id == ext.cuenta_id,
                ExtractoModel.id != ext.id,
                ExtractoModel.hasta <= ext.hasta,
                GrupoModel.canal_id == c.id,
            )
        )
        salida.append(CanalDelMes(c.id, c.nombre, rs, ms, Decimal(anterior or 0) + CERO))
    return salida


async def conciliar_canal(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_canal: uuid.UUID,
    fecha: date | None = None,
) -> CanalDelMes:
    """Concilia los cobros sueltos de un canal por el total del mes: todos sus créditos del
    banco con todos sus cobros del libro, aunque no sumen lo mismo. La diferencia (libro −
    banco) queda en el resumen como cobrado y todavía no acreditado, o comisión descontada, y se
    arrastra al mes siguiente."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    renglones = await _renglones(session, ext)
    sueltos = [r for r in renglones if r.grupo_id is None]
    canales = await canales_activos(session)
    clases = _clasificar(renglones, canales, await _cuit_municipio(session))
    libres = await _del_periodo(session, ext, await _libres(session, ext, lib))
    hallado = next(
        (
            c
            for c in await _canales_del_mes(session, ext, sueltos, libres, canales, clases, fecha)
            if c.canal_id == id_canal
        ),
        None,
    )
    if hallado is None:
        raise BancoInvalido(
            ("Ese día, e" if fecha else "E")
            + "se canal no tiene cobros sueltos en el banco y en el libro para conciliar. Revisá "
            "en Tesorería → Configuración cómo figura el canal en el libro."
        )
    firma = _firma(alcance.actor)
    ahora = ahora_utc()
    grupo = GrupoModel(
        id=uuid.uuid4(),
        extracto_id=ext.id,
        automatico=False,
        conciliado_por=firma,
        conciliado_en=ahora,
        canal_id=hallado.canal_id,
        diferencia=hallado.diferencia,
        es_comision=coincide_comision(
            hallado.total_libro,
            hallado.diferencia,
            next((c.porcentaje for c in canales if c.id == id_canal), None),
        ),
    )
    session.add(grupo)
    for r in hallado.renglones:
        r.grupo_id = grupo.id
    for m in hallado.movimientos:
        m.grupo_id = grupo.id
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.canal_mes",
        "grupo",
        str(grupo.id),
        {
            "canal": str(hallado.canal_id),
            "renglones": len(hallado.renglones),
            "movimientos": len(hallado.movimientos),
            "total_banco": str(hallado.total_banco),
            "total_libro": str(hallado.total_libro),
            "diferencia": str(hallado.diferencia),
            "es_comision": grupo.es_comision,
            "fecha": fecha.isoformat() if fecha else None,
        },
    )
    await session.commit()
    return hallado


async def conciliar_canal_elegidos(
    session: AsyncSession,
    alcance: Alcance,
    id_extracto: uuid.UUID,
    id_canal: uuid.UUID,
    ids_renglones: list[uuid.UUID],
    ids_movimientos: list[uuid.UUID],
    es_comision: bool = False,
    nota: str = "",
) -> CanalDelMes:
    """Concilia los cobros de un canal que la persona marcó en «Ver el día»: los lotes del
    banco con los cobros del libro, aunque no sumen lo mismo (la diferencia libro − banco queda
    en el resumen, como en «Conciliar el día»).

    Con ``es_comision``, la diferencia queda registrada como la comisión que descontó la empresa.
    Si la empresa descuenta, también se admiten cobros que el libro no le atribuye a nadie."""
    ext, lib = await _abierto(session, alcance, id_extracto)
    if not ids_renglones or not ids_movimientos:
        raise BancoInvalido("Marcá al menos un lote del banco y un cobro del libro.")
    canales = await canales_activos(session)
    canal = next((c for c in canales if c.id == id_canal), None)
    if canal is None:
        raise NoExiste("El canal no existe o no está activo.")
    renglones = await _renglones(session, ext)
    clases = _clasificar(renglones, canales, await _cuit_municipio(session))
    elegidos_r = await _renglones_sueltos(session, ext, ids_renglones)
    for r in elegidos_r:
        h = clases.get(r.id)
        if r.importe <= 0 or h is None or h.clase != Clase.RECAUDACION or h.canal.id != id_canal:
            raise BancoInvalido(f"El renglón «{r.concepto}» no es un cobro de {canal.nombre}.")
    elegidos_m = await _movimientos_libres(session, ext, lib, ids_movimientos)
    for m in elegidos_m:
        hallado = canal_del_libro(m.concepto, canales)
        propio = hallado is not None and hallado.id == id_canal
        sin_empresa = hallado is None and canal.acredita == Acredita.NETO
        if m.sentido != Sentido.INGRESO.value or not (propio or sin_empresa):
            raise BancoInvalido(f"El movimiento «{m.concepto}» no es un cobro de {canal.nombre}.")
    hallado_mes = CanalDelMes(id_canal, canal.nombre, elegidos_r, elegidos_m, CERO)
    if es_comision and canal.acredita != Acredita.NETO:
        raise BancoInvalido(
            f"{canal.nombre} acredita el total cobrado: la comisión la debita el banco aparte."
        )
    if es_comision and hallado_mes.diferencia <= 0:
        raise BancoInvalido(
            "No hay comisión para registrar: el banco acreditó lo mismo o más que lo marcado del "
            "libro."
        )
    firma = _firma(alcance.actor)
    grupo = GrupoModel(
        id=uuid.uuid4(),
        extracto_id=ext.id,
        automatico=False,
        conciliado_por=firma,
        conciliado_en=ahora_utc(),
        canal_id=id_canal,
        diferencia=hallado_mes.diferencia,
        es_comision=es_comision,
        nota=leer_nota(nota),
    )
    session.add(grupo)
    for r in elegidos_r:
        r.grupo_id = grupo.id
    for m in elegidos_m:
        m.grupo_id = grupo.id
    _evento(
        session,
        alcance.actor,
        "bancos.conciliacion.canal_elegidos",
        "grupo",
        str(grupo.id),
        {
            "canal": str(id_canal),
            "renglones": len(elegidos_r),
            "movimientos": len(elegidos_m),
            "total_banco": str(hallado_mes.total_banco),
            "total_libro": str(hallado_mes.total_libro),
            "diferencia": str(hallado_mes.diferencia),
            "es_comision": es_comision,
        },
    )
    await session.commit()
    return hallado_mes


async def _cuit_municipio(session: AsyncSession) -> str:
    cfg = await session.get(TesoreriaConfig, 1)
    return cfg.cuit_agente if cfg else ""


async def cerrar(session: AsyncSession, alcance: Alcance, id_extracto: uuid.UUID) -> ExtractoModel:
    ext, lib = await _abierto(session, alcance, id_extracto)
    antes = await _abiertos_antes(session, ext)
    if antes:
        raise BancoInvalido(
            f"Primero hay que cerrar la conciliación {_periodo(antes[0])}: los períodos de una "
            "cuenta se cierran en orden."
        )
    ultima = await session.scalar(
        select(ExtractoModel)
        .where(ExtractoModel.cuenta_id == ext.cuenta_id, ExtractoModel.cerrado.is_(True))
        .order_by(ExtractoModel.hasta.desc())
        .limit(1)
    )
    if ultima is not None and ext.saldo_inicial != ultima.saldo_final:
        raise BancoInvalido(
            f"La cuenta está conciliada hasta el {formatear_fecha(ultima.hasta)} con "
            f"{formatear_pesos(ultima.saldo_final)} y este extracto empieza el "
            f"{formatear_fecha(ext.desde)} con {formatear_pesos(ext.saldo_inicial)}: falta "
            "conciliar el período del medio."
        )
    renglones = await _renglones(session, ext)
    sueltos = [r for r in renglones if r.grupo_id is None]
    if sueltos:
        raise BancoInvalido(
            f"Faltan conciliar {len(sueltos)} renglón(es) del extracto: emparejalos con el libro "
            "o registralos en el libro."
        )
    pendientes = await _libres(session, ext, lib) + await _conciliados_despues(session, ext, lib)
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
    ext.diferencias_canal = res.diferencias_canal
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
            "diferencias_canal": str(res.diferencias_canal),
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
    sueltos = func.count(RenglonModel.id).filter(RenglonModel.grupo_id.is_(None))
    consulta = (
        select(ExtractoModel, CuentaModel, func.count(RenglonModel.id), sueltos)
        .join(CuentaModel, CuentaModel.id == ExtractoModel.cuenta_id)
        .outerjoin(RenglonModel, RenglonModel.extracto_id == ExtractoModel.id)
        .group_by(ExtractoModel.id, CuentaModel.id)
        # Las abiertas primero, en el orden en que se cierran; después las cerradas.
        .order_by(
            ExtractoModel.cerrado,
            case((ExtractoModel.cerrado.is_(False), ExtractoModel.hasta)),
            ExtractoModel.hasta.desc(),
        )
        .limit(300)
    )
    if id_cuenta is not None:
        consulta = consulta.where(ExtractoModel.cuenta_id == id_cuenta)
    return [
        FilaExtracto(e, c, int(n), int(s)) for e, c, n, s in (await session.execute(consulta)).all()
    ]
