"""Rutas de inspección: qué se puede sumar, armado, asignación, cierre y resultados.

Las arma y las cierra Comercio. Las recorre el inspector asignado (ver ``inspector``). Acá solo
hay inspecciones municipales: las visitas para sumar comercios a la tarjeta siguen en Riva+.
"""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.habilitaciones.application.padron import domicilio_de, nombre_de
from municipal.modules.habilitaciones.application.servicio import (
    NoExiste,
    Repetido,
    exigir_opera,
    exigir_ve,
)
from municipal.modules.habilitaciones.domain.direcciones import SIN, analizar
from municipal.modules.habilitaciones.domain.reglas import EstadoHabilitacion, HabilitacionInvalida
from municipal.modules.habilitaciones.domain.ruta import (
    Clave,
    EstadoRuta,
    ParadaOrden,
    Punto,
    ResultadoParada,
    distancia_a_tramo_m,
    ordenar_paradas,
    precision,
)
from municipal.modules.habilitaciones.infrastructure.models import (
    CalleModel,
    DerivacionModel,
    HabilitacionModel,
    InspectorModel,
    PadronModel,
    ParadaModel,
    RelevamientoModel,
    RutaModel,
    VarianteCalleModel,
)
from municipal.shared.domain.tiempo import ahora_utc, fecha_local

MAX_PARADAS = 300
MAX_DIAS = 366
OCUPADO = "Ese inspector ya tiene una ruta abierta para ese día."
MOTIVO_HABILITACION = "Inspección de habilitación"


@dataclass(frozen=True, slots=True)
class Ruta:
    ruta: RutaModel
    inspector: str
    paradas: list[ParadaModel]


def _entero(valor: str | None) -> int | None:
    return int(valor) if valor and valor.isdigit() else None


# --- Qué se puede sumar a una ruta --------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FiltroCandidatos:
    rubro: str = ""
    localidad: str = ""
    investigado: bool | None = None
    sin_visita_meses: int | None = None


async def candidatos_padron(
    session: AsyncSession, alcance: Alcance, f: FiltroCandidatos
) -> list[PadronModel]:
    await exigir_opera(session, alcance)
    if not (f.rubro or f.localidad or f.investigado is not None or f.sin_visita_meses):
        raise HabilitacionInvalida("Elegí al menos un filtro.")
    consulta = select(PadronModel)
    if f.rubro:
        consulta = consulta.where(PadronModel.rubro == f.rubro)
    if f.localidad:
        consulta = consulta.where(
            or_(
                PadronModel.localidad == f.localidad,
                PadronModel.domicilio_declarado.ilike(f"%{f.localidad}%"),
            )
        )
    if f.investigado is not None:
        consulta = consulta.where(PadronModel.investigado.is_(f.investigado))
    if f.sin_visita_meses:
        desde = ahora_utc() - timedelta(days=round(f.sin_visita_meses * 30.44))
        visitados = select(RelevamientoModel.padron_id).where(
            RelevamientoModel.padron_id.is_not(None), RelevamientoModel.fecha_visita > desde
        )
        consulta = consulta.where(PadronModel.id.not_in(visitados))
    filas = await session.scalars(consulta.order_by(PadronModel.razon_social).limit(MAX_PARADAS))
    return list(filas)


def _en_ruta_abierta(columna: Any) -> Any:
    """Ya está en una ruta sin cerrar y todavía no se la marcó."""
    return (
        select(columna)
        .join(RutaModel, RutaModel.id == ParadaModel.ruta_id)
        .where(
            columna.is_not(None),
            ParadaModel.resultado.is_(None),
            RutaModel.estado != EstadoRuta.CERRADA.value,
        )
    )


async def candidatas(
    session: AsyncSession, alcance: Alcance
) -> tuple[list[HabilitacionModel], list[DerivacionModel]]:
    """Habilitaciones que Comercio mandó a inspeccionar y pedidos de Atención al Vecino."""
    await exigir_opera(session, alcance)
    habs = await session.scalars(
        select(HabilitacionModel)
        .where(
            HabilitacionModel.inspeccion_pedida_en.is_not(None),
            HabilitacionModel.estado.in_(
                (EstadoHabilitacion.PROVISORIA.value, EstadoHabilitacion.CON_OBSERVACIONES.value)
            ),
            HabilitacionModel.id.not_in(_en_ruta_abierta(ParadaModel.habilitacion_id)),
        )
        .order_by(HabilitacionModel.inspeccion_pedida_en)
        .limit(MAX_PARADAS)
    )
    derivaciones = await session.scalars(
        select(DerivacionModel)
        .where(
            DerivacionModel.estado == "PENDIENTE",
            DerivacionModel.id.not_in(_en_ruta_abierta(ParadaModel.derivacion_id)),
        )
        .order_by(DerivacionModel.recibida_en)
        .limit(MAX_PARADAS)
    )
    return list(habs), list(derivaciones)


# --- Un tramo de calle ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EnTramo:
    comercio: PadronModel
    sobre_la_calle: bool
    distancia_m: int | None


@dataclass(frozen=True, slots=True)
class Tramo:
    comercios: list[EnTramo]
    aviso: str


async def _nombres_de_calle(session: AsyncSession, normalizado: str) -> set[str]:
    """El nombre y todas las formas conocidas de escribir la misma calle."""
    por_variante = select(VarianteCalleModel.calle_id).where(
        VarianteCalleModel.normalizada == normalizado
    )
    filas = await session.execute(
        select(CalleModel.nombre_normalizado, VarianteCalleModel.normalizada)
        .outerjoin(VarianteCalleModel, VarianteCalleModel.calle_id == CalleModel.id)
        .where(or_(CalleModel.nombre_normalizado == normalizado, CalleModel.id.in_(por_variante)))
    )
    return {normalizado} | {n for fila in filas for n in fila if n}


async def tramo(
    session: AsyncSession, alcance: Alcance, calle: str, desde: int, hasta: int, radio_m: int
) -> Tramo:
    """Comercios sobre una calle, entre dos números, y los que están a menos de ``radio_m``. El
    domicilio decide quién está en el tramo; las coordenadas solo suman los de alrededor."""
    await exigir_opera(session, alcance)
    pedida = analizar(calle)
    if not pedida.nombre_normalizado:
        raise HabilitacionInvalida("Escribí la calle.")
    desde, hasta = sorted((desde, hasta))
    nombres = await _nombres_de_calle(session, pedida.nombre_normalizado)
    sobre: list[tuple[int, PadronModel]] = []
    resto: list[PadronModel] = []
    for c in await session.scalars(select(PadronModel)):
        d = analizar(domicilio_de(c))
        numero = _entero(d.numero)
        if (
            numero is not None
            and desde <= numero <= hasta
            and d.nombre_normalizado in nombres
            and pedida.cardinal in (SIN, d.cardinal)
        ):
            sobre.append((numero, c))
        else:
            resto.append(c)
    sobre.sort(key=lambda x: (x[0], str(x[1].id)))
    puntos: list[Punto] = [
        (c.lat, c.lon) for _, c in sobre if c.lat is not None and c.lon is not None
    ]
    salida = [EnTramo(c, True, None) for _, c in sobre]
    if puntos and radio_m:
        cerca = [
            (distancia_a_tramo_m((c.lat, c.lon), puntos[0], puntos[-1]), c)
            for c in resto
            if c.lat is not None and c.lon is not None
        ]
        cerca.sort(key=lambda x: (x[0], str(x[1].id)))
        salida += [EnTramo(c, False, round(m)) for m, c in cerca if m <= radio_m]
    aviso = ""
    if not sobre:
        aviso = "No hay comercios con domicilio en ese tramo."
    elif not puntos and radio_m:
        aviso = "Ninguno tiene ubicación en el mapa: no se pueden buscar los de alrededor."
    elif len(puntos) == 1 and radio_m:
        aviso = "Solo uno tiene ubicación en el mapa: los de alrededor se midieron desde ahí."
    return Tramo(salida[:MAX_PARADAS], aviso)


# --- Armado --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Cruda:
    nombre: str
    domicilio: str
    lat: float | None
    lon: float | None
    inscripcion: str = ""
    motivo: str = ""
    refs: dict[str, uuid.UUID | None] = field(default_factory=dict)


async def _por_ids[M](session: AsyncSession, modelo: type[M], ids: Sequence[uuid.UUID]) -> list[M]:
    if not ids:
        return []
    pk = modelo.id  # type: ignore[attr-defined]
    filas = {f.id: f for f in await session.scalars(select(modelo).where(pk.in_(ids)))}  # type: ignore[attr-defined]
    if len(filas) != len(set(ids)):
        raise NoExiste("Algo de lo elegido ya no está disponible. Volvé a buscarlo.")
    return [filas[i] for i in dict.fromkeys(ids)]


async def _crudas(
    session: AsyncSession,
    comercios: Sequence[uuid.UUID],
    habilitaciones: Sequence[uuid.UUID],
    derivaciones: Sequence[uuid.UUID],
) -> list[_Cruda]:
    salida = [
        _Cruda(
            nombre_de(c),
            domicilio_de(c),
            c.lat,
            c.lon,
            c.inscripcion_visible,
            refs={"padron_id": c.id},
        )
        for c in await _por_ids(session, PadronModel, comercios)
    ]
    for h in await _por_ids(session, HabilitacionModel, habilitaciones):
        if h.inspeccion_pedida_en is None:
            raise HabilitacionInvalida(f"{h.nombre}: primero hay que mandarla a inspeccionar.")
        c = await session.get(PadronModel, h.padron_id) if h.padron_id else None
        salida.append(
            _Cruda(
                h.nombre,
                h.domicilio,
                c.lat if c else None,
                c.lon if c else None,
                c.inscripcion_visible if c else "",
                MOTIVO_HABILITACION,
                {"habilitacion_id": h.id, "padron_id": h.padron_id},
            )
        )
    for d in await _por_ids(session, DerivacionModel, derivaciones):
        if d.estado != "PENDIENTE":
            raise Repetido("Un pedido de Atención al Vecino ya está en otra ruta.")
        salida.append(
            _Cruda(
                d.referencia or f"Reclamo {d.codigo}".strip(),
                d.domicilio,
                d.lat,
                d.lon,
                motivo=d.detalle,
                refs={"derivacion_id": d.id},
            )
        )
    return salida


async def _paradas(session: AsyncSession, crudas: Sequence[_Cruda]) -> list[ParadaModel]:
    ordenables: list[ParadaOrden] = []
    for i, c in enumerate(crudas):
        d = analizar(c.domicilio)
        ordenables.append(
            ParadaOrden(
                f"{i:04d}", d.nombre_normalizado, _entero(d.numero), d.cardinal, c.lat, c.lon
            )
        )
    puntos: dict[Clave, Punto] = {}
    for calle in await session.scalars(
        select(CalleModel).where(
            CalleModel.nombre_normalizado.in_({p.calle for p in ordenables}),
            CalleModel.lat.is_not(None),
            CalleModel.lon.is_not(None),
        )
    ):
        assert calle.lat is not None and calle.lon is not None
        puntos[(calle.nombre_normalizado, calle.cardinal)] = (calle.lat, calle.lon)
    return [
        ParadaModel(
            id=uuid.uuid4(),
            orden=orden,
            nombre=crudas[int(p.id)].nombre[:200],
            domicilio=crudas[int(p.id)].domicilio[:300],
            inscripcion=crudas[int(p.id)].inscripcion,
            motivo=crudas[int(p.id)].motivo,
            calle=p.calle[:200],
            numero=p.numero,
            cardinal=p.cardinal,
            lat=p.lat,
            lon=p.lon,
            precision=precision(p),
            observaciones="",
            **crudas[int(p.id)].refs,
        )
        for orden, p in enumerate(ordenar_paradas(ordenables, puntos))
    ]


async def _inspector_asignable(session: AsyncSession, id_inspector: uuid.UUID) -> InspectorModel:
    i = await session.get(InspectorModel, id_inspector)
    if i is None:
        raise NoExiste("El inspector no existe.")
    if not i.activo:
        raise HabilitacionInvalida(f"{i.nombre} está dado de baja como inspector.")
    if not i.email:
        raise HabilitacionInvalida(f"{i.nombre} todavía no tiene usuario para recibir rutas.")
    return i


async def crear(
    session: AsyncSession,
    alcance: Alcance,
    *,
    fecha: date,
    nombre: str,
    inspector_id: uuid.UUID | None,
    comercios: Sequence[uuid.UUID],
    habilitaciones: Sequence[uuid.UUID],
    derivaciones: Sequence[uuid.UUID],
) -> Ruta:
    await exigir_opera(session, alcance)
    cantidad = len({*comercios, *habilitaciones, *derivaciones})
    if not cantidad:
        raise HabilitacionInvalida("Elegí al menos un lugar para visitar.")
    if cantidad > MAX_PARADAS:
        raise HabilitacionInvalida(f"Una ruta tiene hasta {MAX_PARADAS} paradas.")
    if inspector_id is not None:
        await _inspector_asignable(session, inspector_id)
    # Dos personas armando rutas a la vez no pueden llevarse la misma habilitación.
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext("habilitaciones.ruta"))))
    libres_h, libres_d = await candidatas(session, alcance)
    ocupadas = set(habilitaciones) - {h.id for h in libres_h}
    if ocupadas or set(derivaciones) - {d.id for d in libres_d}:
        raise Repetido("Una de las inspecciones elegidas ya está en otra ruta o ya se hizo.")
    paradas = await _paradas(
        session, await _crudas(session, comercios, habilitaciones, derivaciones)
    )
    ruta = RutaModel(
        id=uuid.uuid4(),
        nombre=(" ".join(nombre.split()) or f"Ruta del {fecha:%d/%m/%Y}")[:160],
        fecha=fecha,
        inspector_id=inspector_id,
        estado=EstadoRuta.PLANIFICADA.value,
        creada_por=_firma(alcance.actor),
        creada_en=ahora_utc(),
    )
    session.add(ruta)
    await _flush(session)
    for p in paradas:
        p.ruta_id = ruta.id
        session.add(p)
    for d in await _por_ids(session, DerivacionModel, derivaciones):
        d.estado = "EN_RUTA"
    _evento(
        session,
        alcance.actor,
        "habilitaciones.ruta_creada",
        "ruta",
        str(ruta.id),
        {
            "fecha": fecha.isoformat(),
            "inspector": str(inspector_id or ""),
            "paradas": len(paradas),
        },
    )
    await session.commit()
    return await ver(session, ruta.id)


async def _flush(session: AsyncSession) -> None:
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise Repetido(OCUPADO) from exc


async def ver(session: AsyncSession, id_ruta: uuid.UUID) -> Ruta:
    fila = (
        await session.execute(
            select(RutaModel, InspectorModel.nombre)
            .outerjoin(InspectorModel, InspectorModel.id == RutaModel.inspector_id)
            .where(RutaModel.id == id_ruta)
        )
    ).first()
    if fila is None:
        raise NoExiste("La ruta no existe.")
    paradas = await session.scalars(
        select(ParadaModel).where(ParadaModel.ruta_id == id_ruta).order_by(ParadaModel.orden)
    )
    return Ruta(fila[0], fila[1] or "", list(paradas))


async def una(session: AsyncSession, alcance: Alcance, id_ruta: uuid.UUID) -> Ruta:
    await exigir_ve(session, alcance)
    return await ver(session, id_ruta)


async def _abierta(session: AsyncSession, id_ruta: uuid.UUID) -> RutaModel:
    ruta = await session.get(RutaModel, id_ruta, with_for_update=True)
    if ruta is None:
        raise NoExiste("La ruta no existe.")
    if ruta.estado == EstadoRuta.CERRADA.value:
        raise HabilitacionInvalida("La ruta está cerrada.")
    return ruta


async def reordenar(
    session: AsyncSession, alcance: Alcance, id_ruta: uuid.UUID, orden: Sequence[uuid.UUID]
) -> Ruta:
    await exigir_opera(session, alcance)
    await _abierta(session, id_ruta)
    paradas = {
        p.id: p
        for p in await session.scalars(select(ParadaModel).where(ParadaModel.ruta_id == id_ruta))
    }
    if len(orden) != len(paradas) or set(orden) != set(paradas):
        raise Repetido("La ruta cambió. Recargá la página y volvé a ordenar.")
    for i, id_parada in enumerate(orden):
        paradas[id_parada].orden = i
    _evento(session, alcance.actor, "habilitaciones.ruta_reordenada", "ruta", str(id_ruta), {})
    await session.commit()
    return await ver(session, id_ruta)


async def asignar(
    session: AsyncSession, alcance: Alcance, id_ruta: uuid.UUID, inspector_id: uuid.UUID
) -> Ruta:
    await exigir_opera(session, alcance)
    ruta = await _abierta(session, id_ruta)
    await _inspector_asignable(session, inspector_id)
    anterior = ruta.inspector_id
    ruta.inspector_id = inspector_id
    await _flush(session)
    _evento(
        session,
        alcance.actor,
        "habilitaciones.ruta_asignada",
        "ruta",
        str(id_ruta),
        {"anterior": str(anterior or ""), "inspector": str(inspector_id)},
    )
    await session.commit()
    return await ver(session, id_ruta)


async def cerrar(session: AsyncSession, alcance: Alcance, id_ruta: uuid.UUID) -> Ruta:
    """Cierra con un resumen. Lo que quedó sin inspeccionar se puede sumar a otra ruta."""
    await exigir_opera(session, alcance)
    ruta = await _abierta(session, id_ruta)
    paradas = list(await session.scalars(select(ParadaModel).where(ParadaModel.ruta_id == id_ruta)))
    hechas = Counter(p.resultado for p in paradas if p.resultado)
    en_ruta = {p.relevamiento_id for p in paradas if p.relevamiento_id}
    fuera = 0
    if ruta.inspector_id is not None:
        zona = get_settings().municipio_timezone
        cerca = await session.execute(
            select(RelevamientoModel.id, RelevamientoModel.fecha_visita).where(
                RelevamientoModel.inspector_id == ruta.inspector_id,
                RelevamientoModel.fecha_visita
                >= datetime(ruta.fecha.year, ruta.fecha.month, ruta.fecha.day, tzinfo=UTC)
                - timedelta(days=1),
            )
        )
        fuera = sum(1 for i, f in cerca if i not in en_ruta and fecha_local(f, zona) == ruta.fecha)
    ruta.estado = EstadoRuta.CERRADA.value
    ruta.cerrada_en = ahora_utc()
    ruta.resumen = {
        "paradas": len(paradas),
        "hechas": sum(hechas.values()),
        "por_resultado": dict(hechas),
        "visitas_en_ruta": len(en_ruta),
        "visitas_fuera_de_ruta": fuera,
    }
    for p in paradas:
        if p.derivacion_id:
            d = await session.get(DerivacionModel, p.derivacion_id)
            if d is not None and d.estado == "EN_RUTA":
                d.estado = "PENDIENTE"
    _evento(
        session,
        alcance.actor,
        "habilitaciones.ruta_cerrada",
        "ruta",
        str(id_ruta),
        {k: v for k, v in ruta.resumen.items() if k != "por_resultado"},
    )
    await session.commit()
    return await ver(session, id_ruta)


async def reabrir(session: AsyncSession, alcance: Alcance, id_ruta: uuid.UUID) -> Ruta:
    """Para que entre lo que un inspector cargó sin señal y llegó después del cierre."""
    await exigir_opera(session, alcance)
    ruta = await session.get(RutaModel, id_ruta, with_for_update=True)
    if ruta is None:
        raise NoExiste("La ruta no existe.")
    if ruta.estado != EstadoRuta.CERRADA.value:
        return await ver(session, id_ruta)
    ruta.estado = EstadoRuta.EN_CURSO.value
    ruta.cerrada_en = ruta.resumen = None
    await _flush(session)
    _evento(session, alcance.actor, "habilitaciones.ruta_reabierta", "ruta", str(id_ruta), {})
    await session.commit()
    return await ver(session, id_ruta)


# --- Listado y resultados ------------------------------------------------------------------------


async def listar(
    session: AsyncSession,
    alcance: Alcance,
    desde: date,
    hasta: date,
    inspector_id: uuid.UUID | None = None,
) -> list[Ruta]:
    await exigir_ve(session, alcance)
    if hasta < desde:
        raise HabilitacionInvalida("La fecha «hasta» tiene que ser igual o posterior a «desde».")
    if (hasta - desde).days > MAX_DIAS:
        raise HabilitacionInvalida(f"Elegí hasta {MAX_DIAS} días.")
    consulta = (
        select(RutaModel, InspectorModel.nombre)
        .outerjoin(InspectorModel, InspectorModel.id == RutaModel.inspector_id)
        .where(RutaModel.fecha.between(desde, hasta))
        .order_by(RutaModel.fecha.desc(), RutaModel.creada_en.desc())
    )
    if inspector_id is not None:
        consulta = consulta.where(RutaModel.inspector_id == inspector_id)
    filas = [(r, n or "") for r, n in await session.execute(consulta)]
    por_ruta: dict[uuid.UUID, list[ParadaModel]] = {r.id: [] for r, _ in filas}
    if por_ruta:
        for p in await session.scalars(
            select(ParadaModel).where(ParadaModel.ruta_id.in_(por_ruta)).order_by(ParadaModel.orden)
        ):
            por_ruta[p.ruta_id].append(p)
    return [Ruta(r, n, por_ruta[r.id]) for r, n in filas]


@dataclass(slots=True)
class PorInspector:
    nombre: str
    rutas: int = 0
    cerradas: int = 0
    paradas: int = 0
    marcadas: int = 0
    visitadas: int = 0


@dataclass(frozen=True, slots=True)
class Resultados:
    rutas: list[Ruta]
    paradas: int
    marcadas: int
    por_resultado: dict[str, int]
    inspectores: list[PorInspector]
    repetidas: list[tuple[str, date, int]]  # mismo comercio y día, distintos inspectores


async def resultados(
    session: AsyncSession, alcance: Alcance, desde: date, hasta: date
) -> Resultados:
    rutas = await listar(session, alcance, desde, hasta)
    por_resultado: Counter[str] = Counter()
    inspectores: dict[uuid.UUID, PorInspector] = {}
    for r in rutas:
        marcadas = [p.resultado for p in r.paradas if p.resultado]
        por_resultado.update(marcadas)
        if r.ruta.inspector_id is None:
            continue
        i = inspectores.setdefault(r.ruta.inspector_id, PorInspector(r.inspector))
        i.rutas += 1
        i.cerradas += r.ruta.estado == EstadoRuta.CERRADA.value
        i.paradas += len(r.paradas)
        i.marcadas += len(marcadas)
        i.visitadas += marcadas.count(ResultadoParada.VISITADA.value)
    return Resultados(
        rutas,
        sum(len(r.paradas) for r in rutas),
        sum(por_resultado.values()),
        dict(por_resultado),
        sorted(inspectores.values(), key=lambda i: i.nombre.lower()),
        await _visitas_repetidas(session, desde, hasta),
    )


async def _visitas_repetidas(
    session: AsyncSession, desde: date, hasta: date
) -> list[tuple[str, date, int]]:
    """Dos inspectores en el mismo comercio el mismo día: se avisa, no se elige por ellos."""
    dia = func.date(
        func.timezone(get_settings().municipio_timezone, RelevamientoModel.fecha_visita)
    )
    cuantos = func.count(func.distinct(RelevamientoModel.inspector_id))
    filas = await session.execute(
        select(PadronModel, dia, cuantos)
        .join(PadronModel, PadronModel.id == RelevamientoModel.padron_id)
        .where(dia.between(desde, hasta))
        .group_by(PadronModel.id, dia)
        .having(cuantos > 1)
        .order_by(dia.desc())
    )
    return [(nombre_de(c), d, n) for c, d, n in filas]


# --- Resumen de la oficina -----------------------------------------------------------------------


async def inspecciones_del_mes(session: AsyncSession) -> int:
    from municipal.modules.habilitaciones.infrastructure.models import InspeccionModel

    primero = _hoy().replace(day=1)
    return (
        await session.scalar(
            select(func.count())
            .select_from(InspeccionModel)
            .where(InspeccionModel.fecha >= primero)
        )
        or 0
    )
