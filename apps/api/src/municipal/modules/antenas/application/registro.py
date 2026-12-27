"""El registro: contribuyentes, antenas, papeles, inspecciones y habilitación."""

from __future__ import annotations

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.antenas.application import cuenta
from municipal.modules.antenas.application.comun import (
    Acceso,
    NoExiste,
    controles,
    documentos,
    evento,
    exigir,
    exigir_ver,
    siguiente,
    texto,
)
from municipal.modules.antenas.application.cuenta import Cuenta, leer_cuenta
from municipal.modules.antenas.domain import reglas
from municipal.modules.antenas.domain.planilla import Fila, leer_torres
from municipal.modules.antenas.domain.reglas import (
    AntenaInvalida,
    Estado,
    EstadoCargo,
    Lugar,
    Tipo,
    TipoCargo,
)
from municipal.modules.antenas.infrastructure.models import (
    AntenaModel,
    ArchivoModel,
    DocumentoModel,
    InspeccionModel,
    TitularModel,
)
from municipal.modules.bancos.domain.planilla import leer_planilla
from municipal.modules.bancos.domain.reglas import BancoInvalido
from municipal.modules.gasto.application.servicio import _firma
from municipal.modules.gasto.application.servicio import _hoy as _hoy_real
from municipal.modules.habilitaciones.domain.reglas import nombre_archivo, tipo_por_contenido
from municipal.modules.identidad.domain.actor import Actor
from municipal.modules.rentas.application.servicio import hoy as _hoy
from municipal.modules.rentas.application.servicio import tarifa_vigente
from municipal.modules.rentas.domain.liquidacion import Estado as EstadoBoleta
from municipal.shared.domain.dinero import importe
from municipal.shared.domain.tiempo import ahora_utc

POR_PAGINA = 7
MAX_ARCHIVOS = 10


# --- Contribuyentes ----------------------------------------------------------------------------


async def _titular(session: AsyncSession, id_: uuid.UUID) -> TitularModel:
    t = await session.get(TitularModel, id_)
    if t is None:
        raise NoExiste("Ese contribuyente no existe.")
    return t


def _datos_titular(d: dict[str, str]) -> dict[str, str]:
    correo = d["correo"].strip().lower()
    if correo and ("@" not in correo or " " in correo or len(correo) > 255):
        raise AntenaInvalida("Ese correo no es válido.")
    return {
        "cuit": reglas.validar_cuit(d["cuit"]),
        "nombre": texto(d["nombre"], "el nombre o la razón social", 200, minimo=3),
        "domicilio": texto(d["domicilio"], "el domicilio", 300),
        "correo": correo,
        "telefono": texto(d["telefono"], "el teléfono", 40),
        "contacto": texto(d["contacto"], "el contacto", 200),
    }


async def guardar_titular(
    session: AsyncSession, actor: Actor, id_: uuid.UUID | None, datos: dict[str, str]
) -> uuid.UUID:
    a = await exigir_ver(session, actor)
    exigir(a.carga, "cargar contribuyentes")
    d = _datos_titular(datos)
    ahora = ahora_utc()
    if id_ is None:
        t = TitularModel(
            id=uuid.uuid4(),
            **d,
            creado_en=ahora,
            actualizado_en=ahora,
            actualizado_por=_firma(actor),
        )
        session.add(t)
        cambios = sorted(d)
    else:
        t = await _titular(session, id_)
        cambios = sorted(k for k, v in d.items() if getattr(t, k) != v)
        for k, v in d.items():
            setattr(t, k, v)
        t.actualizado_en, t.actualizado_por = ahora, _firma(actor)
    # Los nombres de los campos y no su contenido: son datos personales.
    evento(session, actor, "titular_guardado", "titular", t.id, {"campos": cambios})
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise AntenaInvalida("Ya hay un contribuyente con ese CUIT.") from exc
    return t.id


@dataclass(slots=True)
class FilaTitular:
    titular: TitularModel
    antenas: int
    vencida: Decimal


async def titulares(session: AsyncSession, actor: Actor, q: str = "") -> list[FilaTitular]:
    await exigir_ver(session, actor)
    filas = list(await session.scalars(select(TitularModel).order_by(TitularModel.nombre)))
    buscado = " ".join(q.split()).casefold()
    if buscado:
        digitos = "".join(c for c in buscado if c.isdigit())
        filas = [
            t
            for t in filas
            if buscado in t.nombre.casefold() or (len(digitos) >= 3 and digitos in t.cuit)
        ]
    cuentas = _por_titular(await leer_cuenta(session, None))
    cantidades = Counter(
        await session.scalars(
            select(AntenaModel.titular_id).where(AntenaModel.estado != Estado.BAJA.value)
        )
    )
    return [
        FilaTitular(t, cantidades[t.id], cuentas[t.id].vencida if t.id in cuentas else reglas.CERO)
        for t in filas
    ]


def _por_titular(c: Cuenta) -> dict[uuid.UUID, Cuenta]:
    r: dict[uuid.UUID, Cuenta] = {}
    for x in c.cargos:
        r.setdefault(x.cargo.titular_id, Cuenta([], [], [])).cargos.append(x)
    for p in c.planes:
        r.setdefault(p.plan.titular_id, Cuenta([], [], [])).planes.append(p)
    return r


@dataclass(slots=True)
class FichaTitular:
    titular: TitularModel
    antenas: list[AntenaModel]
    cuenta: Cuenta
    acceso: Acceso


async def ver_titular(session: AsyncSession, actor: Actor, id_: uuid.UUID) -> FichaTitular:
    a = await exigir_ver(session, actor)
    t = await _titular(session, id_)
    q = select(AntenaModel).where(AntenaModel.titular_id == id_).order_by(AntenaModel.numero)
    return FichaTitular(t, list(await session.scalars(q)), await leer_cuenta(session, [id_]), a)


# --- Antenas -----------------------------------------------------------------------------------


@dataclass(slots=True)
class FilaAntena:
    antena: AntenaModel
    titular: TitularModel
    falta: list[str]  # datos por completar
    vencida: Decimal
    ultima: InspeccionModel | None
    inspeccionada: bool  # tiene una inspección de este año


def datos_que_faltan(x: AntenaModel) -> list[str]:
    if x.estado == Estado.BAJA:
        return []
    faltan = []
    tipo = cuenta.tipo_de(x)
    if tipo is None:
        faltan.append("Tipo")
    if tipo not in (Tipo.MICRO, Tipo.VINCULO):
        if not x.lugar:
            faltan.append("Terreno o azotea")
        if x.altura is None:
            faltan.append("Altura")
    if x.latitud is None:
        faltan.append("Ubicación en el mapa")
    return faltan


async def _ultimas(session: AsyncSession) -> dict[uuid.UUID, InspeccionModel]:
    q = (
        select(InspeccionModel)
        .distinct(InspeccionModel.antena_id)
        .order_by(
            InspeccionModel.antena_id,
            InspeccionModel.fecha.desc(),
            InspeccionModel.registrada_en.desc(),
        )
    )
    return {i.antena_id: i for i in await session.scalars(q)}


async def _filas(session: AsyncSession) -> list[FilaAntena]:
    """Todas. Un departamento tiene decenas de antenas: se leen de una vez y se filtran acá."""
    vencida: Counter[uuid.UUID] = Counter()
    leida = await leer_cuenta(session, None)
    for c in leida.cargos:
        if c.estado is EstadoCargo.VENCIDO:
            vencida[c.cargo.antena_id] += c.total  # type: ignore[assignment]
    ultimas = await _ultimas(session)
    q = (
        select(AntenaModel, TitularModel)
        .join(TitularModel, TitularModel.id == AntenaModel.titular_id)
        .order_by(AntenaModel.numero)
    )
    anio = _hoy_real().year  # las inspecciones llevan la fecha real
    r = []
    for x, t in (await session.execute(q)).tuples():
        u = ultimas.get(x.id)
        r.append(
            FilaAntena(
                x,
                t,
                datos_que_faltan(x),
                Decimal(vencida.get(x.id, 0)),
                u,
                u is not None and u.fecha.year == anio,
            )
        )
    return r


@dataclass(slots=True)
class Lista:
    filas: list[FilaAntena]
    total: int
    todas: list[FilaAntena]  # las que cumplen el filtro, para el mapa


VER = ("activas", "faltan", "sin_inspeccion", "observadas", "con_deuda", "en_tramite", "baja")


def _cumple(f: FilaAntena, ver: str) -> bool:
    e = f.antena.estado
    if ver == "baja":
        return e == Estado.BAJA
    if e == Estado.BAJA:
        return False
    return {
        "activas": True,
        "faltan": bool(f.falta),
        "sin_inspeccion": not f.inspeccionada and e == Estado.HABILITADA,
        "observadas": f.ultima is not None and not f.ultima.conforme,
        "con_deuda": f.vencida > 0,
        "en_tramite": e == Estado.EN_TRAMITE,
    }[ver]


async def buscar_antenas(
    session: AsyncSession,
    actor: Actor,
    *,
    q: str,
    ver: str,
    titular_id: uuid.UUID | None,
    pagina: int,
) -> Lista:
    await exigir_ver(session, actor)
    if ver not in VER:
        raise AntenaInvalida("Ese filtro no existe.")
    buscado = " ".join(q.split()).casefold()
    filas = [
        f
        for f in await _filas(session)
        if _cumple(f, ver)
        and (titular_id is None or f.titular.id == titular_id)
        and (
            not buscado
            or buscado in f.titular.nombre.casefold()
            or buscado in f.antena.domicilio.casefold()
            or buscado in f.antena.codigo_empresa.casefold()
            or buscado == str(f.antena.numero)
            or (len(buscado) >= 6 and buscado in f.antena.nomenclatura)
        )
    ]
    desde = (pagina - 1) * POR_PAGINA
    return Lista(filas[desde : desde + POR_PAGINA], len(filas), filas)


@dataclass(slots=True)
class Panel:
    acceso: Acceso
    cantidades: dict[str, int]
    deuda_vencida: Decimal
    cobrado: Decimal  # en el año
    planes_atrasados: int


async def panel(session: AsyncSession, actor: Actor) -> Panel:
    a = await exigir_ver(session, actor)
    filas = await _filas(session)
    leida = await leer_cuenta(session, None)
    anio = _hoy_real().year  # los recibos llevan la fecha real
    cobrado = sum(
        (
            b.liquidacion.importe
            for b in leida.boletas
            if b.estado is EstadoBoleta.COBRADA and b.cobrada_el and b.cobrada_el.year == anio
        ),
        reglas.CERO,
    )
    return Panel(
        a,
        {v: sum(_cumple(f, v) for f in filas) for v in VER},
        leida.vencida,
        cobrado,
        sum(p.situacion == "atrasado" for p in leida.planes),
    )


def _datos_antena(d: dict[str, Any]) -> dict[str, Any]:
    tipo = Tipo(d["tipo"]) if d["tipo"] else None
    lugar = Lugar(d["lugar"]) if d["lugar"] else None
    reglas.validar_estructura(tipo, lugar, d["altura"], d["equipos"])
    if (d["latitud"] is None) != (d["longitud"] is None):
        raise AntenaInvalida("La ubicación lleva latitud y longitud.")
    if d["latitud"] is not None and not (abs(d["latitud"]) <= 90 and abs(d["longitud"]) <= 180):
        raise AntenaInvalida("Esa ubicación no existe.")
    presupuesto = None if d["presupuesto"] is None else importe(d["presupuesto"])
    if presupuesto is not None and presupuesto <= 0:
        raise AntenaInvalida("El presupuesto tiene que ser mayor que cero.")
    return {
        "tipo": tipo.value if tipo else "",
        "lugar": lugar.value if lugar else "",
        "altura": d["altura"],
        "equipos": d["equipos"],
        "domicilio": texto(d["domicilio"], "dónde está la antena", 300, minimo=3),
        "nomenclatura": reglas.validar_nomenclatura(d["nomenclatura"]),
        "latitud": None if d["latitud"] is None else round(d["latitud"], 6),
        "longitud": None if d["longitud"] is None else round(d["longitud"], 6),
        "codigo_empresa": texto(d["codigo_empresa"], "el código", 60),
        "presupuesto": presupuesto,
        "observaciones": texto(d["observaciones"], "las observaciones", 1000),
    }


async def _nueva(
    session: AsyncSession,
    actor: Actor,
    titular_id: uuid.UUID,
    d: dict[str, Any],
    *,
    existente: bool,
    desde: date | None,
) -> AntenaModel:
    ahora = ahora_utc()
    x = AntenaModel(
        id=uuid.uuid4(),
        numero=await siguiente(session, "antena"),
        titular_id=titular_id,
        estado=(Estado.HABILITADA if existente else Estado.EN_TRAMITE).value,
        **d,
        existente=existente,
        habilitada_el=desde,
        baja_el=None,
        motivo_baja="",
        creada_en=ahora,
        actualizado_en=ahora,
        actualizado_por=_firma(actor),
    )
    session.add(x)
    await session.flush()
    evento(
        session,
        actor,
        "antena_creada",
        "antena",
        x.id,
        {"numero": x.numero, "existente": existente},
    )
    return x


async def crear_antena(
    session: AsyncSession,
    actor: Actor,
    titular_id: uuid.UUID,
    datos: dict[str, Any],
    *,
    existente: bool,
    desde: date | None,
) -> uuid.UUID:
    a = await exigir_ver(session, actor)
    exigir(a.carga_existentes if existente else a.carga, "cargar antenas")
    await _titular(session, titular_id)
    d = _datos_antena(datos)
    if existente and (desde is None or desde > _hoy()):
        raise AntenaInvalida("Escribí desde cuándo está instalada.")
    x = await _nueva(
        session, actor, titular_id, d, existente=existente, desde=desde if existente else None
    )
    await session.commit()
    return x.id


async def _bloquear(session: AsyncSession, id_: uuid.UUID) -> AntenaModel:
    x = await session.scalar(select(AntenaModel).where(AntenaModel.id == id_).with_for_update())
    if x is None:
        raise NoExiste("Esa antena no existe.")
    return x


async def editar_antena(
    session: AsyncSession,
    actor: Actor,
    id_: uuid.UUID,
    titular_id: uuid.UUID,
    datos: dict[str, Any],
) -> None:
    """Lo ya cargado para cobrar no cambia, ni de importe ni de contribuyente."""
    a = await exigir_ver(session, actor)
    exigir(a.carga, "cambiar los datos de una antena")
    x = await _bloquear(session, id_)
    if x.estado == Estado.BAJA:
        raise AntenaInvalida("Esa antena está dada de baja.")
    await _titular(session, titular_id)
    d = {**_datos_antena(datos), "titular_id": titular_id}
    cambios = {k: [str(getattr(x, k)), str(v)] for k, v in d.items() if getattr(x, k) != v}
    for k, v in d.items():
        setattr(x, k, v)
    x.actualizado_en, x.actualizado_por = ahora_utc(), _firma(actor)
    evento(
        session, actor, "antena_editada", "antena", x.id, {"numero": x.numero, "cambios": cambios}
    )
    await session.commit()


async def baja_antena(session: AsyncSession, actor: Actor, id_: uuid.UUID, motivo: str) -> None:
    a = await exigir_ver(session, actor)
    exigir(a.carga, "dar de baja una antena")
    x = await _bloquear(session, id_)
    if x.estado == Estado.BAJA:
        raise AntenaInvalida("Esa antena ya está dada de baja.")
    x.estado = Estado.BAJA.value
    x.baja_el = _hoy()
    x.motivo_baja = texto(motivo, "el motivo", 300, minimo=3)
    x.actualizado_en, x.actualizado_por = ahora_utc(), _firma(actor)
    evento(
        session, actor, "antena_baja", "antena", x.id, {"numero": x.numero, "motivo": x.motivo_baja}
    )
    await session.commit()


async def reactivar_antena(session: AsyncSession, actor: Actor, id_: uuid.UUID) -> None:
    a = await exigir_ver(session, actor)
    exigir(a.carga, "reactivar una antena")
    x = await _bloquear(session, id_)
    if x.estado != Estado.BAJA:
        raise AntenaInvalida("Esa antena no está dada de baja.")
    x.estado = (Estado.HABILITADA if x.habilitada_el else Estado.EN_TRAMITE).value
    x.baja_el, x.motivo_baja = None, ""
    x.actualizado_en, x.actualizado_por = ahora_utc(), _firma(actor)
    evento(session, actor, "antena_reactivada", "antena", x.id, {"numero": x.numero})
    await session.commit()


@dataclass(slots=True)
class FichaAntena:
    antena: AntenaModel
    titular: TitularModel
    acceso: Acceso
    falta: list[str]
    papeles: list[DocumentoModel]
    archivos: list[ArchivoModel]
    inspecciones: list[InspeccionModel]
    cargos: list[cuenta.CargoLeido]
    faltan_para_habilitar: list[str]
    concepto_anual: str  # vacío: no se puede saber todavía
    aviso_anual: str
    anual_cargada: bool
    habilitacion_liquidada: bool


async def _faltan(
    session: AsyncSession, a: Acceso, x: AntenaModel
) -> tuple[list[str], list[DocumentoModel], list[ArchivoModel], list[InspeccionModel], Cuenta]:
    papeles = await documentos(session)
    archivos = list(
        await session.scalars(
            select(ArchivoModel)
            .where(ArchivoModel.antena_id == x.id, ArchivoModel.vigente)
            .order_by(ArchivoModel.subido_en)
        )
    )
    inspecciones = list(
        await session.scalars(
            select(InspeccionModel)
            .where(InspeccionModel.antena_id == x.id)
            .order_by(InspeccionModel.fecha.desc(), InspeccionModel.registrada_en.desc())
        )
    )
    suyos = {c.titular_id for c in await cuenta.cargos_activos(session, x.id)} | {x.titular_id}
    leida = await leer_cuenta(session, suyos)
    leida.cargos = [c for c in leida.cargos if c.cargo.antena_id == x.id]
    previos = [
        c
        for c in leida.cargos
        if c.cargo.tipo in reglas.CARGOS_PREVIOS and c.estado is not EstadoCargo.ANULADO
    ]
    tipos = {c.cargo.tipo for c in previos}
    lleva_obra = x.tipo != Tipo.MICRO or x.presupuesto is not None
    con_papel = {f.documento_id for f in archivos}
    faltan = reglas.faltan_para_habilitar(
        papeles=[p.nombre for p in papeles if p.obligatorio and p.id not in con_papel],
        impagos=[c.cargo.detalle for c in previos if c.estado is not EstadoCargo.PAGADO],
        sin_liquidar=TipoCargo.HABILITACION not in tipos
        or (lleva_obra and TipoCargo.OBRA not in tipos),
        falta_inspeccion=a.config.exige_inspeccion
        and not (inspecciones and inspecciones[0].conforme),
    )
    return faltan, papeles, archivos, inspecciones, leida


async def ver_antena(session: AsyncSession, actor: Actor, id_: uuid.UUID) -> FichaAntena:
    a = await exigir_ver(session, actor)
    x = await session.get(AntenaModel, id_)
    if x is None:
        raise NoExiste("Esa antena no existe.")
    faltan, papeles, archivos, inspecciones, leida = await _faltan(session, a, x)
    concepto, aviso = "", ""
    try:
        concepto = cuenta.concepto_de(x, a.config)
    except AntenaInvalida as exc:
        aviso = str(exc)
    vivos = [c.cargo for c in leida.cargos if c.estado is not EstadoCargo.ANULADO]
    anio = _hoy().year
    return FichaAntena(
        x,
        await _titular(session, x.titular_id),
        a,
        datos_que_faltan(x),
        papeles,
        archivos,
        inspecciones,
        leida.cargos,
        faltan if x.estado == Estado.EN_TRAMITE else [],
        concepto,
        aviso,
        any(c.tipo == TipoCargo.ANUAL and c.anio == anio for c in vivos),
        any(c.tipo == TipoCargo.HABILITACION for c in vivos),
    )


async def habilitar(session: AsyncSession, actor: Actor, id_: uuid.UUID, fecha: date) -> None:
    a = await exigir_ver(session, actor)
    exigir(a.habilita, "habilitar una antena")
    x = await _bloquear(session, id_)
    if x.estado != Estado.EN_TRAMITE:
        raise AntenaInvalida("Esa antena no está en trámite.")
    hoy = _hoy()
    if not min(_hoy_real(), date(hoy.year, 1, 1)) <= fecha <= hoy:
        raise AntenaInvalida("La fecha de habilitación va desde el 1 de enero hasta hoy.")
    faltan, *_ = await _faltan(session, a, x)
    if faltan:
        raise AntenaInvalida("Todavía falta: " + " ".join(faltan))
    x.estado, x.habilitada_el = Estado.HABILITADA.value, fecha
    x.actualizado_en, x.actualizado_por = ahora_utc(), _firma(actor)
    if a.config.alta_paga_anual:
        tarifa, normas = await tarifa_vigente(session, hoy)
        vence = max(
            cuenta.vencimiento_anual(a.config, hoy.year),
            hoy + timedelta(days=a.config.dias_boleta),
        )
        await cuenta.cargo_anual(session, actor, a.config, x, tarifa, normas, vence)
    evento(session, actor, "antena_habilitada", "antena", x.id, {"numero": x.numero})
    await session.commit()


# --- Archivos e inspecciones -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Recibido:
    nombre: str
    contenido: bytes


def _archivo(
    actor: Actor,
    antena_id: uuid.UUID,
    r: Recibido,
    maximo_mb: int,
    *,
    documento_id: uuid.UUID | None = None,
    inspeccion_id: uuid.UUID | None = None,
) -> ArchivoModel:
    if len(r.contenido) > maximo_mb * 1024 * 1024:
        raise AntenaInvalida(f"«{r.nombre[:80]}» pesa más de {maximo_mb} MB.")
    tipo = tipo_por_contenido(r.contenido)
    if tipo is None:
        raise AntenaInvalida("Los archivos tienen que ser PDF o foto (JPG, PNG o WEBP).")
    return ArchivoModel(
        id=uuid.uuid4(),
        antena_id=antena_id,
        documento_id=documento_id,
        inspeccion_id=inspeccion_id,
        nombre=nombre_archivo(r.nombre),
        tipo=tipo,
        contenido=r.contenido,
        vigente=True,
        subido_en=ahora_utc(),
        subido_por=_firma(actor),
    )


async def subir_papel(
    session: AsyncSession,
    actor: Actor,
    id_: uuid.UUID,
    documento_id: uuid.UUID,
    r: Recibido,
    maximo_mb: int,
) -> None:
    """El nuevo reemplaza al anterior, que queda guardado."""
    a = await exigir_ver(session, actor)
    exigir(a.carga, "adjuntar papeles")
    x = await _bloquear(session, id_)
    if x.estado == Estado.BAJA:
        raise AntenaInvalida("Esa antena está dada de baja.")
    if await session.get(DocumentoModel, documento_id) is None:
        raise NoExiste("Ese papel ya no se pide.")
    nuevo = _archivo(actor, id_, r, maximo_mb, documento_id=documento_id)
    for viejo in await session.scalars(
        select(ArchivoModel).where(
            ArchivoModel.antena_id == id_,
            ArchivoModel.documento_id == documento_id,
            ArchivoModel.vigente,
        )
    ):
        viejo.vigente = False
    session.add(nuevo)
    evento(session, actor, "papel_subido", "antena", id_, {"archivo": str(nuevo.id)})
    await session.commit()


async def archivo(session: AsyncSession, actor: Actor, id_: uuid.UUID) -> ArchivoModel:
    await exigir_ver(session, actor)
    f = await session.get(ArchivoModel, id_)
    if f is None:
        raise NoExiste("Ese archivo no existe.")
    await session.refresh(f, ["contenido"])
    return f


async def registrar_inspeccion(
    session: AsyncSession,
    actor: Actor,
    id_: uuid.UUID,
    *,
    fecha: date,
    inspector: str,
    cumple: dict[uuid.UUID, bool],
    observaciones: str,
    subsanar_hasta: date | None,
    archivos: Sequence[Recibido],
    maximo_mb: int,
) -> None:
    a = await exigir_ver(session, actor)
    exigir(a.inspecciona, "registrar inspecciones")
    x = await _bloquear(session, id_)
    if x.estado == Estado.BAJA:
        raise AntenaInvalida("Esa antena está dada de baja.")
    hoy = _hoy()
    if fecha > hoy or fecha.year < 2000:
        raise AntenaInvalida("La fecha de la inspección no puede ser posterior a hoy.")
    puntos = await controles(session)
    if any(p.id not in cumple for p in puntos):
        raise AntenaInvalida("Marcá si cumple o no cada punto de control.")
    conforme = all(cumple[p.id] for p in puntos)
    nota = observaciones.strip()
    if len(nota) > 2000:
        raise AntenaInvalida("Las observaciones van hasta 2.000 letras.")
    if not conforme and len(nota) < 3:
        raise AntenaInvalida("Escribí qué hay que corregir.")
    if len(archivos) > MAX_ARCHIVOS:
        raise AntenaInvalida(f"Se adjuntan hasta {MAX_ARCHIVOS} archivos por inspección.")
    plazo = None
    if not conforme:
        plazo = subsanar_hasta or fecha + timedelta(days=a.config.dias_subsanar)
        if plazo <= fecha:
            raise AntenaInvalida("El plazo para corregir va después de la inspección.")
    i = InspeccionModel(
        id=uuid.uuid4(),
        antena_id=id_,
        fecha=fecha,
        inspector=texto(inspector, "quién inspeccionó", 120, minimo=3),
        conforme=conforme,
        subsanar_hasta=plazo,
        controles=[{"texto": p.texto, "cumple": cumple[p.id]} for p in puntos],
        observaciones=nota,
        registrada_en=ahora_utc(),
        registrada_por=_firma(actor),
    )
    session.add(i)
    await session.flush()
    for r in archivos:
        session.add(_archivo(actor, id_, r, maximo_mb, inspeccion_id=i.id))
    evento(
        session,
        actor,
        "inspeccion_registrada",
        "antena",
        id_,
        {"numero": x.numero, "conforme": conforme},
    )
    await session.commit()


# --- Planilla de la empresa --------------------------------------------------------------------


@dataclass(slots=True)
class Importacion:
    nuevas: list[Fila] = field(default_factory=list)
    repetidas: list[Fila] = field(default_factory=list)  # ya están: no se tocan
    con_problemas: list[Fila] = field(default_factory=list)
    contribuyentes_nuevos: int = 0


async def importar(
    session: AsyncSession, actor: Actor, contenido: bytes, *, guardar: bool
) -> Importacion:
    """Carga las torres que faltan, con lo que trae la planilla. Las que ya están (por su código) no
    cambian: pueden tener datos corregidos en 1908."""
    a = await exigir_ver(session, actor)
    exigir(a.carga_existentes, "cargar la planilla")
    try:
        filas = leer_torres(leer_planilla(contenido))
    except BancoInvalido as exc:
        raise AntenaInvalida(str(exc)) from exc
    await session.execute(select(AntenaModel.id).with_for_update())
    codigos = set(await session.scalars(select(AntenaModel.codigo_empresa)))
    por_cuit = {t.cuit: t.id for t in await session.scalars(select(TitularModel))}
    r = Importacion()
    for f in filas:
        if f.problemas:
            r.con_problemas.append(f)
        elif f.codigo in codigos:
            r.repetidas.append(f)
        else:
            codigos.add(f.codigo)
            r.nuevas.append(f)
    r.contribuyentes_nuevos = len({f.cuit for f in r.nuevas} - por_cuit.keys())
    if not guardar:
        return r
    if not r.nuevas:
        raise AntenaInvalida("Todas las torres de la planilla ya están cargadas.")
    ahora = ahora_utc()
    for f in r.nuevas:
        if f.cuit not in por_cuit:
            t = TitularModel(
                id=uuid.uuid4(),
                cuit=f.cuit,
                nombre=f.titular,
                domicilio="",
                correo="",
                telefono="",
                contacto="",
                creado_en=ahora,
                actualizado_en=ahora,
                actualizado_por=_firma(actor),
            )
            session.add(t)
            await session.flush()
            por_cuit[f.cuit] = t.id
        await _nueva(
            session,
            actor,
            por_cuit[f.cuit],
            {
                "tipo": f.tipo.value if f.tipo else "",
                "lugar": "",
                "altura": f.altura,
                "equipos": None,
                "domicilio": f.domicilio,
                "nomenclatura": "",
                "latitud": f.latitud,
                "longitud": f.longitud,
                "codigo_empresa": f.codigo,
                "presupuesto": None,
                "observaciones": "",
            },
            existente=True,
            desde=f.alta or _hoy(),
        )
    evento(session, actor, "planilla_importada", "antena", "planilla", {"nuevas": len(r.nuevas)})
    await session.commit()
    return r
