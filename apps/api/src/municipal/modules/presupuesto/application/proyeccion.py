"""Proyección por sector, consolidado municipal y cierre versionado del anteproyecto."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.contabilidad.domain.clasificadores import formatear_codigo_partida
from municipal.modules.contabilidad.infrastructure.models import (
    ObjetoGastoModel,
    PartidaModel,
    SectorModel,
)
from municipal.modules.presupuesto.application.comun import (
    Alcance,
    NoExiste,
    ejercicio_abierto,
    evento,
    exigir_hacienda,
    exigir_sector,
    firma,
    obtener_ejercicio,
    partidas_habilitadas,
    sector_activo,
)
from municipal.modules.presupuesto.domain.reglas import (
    ETIQUETA_SECTOR,
    SECTOR_EDITABLE,
    EstadoEjercicio,
    EstadoNecesidad,
    EstadoSector,
    Metodo,
    PresupuestoInvalido,
    monto,
    motivo_obligatorio,
    sugerido,
    texto_largo,
    variacion_porcentual,
)
from municipal.modules.presupuesto.infrastructure.models import (
    CierreModel,
    EjecucionHistoricaModel,
    EjercicioModel,
    NecesidadModel,
    ProyeccionLineaModel,
    ProyeccionSectorModel,
)
from municipal.shared.domain.tiempo import ahora_utc

CERO = Decimal("0.00")


@dataclass(slots=True)
class Linea:
    partida_codigo: str
    codigo_formateado: str
    descripcion: str
    asignacion: str
    objeto_prefijo: str | None
    base_anterior: Decimal  # crédito vigente del año anterior (toda la partida)
    base_previa: Decimal  # crédito vigente de dos años antes
    sugerido: Decimal
    metodo: str
    monto_base: Decimal
    justificacion: str
    necesidades: Decimal  # necesidades aprobadas del sector imputadas a la partida
    cantidad_necesidades: int
    total: Decimal
    variacion: Decimal | None
    guardada: bool
    actualizado_en: str | None
    actualizado_por: str | None


@dataclass(slots=True)
class VistaSector:
    anio: int
    pauta: Decimal
    sector_codigo: str
    sector_nombre: str
    estado: str
    estado_etiqueta: str
    observacion_hacienda: str
    editable: bool
    lineas: list[Linea]
    total: Decimal
    total_necesidades: Decimal
    base_directas: Decimal
    total_directas: Decimal
    variacion_directas: Decimal | None
    lineas_propias: int


async def _historico(session: AsyncSession, anio: int) -> dict[str, Decimal]:
    filas = await session.execute(
        select(
            EjecucionHistoricaModel.partida_codigo, EjecucionHistoricaModel.credito_vigente
        ).where(EjecucionHistoricaModel.anio == anio)
    )
    return {codigo: valor for codigo, valor in filas.all()}


async def _estado_sector(
    session: AsyncSession, anio: int, sector: str, para_actualizar: bool = False
) -> ProyeccionSectorModel | None:
    return await session.get(ProyeccionSectorModel, (anio, sector), with_for_update=para_actualizar)


async def vista_sector(
    session: AsyncSession, alcance: Alcance, anio: int, sector: str
) -> VistaSector:
    exigir_sector(alcance, sector)
    ejercicio = await obtener_ejercicio(session, anio)
    sector_fila = await session.get(SectorModel, sector)
    if sector_fila is None:
        raise NoExiste("El sector no existe.")
    return await _vista(session, ejercicio, sector_fila, alcance.hacienda)


async def _vista(
    session: AsyncSession, ejercicio: EjercicioModel, sector: SectorModel, hacienda: bool
) -> VistaSector:
    anio, pauta = ejercicio.anio, ejercicio.pauta_porcentaje
    estado_fila = await _estado_sector(session, anio, sector.codigo)
    estado = EstadoSector(estado_fila.estado) if estado_fila else EstadoSector.SIN_CARGA
    abierto = ejercicio.estado == EstadoEjercicio.PREPARACION
    # Mientras el sector prepara su proyección, la base histórica sigue a la pauta vigente. Al
    # enviarla queda fija (se guarda) y ya no cambia si Hacienda modifica la pauta.
    sigue_pauta = estado in SECTOR_EDITABLE and abierto
    editable = abierto and (hacienda or estado in SECTOR_EDITABLE)

    partidas = await partidas_habilitadas(session, sector.codigo)
    anterior = await _historico(session, anio - 1)
    previa = await _historico(session, anio - 2)
    guardadas = {
        f.partida_codigo: f
        for f in (
            await session.execute(
                select(ProyeccionLineaModel).where(
                    ProyeccionLineaModel.anio == anio,
                    ProyeccionLineaModel.sector_codigo == sector.codigo,
                )
            )
        ).scalars()
    }
    necesidades: dict[str, tuple[Decimal, int]] = {
        p: (Decimal(t), int(n))
        for p, t, n in (
            await session.execute(
                select(
                    NecesidadModel.partida_codigo,
                    func.sum(NecesidadModel.costo_total),
                    func.count(),
                )
                .where(
                    NecesidadModel.anio == anio,
                    NecesidadModel.sector_codigo == sector.codigo,
                    NecesidadModel.estado == EstadoNecesidad.APROBADA,
                )
                .group_by(NecesidadModel.partida_codigo)
            )
        ).all()
        if p is not None
    }

    lineas: list[Linea] = []
    for p in partidas:
        directa = p.asignacion == "directa"
        base_anterior = anterior.get(p.codigo, CERO)
        # La ejecución de una compartida existe solo consolidada para todo el Ejecutivo: no hay
        # base por sector, así que no se sugiere monto.
        sug = sugerido(base_anterior, pauta) if directa else CERO
        guardada = guardadas.get(p.codigo)
        metodo = Metodo(guardada.metodo) if guardada else Metodo.HISTORICO
        if metodo is Metodo.HISTORICO and (sigue_pauta or guardada is None):
            base = sug
        else:
            base = guardada.monto_base if guardada else sug
        nec_total, nec_cant = necesidades.get(p.codigo, (CERO, 0))
        total = base + nec_total
        lineas.append(
            Linea(
                partida_codigo=p.codigo,
                codigo_formateado=formatear_codigo_partida(p.codigo),
                descripcion=p.descripcion,
                asignacion=p.asignacion or "",
                objeto_prefijo=p.objeto_prefijo,
                base_anterior=base_anterior,
                base_previa=previa.get(p.codigo, CERO),
                sugerido=sug,
                metodo=metodo.value,
                monto_base=base,
                justificacion=guardada.justificacion if guardada else "",
                necesidades=nec_total,
                cantidad_necesidades=nec_cant,
                total=total,
                variacion=variacion_porcentual(total, base_anterior) if directa else None,
                guardada=guardada is not None,
                actualizado_en=guardada.actualizado_en.isoformat() if guardada else None,
                actualizado_por=guardada.actualizado_por if guardada else None,
            )
        )
    directas = [x for x in lineas if x.asignacion == "directa"]
    base_directas = sum((x.base_anterior for x in directas), CERO)
    total_directas = sum((x.total for x in directas), CERO)
    return VistaSector(
        anio=anio,
        pauta=pauta,
        sector_codigo=sector.codigo,
        sector_nombre=sector.nombre,
        estado=estado.value,
        estado_etiqueta=ETIQUETA_SECTOR[estado],
        observacion_hacienda=estado_fila.observacion_hacienda if estado_fila else "",
        editable=editable,
        lineas=lineas,
        total=sum((x.total for x in lineas), CERO),
        total_necesidades=sum((x.necesidades for x in lineas), CERO),
        base_directas=base_directas,
        total_directas=total_directas,
        variacion_directas=variacion_porcentual(total_directas, base_directas),
        lineas_propias=sum(1 for x in lineas if x.metodo == Metodo.PROPIO),
    )


async def _asegurar_estado(
    session: AsyncSession, alcance: Alcance, anio: int, sector: str
) -> ProyeccionSectorModel:
    fila = await _estado_sector(session, anio, sector, para_actualizar=True)
    if fila is None:
        fila = ProyeccionSectorModel(
            anio=anio,
            sector_codigo=sector,
            estado=EstadoSector.BORRADOR,
            observacion_hacienda="",
            actualizado_en=ahora_utc(),
            actualizado_por=firma(alcance.actor),
        )
        session.add(fila)
        await session.flush()
    return fila


async def guardar_linea(
    session: AsyncSession,
    alcance: Alcance,
    anio: int,
    sector: str,
    partida: str,
    metodo: str,
    monto_base: Decimal | None,
    justificacion: str,
) -> None:
    exigir_sector(alcance, sector)
    ejercicio = await ejercicio_abierto(session, anio)
    await sector_activo(session, sector)
    estado = await _asegurar_estado(session, alcance, anio, sector)
    if not alcance.hacienda and EstadoSector(estado.estado) not in SECTOR_EDITABLE:
        raise PresupuestoInvalido(
            "La proyección del sector ya fue enviada a Hacienda. Si hay que cambiarla, Hacienda "
            "tiene que devolverla."
        )
    p = await session.get(PartidaModel, partida)
    habilitadas = {x.codigo for x in await partidas_habilitadas(session, sector)}
    if p is None or partida not in habilitadas:
        raise PresupuestoInvalido("Esa partida no está habilitada para el sector.")
    try:
        met = Metodo(metodo)
    except ValueError as exc:
        raise PresupuestoInvalido("Elegí cómo se calcula la base.") from exc
    if met is Metodo.HISTORICO:
        base = (
            sugerido(
                (await _historico(session, anio - 1)).get(partida, CERO), ejercicio.pauta_porcentaje
            )
            if p.asignacion == "directa"
            else CERO
        )
        just = texto_largo(justificacion, "La justificación", 2000)
    else:
        if monto_base is None:
            raise PresupuestoInvalido("Indicá el monto.")
        base = monto(monto_base, "El monto")
        just = texto_largo(justificacion, "La justificación", 2000)
        if len(just) < 3:
            raise PresupuestoInvalido("Explicá de dónde sale el monto propio.")
    linea = await session.get(ProyeccionLineaModel, (anio, sector, partida), with_for_update=True)
    anterior = {"metodo": linea.metodo, "monto_base": str(linea.monto_base)} if linea else None
    if linea is None:
        linea = ProyeccionLineaModel(anio=anio, sector_codigo=sector, partida_codigo=partida)
        session.add(linea)
    linea.metodo, linea.monto_base, linea.justificacion = met.value, base, just
    linea.actualizado_en, linea.actualizado_por = ahora_utc(), firma(alcance.actor)
    evento(
        session,
        alcance.actor,
        "guardar_linea_proyeccion",
        "proyeccion",
        f"{anio}/{sector}/{partida}",
        {"anterior": anterior, "nuevo": {"metodo": met.value, "monto_base": str(base)}},
    )
    await session.commit()


async def _fijar_lineas(
    session: AsyncSession, alcance: Alcance, ejercicio: EjercicioModel, sector: SectorModel
) -> VistaSector:
    """Guarda la base de todas las líneas, para que no cambie si después cambia la pauta."""
    vista = await _vista(session, ejercicio, sector, alcance.hacienda)
    ahora = ahora_utc()
    for x in vista.lineas:
        linea = await session.get(
            ProyeccionLineaModel, (ejercicio.anio, sector.codigo, x.partida_codigo)
        )
        if linea is None:
            session.add(
                ProyeccionLineaModel(
                    anio=ejercicio.anio,
                    sector_codigo=sector.codigo,
                    partida_codigo=x.partida_codigo,
                    metodo=x.metodo,
                    monto_base=x.monto_base,
                    justificacion="",
                    actualizado_en=ahora,
                    actualizado_por=firma(alcance.actor),
                )
            )
        elif linea.monto_base != x.monto_base:
            linea.monto_base = x.monto_base
    return vista


async def _transicion(
    session: AsyncSession,
    alcance: Alcance,
    anio: int,
    sector: str,
    origen: set[EstadoSector],
    destino: EstadoSector,
    accion: str,
    observacion: str = "",
    error: str = "",
) -> None:
    ejercicio = await ejercicio_abierto(session, anio)
    sector_fila = await sector_activo(session, sector)
    estado = await _asegurar_estado(session, alcance, anio, sector)
    if EstadoSector(estado.estado) not in origen:
        raise PresupuestoInvalido(error)
    total = CERO
    if destino is EstadoSector.ENVIADA:
        total = (await _fijar_lineas(session, alcance, ejercicio, sector_fila)).total
    anterior = estado.estado
    estado.estado = destino.value
    if destino is not EstadoSector.ENVIADA:
        estado.observacion_hacienda = observacion
    estado.actualizado_en, estado.actualizado_por = ahora_utc(), firma(alcance.actor)
    evento(
        session,
        alcance.actor,
        accion,
        "proyeccion",
        f"{anio}/{sector}",
        {
            "origen": anterior,
            "destino": destino.value,
            "observacion": observacion,
            "total": str(total),
        },
    )
    await session.commit()


async def enviar(session: AsyncSession, alcance: Alcance, anio: int, sector: str) -> None:
    exigir_sector(alcance, sector)
    await _transicion(
        session,
        alcance,
        anio,
        sector,
        set(SECTOR_EDITABLE),
        EstadoSector.ENVIADA,
        "enviar_proyeccion",
        error="La proyección ya fue enviada a Hacienda.",
    )


async def aprobar(
    session: AsyncSession, alcance: Alcance, anio: int, sector: str, observacion: str
) -> None:
    exigir_hacienda(alcance)
    await _transicion(
        session,
        alcance,
        anio,
        sector,
        {EstadoSector.ENVIADA},
        EstadoSector.APROBADA,
        "aprobar_proyeccion",
        texto_largo(observacion, "La observación", 1000),
        "Solo se aprueba una proyección enviada por el sector.",
    )


async def devolver(
    session: AsyncSession, alcance: Alcance, anio: int, sector: str, observacion: str
) -> None:
    exigir_hacienda(alcance)
    await _transicion(
        session,
        alcance,
        anio,
        sector,
        {EstadoSector.ENVIADA, EstadoSector.APROBADA},
        EstadoSector.DEVUELTA,
        "devolver_proyeccion",
        motivo_obligatorio(observacion, "qué tiene que corregir el sector"),
        "Solo se devuelve una proyección enviada o aprobada.",
    )


# --- Consolidado ----------------------------------------------------------------------------


@dataclass(slots=True)
class AperturaSector:
    codigo: str
    nombre: str
    total: Decimal


@dataclass(slots=True)
class PartidaConsolidada:
    codigo: str
    codigo_formateado: str
    descripcion: str
    asignacion: str
    objeto_prefijo: str | None
    base_previa: Decimal
    base_anterior: Decimal
    proyectado: Decimal
    variacion: Decimal | None
    sectores: list[AperturaSector] = field(default_factory=list)


@dataclass(slots=True)
class SectorConsolidado:
    codigo: str
    nombre: str
    estado: str
    estado_etiqueta: str
    observacion_hacienda: str
    base_directas: Decimal
    proyectado: Decimal
    necesidades_aprobadas: Decimal
    necesidades_pendientes: int
    variacion_directas: Decimal | None


@dataclass(slots=True)
class ObjetoConsolidado:
    prefijo: str
    nombre: str
    base_anterior: Decimal
    proyectado: Decimal
    variacion: Decimal | None


@dataclass(slots=True)
class Consolidado:
    anio: int
    estado: str
    version: int
    pauta: Decimal
    total_previa: Decimal
    total_anterior: Decimal
    total_proyectado: Decimal
    variacion: Decimal | None
    partidas: list[PartidaConsolidada]
    sectores: list[SectorConsolidado]
    objetos: list[ObjetoConsolidado]
    sin_sector: list[str]
    pendientes_revision: list[str]


async def consolidado(session: AsyncSession, alcance: Alcance, anio: int) -> Consolidado:
    exigir_hacienda(alcance)
    ejercicio = await obtener_ejercicio(session, anio)
    return await _consolidar(session, ejercicio, alcance.hacienda)


async def _consolidar(
    session: AsyncSession, ejercicio: EjercicioModel, hacienda: bool
) -> Consolidado:
    anio = ejercicio.anio
    sectores = list(
        (
            await session.execute(
                select(SectorModel).where(SectorModel.activo.is_(True)).order_by(SectorModel.nombre)
            )
        ).scalars()
    )
    todas = list(
        (
            await session.execute(
                select(PartidaModel)
                .where(PartidaModel.activo.is_(True), PartidaModel.tipo == "gasto")
                .order_by(PartidaModel.codigo)
            )
        ).scalars()
    )
    anterior = await _historico(session, anio - 1)
    previa = await _historico(session, anio - 2)
    partidas: dict[str, PartidaConsolidada] = {
        p.codigo: PartidaConsolidada(
            codigo=p.codigo,
            codigo_formateado=formatear_codigo_partida(p.codigo),
            descripcion=p.descripcion,
            asignacion=p.asignacion or "",
            objeto_prefijo=p.objeto_prefijo,
            base_previa=previa.get(p.codigo, CERO),
            base_anterior=anterior.get(p.codigo, CERO),
            proyectado=CERO,
            variacion=None,
        )
        for p in todas
    }
    pendientes: dict[str, int] = {
        sector: int(cantidad)
        for sector, cantidad in (
            await session.execute(
                select(NecesidadModel.sector_codigo, func.count())
                .where(
                    NecesidadModel.anio == anio, NecesidadModel.estado == EstadoNecesidad.ENVIADA
                )
                .group_by(NecesidadModel.sector_codigo)
            )
        ).all()
    }
    resumen_sectores: list[SectorConsolidado] = []
    for s in sectores:
        vista = await _vista(session, ejercicio, s, hacienda)
        for x in vista.lineas:
            pc = partidas.get(x.partida_codigo)
            if pc is None:
                continue
            pc.proyectado += x.total
            if x.total:
                pc.sectores.append(AperturaSector(s.codigo, s.nombre, x.total))
        resumen_sectores.append(
            SectorConsolidado(
                codigo=s.codigo,
                nombre=s.nombre,
                estado=vista.estado,
                estado_etiqueta=vista.estado_etiqueta,
                observacion_hacienda=vista.observacion_hacienda,
                base_directas=vista.base_directas,
                proyectado=vista.total,
                necesidades_aprobadas=vista.total_necesidades,
                necesidades_pendientes=int(pendientes.get(s.codigo, 0)),
                variacion_directas=vista.variacion_directas,
            )
        )
    for pc in partidas.values():
        pc.variacion = variacion_porcentual(pc.proyectado, pc.base_anterior)
    nombres_objeto: dict[str, str] = {
        prefijo: nombre
        for prefijo, nombre in (
            await session.execute(select(ObjetoGastoModel.prefijo, ObjetoGastoModel.nombre))
        ).all()
    }
    por_objeto: dict[str, list[Decimal]] = defaultdict(lambda: [CERO, CERO])
    for pc in partidas.values():
        clave = pc.objeto_prefijo or "sin objeto"
        por_objeto[clave][0] += pc.base_anterior
        por_objeto[clave][1] += pc.proyectado
    objetos = [
        ObjetoConsolidado(
            prefijo=k,
            nombre=nombres_objeto.get(k, "Sin objeto del gasto"),
            base_anterior=v[0],
            proyectado=v[1],
            variacion=variacion_porcentual(v[1], v[0]),
        )
        for k, v in sorted(por_objeto.items())
    ]
    habilitadas: set[str] = set()
    for s in sectores:
        habilitadas |= {p.codigo for p in await partidas_habilitadas(session, s.codigo)}
    sin_sector = [
        f"{pc.codigo_formateado} {pc.descripcion}"
        for pc in partidas.values()
        if pc.codigo not in habilitadas
    ]
    total_anterior = sum((p.base_anterior for p in partidas.values()), CERO)
    total_proyectado = sum((p.proyectado for p in partidas.values()), CERO)
    return Consolidado(
        anio=anio,
        estado=ejercicio.estado,
        version=ejercicio.version,
        pauta=ejercicio.pauta_porcentaje,
        total_previa=sum((p.base_previa for p in partidas.values()), CERO),
        total_anterior=total_anterior,
        total_proyectado=total_proyectado,
        variacion=variacion_porcentual(total_proyectado, total_anterior),
        partidas=list(partidas.values()),
        sectores=resumen_sectores,
        objetos=objetos,
        sin_sector=sin_sector,
        pendientes_revision=[
            s.nombre for s in resumen_sectores if s.estado == EstadoSector.ENVIADA
        ],
    )


def _a_json(valor: Any) -> Any:
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, dict):
        return {k: _a_json(v) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_a_json(v) for v in valor]
    return valor


async def cerrar(session: AsyncSession, alcance: Alcance, anio: int) -> EjercicioModel:
    exigir_hacienda(alcance)
    ejercicio = await ejercicio_abierto(session, anio, para_actualizar=True)
    datos = await _consolidar(session, ejercicio, True)
    if datos.pendientes_revision:
        raise PresupuestoInvalido(
            "Hay proyecciones esperando revisión de Hacienda: "
            + ", ".join(datos.pendientes_revision)
            + ". Aprobalas o devolvelas antes de cerrar."
        )
    pendientes = sum(s.necesidades_pendientes for s in datos.sectores)
    if pendientes:
        raise PresupuestoInvalido(
            f"Hay {pendientes} necesidades enviadas sin revisar. "
            "Aprobalas o devolvelas antes de cerrar."
        )
    ejercicio.version += 1
    ejercicio.estado = EstadoEjercicio.CERRADO
    datos.version, datos.estado = ejercicio.version, EstadoEjercicio.CERRADO
    ejercicio.actualizado_en, ejercicio.actualizado_por = ahora_utc(), firma(alcance.actor)
    session.add(
        CierreModel(
            id=uuid.uuid7(),
            anio=anio,
            version=ejercicio.version,
            accion="cerrar",
            total=datos.total_proyectado,
            consolidado=_a_json(asdict(datos)),
            ocurrido_en=ahora_utc(),
            actor_id=alcance.actor.id,
            actor_nombre=firma(alcance.actor),
        )
    )
    evento(
        session,
        alcance.actor,
        "cerrar_anteproyecto",
        "ejercicio",
        str(anio),
        {"version": ejercicio.version, "total": str(datos.total_proyectado)},
    )
    await session.commit()
    return ejercicio


async def reabrir(
    session: AsyncSession, alcance: Alcance, anio: int, motivo: str
) -> EjercicioModel:
    exigir_hacienda(alcance)
    ejercicio = await obtener_ejercicio(session, anio, para_actualizar=True)
    if ejercicio.estado != EstadoEjercicio.CERRADO:
        raise PresupuestoInvalido("El anteproyecto no está cerrado.")
    otro = await session.scalar(
        select(EjercicioModel.anio).where(
            EjercicioModel.estado == EstadoEjercicio.PREPARACION, EjercicioModel.anio != anio
        )
    )
    if otro is not None:
        raise PresupuestoInvalido(
            f"El anteproyecto {otro} está en preparación. Cerralo antes de reabrir {anio}."
        )
    razon = motivo_obligatorio(motivo, "por qué se reabre")
    ejercicio.estado = EstadoEjercicio.PREPARACION
    ejercicio.actualizado_en, ejercicio.actualizado_por = ahora_utc(), firma(alcance.actor)
    session.add(
        CierreModel(
            id=uuid.uuid7(),
            anio=anio,
            version=ejercicio.version,
            accion="reabrir",
            total=CERO,
            consolidado={"motivo": razon},
            ocurrido_en=ahora_utc(),
            actor_id=alcance.actor.id,
            actor_nombre=firma(alcance.actor),
        )
    )
    evento(
        session,
        alcance.actor,
        "reabrir_anteproyecto",
        "ejercicio",
        str(anio),
        {"version": ejercicio.version, "motivo": razon},
    )
    await session.commit()
    return ejercicio


async def historial(session: AsyncSession, alcance: Alcance, anio: int) -> list[CierreModel]:
    exigir_hacienda(alcance)
    await obtener_ejercicio(session, anio)
    consulta = (
        select(CierreModel).where(CierreModel.anio == anio).order_by(CierreModel.ocurrido_en.desc())
    )
    return list((await session.execute(consulta)).scalars().all())


async def version_cerrada(
    session: AsyncSession, alcance: Alcance, anio: int, version: int
) -> CierreModel:
    exigir_hacienda(alcance)
    fila = (
        await session.execute(
            select(CierreModel).where(
                CierreModel.anio == anio,
                CierreModel.version == version,
                CierreModel.accion == "cerrar",
            )
        )
    ).scalar_one_or_none()
    if fila is None:
        raise NoExiste("No existe esa versión cerrada.")
    return fila
