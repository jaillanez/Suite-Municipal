"""Casos de uso de expedientes.

Quién puede qué (se controla acá; la interfaz solo lo refleja):
- Mesa de Entradas (rol ``expedientes``): registra carátulas, administra oficinas e integrantes,
  desarchiva y puede anular un pase pendiente.
- Integrante de una oficina (cargado en la aplicación por su correo verificado): agrega
  actuaciones, da pase y archiva los expedientes que están en su oficina, y recibe los que le
  pasan. Puede anular un pase que su oficina dio y nadie recibió todavía.
- Consultar y buscar expedientes: cualquiera de los anteriores.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.expedientes.domain.reglas import (
    LARGO_MOTIVO,
    LARGO_TEXTO,
    MAX_ADJUNTOS,
    MAX_TOTAL_ADJUNTOS,
    EstadoExpediente,
    ExpedienteInvalido,
    SinPermisoExpediente,
    Situacion,
    TipoActuacion,
    exigir_destino,
    exigir_en_oficina,
    foliar,
    identificacion,
    interpretar_identificacion,
    siguiente_libre,
    texto,
    texto_largo,
    validar_adjunto,
    validar_caratula,
    validar_destino,
    validar_fojas,
    validar_integrante,
    validar_letra_oficina,
    validar_oficina,
    validar_proximo,
)
from municipal.modules.expedientes.infrastructure.models import (
    ActuacionModel,
    AdjuntoModel,
    ExpedienteModel,
    IntegranteModel,
    NumeradorModel,
    OficinaModel,
    PaseModel,
)
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.shared.domain.tiempo import ahora_utc


class NoExiste(LookupError):
    """El registro no existe o el usuario no lo puede ver. El mensaje es para el usuario."""


class Repetido(ExpedienteInvalido):
    """Ya existe un registro igual."""


SIN_ACCESO = (
    "No integrás ninguna oficina de expedientes. Pedile a Mesa de Entradas que te agregue a tu "
    "oficina."
)


@dataclass(frozen=True, slots=True)
class Alcance:
    actor: Actor
    gestiona: bool  # Mesa de Entradas
    oficinas: frozenset[str] = field(default_factory=frozenset)
    consulta_todo: bool = False  # Mesa de Entradas y administradores: ven todos (solo lectura)

    @property
    def participa(self) -> bool:
        return self.gestiona or self.consulta_todo or bool(self.oficinas)


async def alcance_de(session: AsyncSession, actor: Actor) -> Alcance:
    gestiona = actor.puede(Permiso.ADMINISTRAR_EXPEDIENTES)
    # Solo se reconoce a la persona por un correo que el proveedor de identidad verificó.
    email = actor.email.strip().lower() if actor.email_verificado else ""
    oficinas: frozenset[str] = frozenset()
    if email:
        consulta = (
            select(IntegranteModel.oficina_codigo)
            .join(OficinaModel, OficinaModel.codigo == IntegranteModel.oficina_codigo)
            .where(
                IntegranteModel.email == email,
                IntegranteModel.activo.is_(True),
                OficinaModel.activa.is_(True),
            )
        )
        oficinas = frozenset((await session.execute(consulta)).scalars().all())
    return Alcance(actor, gestiona, oficinas, actor.puede(Permiso.CONSULTAR_EXPEDIENTES))


def _visibles(alcance: Alcance) -> ColumnElement[bool] | None:
    """Expedientes que ve el usuario: todos (Mesa de Entradas, administradores) o los que pasaron
    por alguna de sus oficinas (iniciadora, actual, o un pase desde o hacia ella). None = todos."""
    if alcance.consulta_todo:
        return None
    oficinas = list(alcance.oficinas)
    por_pase = (
        select(PaseModel.id)
        .where(
            PaseModel.expediente_id == ExpedienteModel.id,
            or_(PaseModel.desde_oficina.in_(oficinas), PaseModel.hacia_oficina.in_(oficinas)),
        )
        .exists()
    )
    return or_(
        ExpedienteModel.oficina_iniciadora.in_(oficinas),
        ExpedienteModel.oficina_actual.in_(oficinas),
        por_pase,
    )


condicion_visibles = _visibles


async def _exigir_visible(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> None:
    condicion = _visibles(alcance)
    if condicion is None:
        return
    visible = await session.execute(
        select(ExpedienteModel.id).where(ExpedienteModel.id == id_expediente, condicion)
    )
    if visible.first() is None:
        # Mismo mensaje que si no existiera: no revela qué expedientes hay.
        raise NoExiste("El expediente no existe o no pasó por tu oficina.")


def _exigir_participa(alcance: Alcance) -> None:
    if not alcance.participa:
        raise SinPermisoExpediente(SIN_ACCESO)


def _exigir_gestiona(alcance: Alcance) -> None:
    if not alcance.gestiona:
        raise SinPermisoExpediente("Solo Mesa de Entradas puede hacer esta acción.")


def _firma(actor: Actor) -> str:
    return (actor.nombre or actor.id)[:120]


def _evento(
    session: AsyncSession,
    actor: Actor,
    accion: str,
    entidad: str,
    clave: str,
    datos: dict[str, Any],
) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=actor.id,
            accion=accion,
            entidad=entidad,
            entidad_id=clave[:80],
            datos={**datos, "actor_nombre": actor.nombre},
        ),
    )


# --- Oficinas ----------------------------------------------------------------------------------


async def listar_oficinas(session: AsyncSession, solo_activas: bool = False) -> list[OficinaModel]:
    consulta = select(OficinaModel).order_by(OficinaModel.activa.desc(), OficinaModel.nombre)
    if solo_activas:
        consulta = consulta.where(OficinaModel.activa.is_(True))
    return list((await session.execute(consulta)).scalars().all())


async def _oficina(
    session: AsyncSession, codigo: str, para_actualizar: bool = False
) -> OficinaModel:
    fila = await session.get(OficinaModel, codigo, with_for_update=para_actualizar)
    if fila is None:
        raise NoExiste("La oficina no existe.")
    return fila


async def _nombre_oficina_ocupado(session: AsyncSession, nombre: str, excepto: str | None) -> bool:
    consulta = select(OficinaModel.codigo).where(func.lower(OficinaModel.nombre) == nombre.lower())
    if excepto is not None:
        consulta = consulta.where(OficinaModel.codigo != excepto)
    return (await session.execute(consulta)).first() is not None


async def crear_oficina(
    session: AsyncSession, alcance: Alcance, codigo: str, nombre: str, letra: str | None = None
) -> OficinaModel:
    _exigir_gestiona(alcance)
    cod, nom = validar_oficina(codigo, nombre)
    let = validar_letra_oficina(letra, cod)
    if await session.get(OficinaModel, cod) is not None:
        raise Repetido(f"Ya existe una oficina con el código {cod}.")
    if await _nombre_oficina_ocupado(session, nom, None):
        raise Repetido("Ya existe una oficina con ese nombre.")
    fila = OficinaModel(
        codigo=cod,
        nombre=nom,
        letra=let,
        activa=True,
        actualizado_en=ahora_utc(),
        actualizado_por=_firma(alcance.actor),
    )
    session.add(fila)
    _evento(
        session,
        alcance.actor,
        "expedientes.oficina.crear",
        "oficina",
        cod,
        {"nombre": nom, "letra": let},
    )
    await session.commit()
    return fila


async def actualizar_oficina(
    session: AsyncSession,
    alcance: Alcance,
    codigo: str,
    nombre: str,
    activa: bool,
    letra: str | None = None,
) -> OficinaModel:
    """Cambiar la letra no toca los expedientes ya registrados: conservan la suya. Sin letra,
    vuelve a ser el código de la oficina."""
    _exigir_gestiona(alcance)
    fila = await _oficina(session, codigo, para_actualizar=True)
    _, nom = validar_oficina(fila.codigo, nombre)
    let = validar_letra_oficina(letra, fila.codigo)
    if await _nombre_oficina_ocupado(session, nom, fila.codigo):
        raise Repetido("Ya existe una oficina con ese nombre.")
    if not activa and fila.activa:
        tiene = await session.execute(
            select(ExpedienteModel.id).where(
                ExpedienteModel.oficina_actual == fila.codigo,
                ExpedienteModel.estado != EstadoExpediente.ARCHIVADO,
            )
        )
        pendientes = await session.execute(
            select(PaseModel.id).where(
                PaseModel.hacia_oficina == fila.codigo,
                PaseModel.recibido_en.is_(None),
                PaseModel.anulado_en.is_(None),
            )
        )
        if tiene.first() is not None or pendientes.first() is not None:
            raise ExpedienteInvalido(
                "La oficina tiene expedientes en trámite o pases sin recibir: no se puede "
                "desactivar."
            )
    anterior = {"nombre": fila.nombre, "letra": fila.letra, "activa": fila.activa}
    fila.nombre, fila.letra, fila.activa = nom, let, activa
    fila.actualizado_en, fila.actualizado_por = ahora_utc(), _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "expedientes.oficina.actualizar",
        "oficina",
        fila.codigo,
        {"antes": anterior, "despues": {"nombre": nom, "letra": let, "activa": activa}},
    )
    await session.commit()
    return fila


# --- Integrantes -------------------------------------------------------------------------------


async def listar_integrantes(session: AsyncSession, alcance: Alcance) -> list[IntegranteModel]:
    _exigir_gestiona(alcance)
    consulta = select(IntegranteModel).order_by(
        IntegranteModel.activo.desc(), IntegranteModel.oficina_codigo, IntegranteModel.nombre
    )
    return list((await session.execute(consulta)).scalars().all())


async def agregar_integrante(
    session: AsyncSession, alcance: Alcance, oficina: str, email: str, nombre: str
) -> IntegranteModel:
    _exigir_gestiona(alcance)
    correo, nom = validar_integrante(email, nombre)
    of = await _oficina(session, oficina)
    if not of.activa:
        raise ExpedienteInvalido("Elegí una oficina activa.")
    existente = (
        await session.execute(
            select(IntegranteModel)
            .where(IntegranteModel.oficina_codigo == of.codigo, IntegranteModel.email == correo)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if existente is not None and existente.activo:
        raise Repetido("Esa persona ya integra esa oficina.")
    momento = ahora_utc()
    if existente is not None:
        existente.activo, existente.nombre = True, nom
        existente.actualizado_en, existente.actualizado_por = momento, _firma(alcance.actor)
        fila = existente
    else:
        fila = IntegranteModel(
            id=uuid.uuid7(),
            oficina_codigo=of.codigo,
            email=correo,
            nombre=nom,
            activo=True,
            actualizado_en=momento,
            actualizado_por=_firma(alcance.actor),
        )
        session.add(fila)
    _evento(
        session,
        alcance.actor,
        "expedientes.integrante.agregar",
        "integrante",
        str(fila.id),
        {"oficina": of.codigo, "nombre": nom},
    )
    await session.commit()
    return fila


async def actualizar_integrante(
    session: AsyncSession, alcance: Alcance, id_integrante: uuid.UUID, nombre: str, activo: bool
) -> IntegranteModel:
    _exigir_gestiona(alcance)
    fila = await session.get(IntegranteModel, id_integrante, with_for_update=True)
    if fila is None:
        raise NoExiste("El integrante no existe.")
    _, nom = validar_integrante(fila.email, nombre)
    anterior = {"nombre": fila.nombre, "activo": fila.activo}
    fila.nombre, fila.activo = nom, activo
    fila.actualizado_en, fila.actualizado_por = ahora_utc(), _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "expedientes.integrante.actualizar",
        "integrante",
        str(fila.id),
        {
            "oficina": fila.oficina_codigo,
            "antes": anterior,
            "despues": {"nombre": nom, "activo": activo},
        },
    )
    await session.commit()
    return fila


# --- Carátula y consulta -----------------------------------------------------------------------


async def _bloquear_numerador(session: AsyncSession, anio: int) -> NumeradorModel:
    """Toma el contador del año con SELECT … FOR UPDATE: quien registre otra carátula del mismo
    año espera a que esta transacción termine. Si algo falla, el rollback devuelve el número
    (no quedan huecos)."""
    await session.execute(
        pg_insert(NumeradorModel).values(anio=anio, ultimo=0).on_conflict_do_nothing()
    )
    fila = await session.get(NumeradorModel, anio, with_for_update=True, populate_existing=True)
    assert fila is not None
    return fila


async def _usados_despues(session: AsyncSession, anio: int, desde: int) -> set[int]:
    consulta = select(ExpedienteModel.numero).where(
        ExpedienteModel.anio == anio, ExpedienteModel.numero > desde
    )
    return set((await session.execute(consulta)).scalars().all())


async def proximo_numero(session: AsyncSession, anio: int) -> int:
    """El número que recibiría la próxima carátula del año (solo informativo)."""
    fila = await session.get(NumeradorModel, anio)
    ultimo = fila.ultimo if fila else 0
    return siguiente_libre(ultimo, await _usados_despues(session, anio, ultimo))


async def fijar_proximo_numero(
    session: AsyncSession, alcance: Alcance, *, anio: int, proximo: int, hoy: date
) -> int:
    """Para seguir la numeración del sistema anterior durante el cambio (por ejemplo, desde el
    8193). No puede quedar por debajo de un número que el sistema ya dio en el año."""
    _exigir_gestiona(alcance)
    if not 2000 <= anio <= hoy.year + 1:
        raise ExpedienteInvalido("Año no válido.")
    validar_proximo(proximo)
    fila = await _bloquear_numerador(session, anio)
    dado = (
        await session.scalar(
            select(func.max(ExpedienteModel.numero)).where(
                ExpedienteModel.anio == anio, ExpedienteModel.numero_automatico.is_(True)
            )
        )
        or 0
    )
    if proximo <= dado:
        raise ExpedienteInvalido(
            f"El próximo número tiene que ser mayor que {dado}, el último que dio el sistema "
            f"en {anio}."
        )
    anterior = fila.ultimo + 1
    fila.ultimo = proximo - 1
    _evento(
        session,
        alcance.actor,
        "expedientes.numeracion",
        "numerador",
        str(anio),
        {"anterior": anterior, "proximo": proximo},
    )
    await session.commit()
    return proximo


async def caratular(
    session: AsyncSession,
    alcance: Alcance,
    *,
    numero: int | None,
    letra: str,
    anio: int | None,
    asunto: str,
    fecha: date | None,
    fojas_iniciales: int,
    oficina_iniciadora: str,
    hoy: date,
) -> ExpedienteModel:
    """Sin número: lo da el sistema (año y fecha de hoy en Argentina) y la letra es la de la
    oficina iniciadora (si la oficina todavía no tiene letra, se usa la escrita). Con número:
    expediente que ya viene del sistema anterior, con su número, letra, año, fecha y fojas."""
    _exigir_gestiona(alcance)
    automatico = numero is None
    if automatico:
        anio, fecha = hoy.year, hoy
    if anio is None or fecha is None:
        raise ExpedienteInvalido("Escribí el año y la fecha de la carátula.")
    of = await session.get(OficinaModel, oficina_iniciadora)
    if of is None or not of.activa:
        raise ExpedienteInvalido("Elegí la oficina iniciadora.")
    # Número automático: la letra es la de la oficina iniciadora, si ya está cargada. Un
    # expediente anterior conserva la letra que traía.
    if automatico and of.letra:
        letra = of.letra
    c = validar_caratula(
        numero=numero if numero is not None else 1,  # el número real se asigna más abajo
        letra=letra,
        anio=anio,
        asunto=asunto,
        fecha=fecha,
        fojas_iniciales=fojas_iniciales,
        hoy=hoy,
    )
    # Con el contador del año tomado, ningún otro registro del mismo año avanza hasta el commit:
    # así el número automático no choca con otro automático ni con uno cargado a mano.
    contador = await _bloquear_numerador(session, c.anio)
    if automatico:
        asignado = siguiente_libre(
            contador.ultimo, await _usados_despues(session, c.anio, contador.ultimo)
        )
        contador.ultimo = asignado
        c = replace(c, numero=asignado)
    else:
        ya = await session.execute(
            select(ExpedienteModel.id).where(
                ExpedienteModel.numero == c.numero,
                ExpedienteModel.letra == c.letra,
                ExpedienteModel.anio == c.anio,
            )
        )
        if ya.first() is not None:
            raise Repetido(
                f"El expediente {identificacion(c.numero, c.letra, c.anio)} ya está registrado."
            )
    momento = ahora_utc()
    fila = ExpedienteModel(
        id=uuid.uuid7(),
        numero=c.numero,
        letra=c.letra,
        anio=c.anio,
        numero_automatico=automatico,
        asunto=c.asunto,
        fecha_caratula=c.fecha,
        oficina_iniciadora=of.codigo,
        oficina_actual=of.codigo,
        estado=EstadoExpediente.EN_OFICINA,
        fojas_iniciales=c.fojas_iniciales,
        ultimo_folio=c.fojas_iniciales,
        cantidad_actuaciones=0,
        creado_en=momento,
        creado_por=_firma(alcance.actor),
        actualizado_en=momento,
    )
    session.add(fila)
    _evento(
        session,
        alcance.actor,
        "expedientes.caratular",
        "expediente",
        str(fila.id),
        {
            "expediente": identificacion(c.numero, c.letra, c.anio),
            "numero_automatico": automatico,
            "oficina_iniciadora": of.codigo,
            "fojas_iniciales": c.fojas_iniciales,
        },
    )
    try:
        await session.commit()
    except IntegrityError as exc:  # dos carátulas iguales al mismo tiempo
        await session.rollback()
        raise Repetido(
            f"El expediente {identificacion(c.numero, c.letra, c.anio)} ya está registrado."
        ) from exc
    return fila


async def buscar(
    session: AsyncSession,
    alcance: Alcance,
    *,
    consulta: str = "",
    estado: str = "",
    oficina: str = "",
    limite: int = 100,
) -> list[ExpedienteModel]:
    _exigir_participa(alcance)
    sentencia = select(ExpedienteModel)
    condicion = _visibles(alcance)
    if condicion is not None:
        sentencia = sentencia.where(condicion)
    q = texto(consulta)[:100]
    if q:
        ident = interpretar_identificacion(q)
        condiciones: list[ColumnElement[bool]] = [
            ExpedienteModel.asunto.ilike(f"%{_escapar(q)}%", escape="\\")
        ]
        if ident is not None:
            numero, letra, anio = ident
            por_numero: list[ColumnElement[bool]] = [ExpedienteModel.numero == numero]
            if letra is not None:
                por_numero.append(ExpedienteModel.letra == letra)
            if anio is not None:
                por_numero.append(ExpedienteModel.anio == anio)
            condiciones.append(and_(*por_numero))
        sentencia = sentencia.where(or_(*condiciones))
    if estado:
        if estado not in {e.value for e in EstadoExpediente}:
            raise ExpedienteInvalido("Estado no válido.")
        sentencia = sentencia.where(ExpedienteModel.estado == estado)
    if oficina:
        sentencia = sentencia.where(ExpedienteModel.oficina_actual == oficina)
    sentencia = sentencia.order_by(ExpedienteModel.actualizado_en.desc()).limit(limite)
    return list((await session.execute(sentencia)).scalars().all())


def _escapar(valor: str) -> str:
    return valor.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True, slots=True)
class Bandeja:
    en_mi_oficina: list[ExpedienteModel]
    para_recibir: list[tuple[ExpedienteModel, PaseModel]]
    enviados: list[tuple[ExpedienteModel, PaseModel]]


async def bandeja(session: AsyncSession, alcance: Alcance) -> Bandeja:
    _exigir_participa(alcance)
    oficinas = list(alcance.oficinas)
    en_oficina = (
        await session.execute(
            select(ExpedienteModel)
            .where(
                ExpedienteModel.oficina_actual.in_(oficinas),
                ExpedienteModel.estado == EstadoExpediente.EN_OFICINA,
            )
            .order_by(ExpedienteModel.actualizado_en.desc())
        )
    ).scalars()
    pendiente = and_(PaseModel.recibido_en.is_(None), PaseModel.anulado_en.is_(None))
    recibir = await session.execute(
        select(ExpedienteModel, PaseModel)
        .join(PaseModel, PaseModel.expediente_id == ExpedienteModel.id)
        .where(pendiente, PaseModel.hacia_oficina.in_(oficinas))
        .order_by(PaseModel.enviado_en)
    )
    enviados = await session.execute(
        select(ExpedienteModel, PaseModel)
        .join(PaseModel, PaseModel.expediente_id == ExpedienteModel.id)
        .where(pendiente, PaseModel.desde_oficina.in_(oficinas))
        .order_by(PaseModel.enviado_en)
    )
    return Bandeja(
        en_mi_oficina=list(en_oficina),
        para_recibir=[(e, p) for e, p in recibir.tuples()],
        enviados=[(e, p) for e, p in enviados.tuples()],
    )


@dataclass(frozen=True, slots=True)
class Detalle:
    expediente: ExpedienteModel
    actuaciones: list[ActuacionModel]
    adjuntos: dict[uuid.UUID, list[AdjuntoModel]]
    pases: list[PaseModel]
    pase_pendiente: PaseModel | None


async def _expediente(
    session: AsyncSession, id_expediente: uuid.UUID, para_actualizar: bool = False
) -> ExpedienteModel:
    fila = await session.get(
        ExpedienteModel, id_expediente, with_for_update=para_actualizar, populate_existing=True
    )
    if fila is None:
        raise NoExiste("El expediente no existe.")
    return fila


async def _pase_pendiente(session: AsyncSession, id_expediente: uuid.UUID) -> PaseModel | None:
    return (
        await session.execute(
            select(PaseModel).where(
                PaseModel.expediente_id == id_expediente,
                PaseModel.recibido_en.is_(None),
                PaseModel.anulado_en.is_(None),
            )
        )
    ).scalar_one_or_none()


async def detalle(session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID) -> Detalle:
    _exigir_participa(alcance)
    await _exigir_visible(session, alcance, id_expediente)
    exp = await _expediente(session, id_expediente)
    actuaciones = list(
        (
            await session.execute(
                select(ActuacionModel)
                .where(ActuacionModel.expediente_id == exp.id)
                .order_by(ActuacionModel.orden)
            )
        ).scalars()
    )
    adjuntos: dict[uuid.UUID, list[AdjuntoModel]] = {}
    for a in (
        await session.execute(
            select(AdjuntoModel)
            .where(AdjuntoModel.expediente_id == exp.id)
            .order_by(AdjuntoModel.subido_en, AdjuntoModel.nombre_archivo)
        )
    ).scalars():
        adjuntos.setdefault(a.actuacion_id, []).append(a)
    pases = list(
        (
            await session.execute(
                select(PaseModel)
                .where(PaseModel.expediente_id == exp.id)
                .order_by(PaseModel.enviado_en)
            )
        ).scalars()
    )
    pendiente = next((p for p in pases if p.recibido_en is None and p.anulado_en is None), None)
    return Detalle(exp, actuaciones, adjuntos, pases, pendiente)


async def adjunto(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, id_adjunto: uuid.UUID
) -> AdjuntoModel:
    _exigir_participa(alcance)
    await _exigir_visible(session, alcance, id_expediente)
    fila = (
        await session.execute(
            select(AdjuntoModel).where(
                AdjuntoModel.id == id_adjunto, AdjuntoModel.expediente_id == id_expediente
            )
        )
    ).scalar_one_or_none()
    if fila is None:
        raise NoExiste("El archivo no existe.")
    await session.refresh(fila, ["contenido"])
    return fila


# --- Actuaciones, pases y archivo --------------------------------------------------------------


def _situacion(exp: ExpedienteModel, pendiente: PaseModel | None) -> Situacion:
    return Situacion(
        EstadoExpediente(exp.estado),
        exp.oficina_actual,
        pendiente.hacia_oficina if pendiente else None,
    )


def _nueva_actuacion(
    session: AsyncSession,
    exp: ExpedienteModel,
    actor: Actor,
    tipo: TipoActuacion,
    oficina: str,
    contenido: str,
    fojas: int,
) -> ActuacionModel:
    desde, hasta, ultimo = foliar(exp.ultimo_folio, fojas)
    momento = ahora_utc()
    fila = ActuacionModel(
        id=uuid.uuid7(),
        expediente_id=exp.id,
        orden=exp.cantidad_actuaciones + 1,
        tipo=tipo,
        oficina_codigo=oficina,
        texto=contenido,
        fojas=fojas,
        folio_desde=desde,
        folio_hasta=hasta,
        autor_id=actor.id[:80],
        autor_nombre=_firma(actor),
        creada_en=momento,
    )
    session.add(fila)
    exp.ultimo_folio = ultimo
    exp.cantidad_actuaciones += 1
    exp.actualizado_en = momento
    return fila


# --- Para otros módulos (compras): mismas reglas, en la transacción de quien llama -----------


async def exigir_visible(session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID) -> None:
    """El usuario puede consultar el expediente (si no, «no existe»)."""
    _exigir_participa(alcance)
    await _expediente(session, id_expediente)
    await _exigir_visible(session, alcance, id_expediente)


async def tomar_en_oficina(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> ExpedienteModel:
    """Bloquea el expediente y exige que esté en una oficina del usuario (sin pase pendiente)."""
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    return exp


async def donde_esta(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> tuple[str, bool]:
    """(oficina actual, si el usuario puede actuar en él ahora). Solo lectura, sin bloquear."""
    exp = await _expediente(session, id_expediente)
    try:
        exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    except ExpedienteInvalido, SinPermisoExpediente:
        return exp.oficina_actual, False
    return exp.oficina_actual, True


def anotar(
    session: AsyncSession, alcance: Alcance, exp: ExpedienteModel, contenido: str, fojas: int
) -> ActuacionModel:
    """Agrega una actuación generada por otro módulo (por ejemplo, el pedido confirmado o el
    cuadro comparativo) al expediente ya tomado con `tomar_en_oficina`. No confirma la
    transacción: lo hace quien llama, junto con sus propios cambios. Con 0 fojas no consume
    folio (una constancia, como el archivo)."""
    if fojas != 0:
        validar_fojas(fojas)
    act = _nueva_actuacion(
        session, exp, alcance.actor, TipoActuacion.NOTA, exp.oficina_actual, contenido, fojas
    )
    _evento(
        session,
        alcance.actor,
        "expedientes.actuacion",
        "expediente",
        str(exp.id),
        {
            "oficina": exp.oficina_actual,
            "orden": act.orden,
            "folios": [act.folio_desde, act.folio_hasta],
        },
    )
    return act


@dataclass(frozen=True, slots=True)
class ArchivoRecibido:
    nombre_archivo: str
    contenido: bytes


async def agregar_actuacion(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    *,
    contenido: str,
    fojas: int,
    archivos: Sequence[ArchivoRecibido],
    tamano_maximo: int,
) -> ActuacionModel:
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    cuerpo = texto_largo(contenido, "el texto de la actuación", 3, LARGO_TEXTO)
    validar_fojas(fojas)
    if len(archivos) > MAX_ADJUNTOS:
        raise ExpedienteInvalido(f"Se pueden adjuntar hasta {MAX_ADJUNTOS} archivos por actuación.")
    if sum(len(a.contenido) for a in archivos) > MAX_TOTAL_ADJUNTOS:
        mb = MAX_TOTAL_ADJUNTOS // (1024 * 1024)
        raise ExpedienteInvalido(f"Entre todos los archivos no pueden superar {mb} MB.")
    validados = [validar_adjunto(a.nombre_archivo, a.contenido, tamano_maximo) for a in archivos]
    act = _nueva_actuacion(
        session, exp, alcance.actor, TipoActuacion.NOTA, exp.oficina_actual, cuerpo, fojas
    )
    await session.flush()
    for a in validados:
        session.add(
            AdjuntoModel(
                id=uuid.uuid7(),
                actuacion_id=act.id,
                expediente_id=exp.id,
                nombre_archivo=a.nombre_archivo,
                tipo=a.tipo,
                tamano=len(a.contenido),
                contenido=a.contenido,
                subido_en=act.creada_en,
            )
        )
    _evento(
        session,
        alcance.actor,
        "expedientes.actuacion",
        "expediente",
        str(exp.id),
        {
            "oficina": exp.oficina_actual,
            "orden": act.orden,
            "folios": [act.folio_desde, act.folio_hasta],
            "adjuntos": [a.nombre_archivo for a in validados],
        },
    )
    await session.commit()
    return act


async def dar_pase(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    *,
    destino: str,
    contenido: str,
    fojas: int,
) -> PaseModel:
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    of = await session.get(OficinaModel, destino)
    validar_destino(exp.oficina_actual, destino, of is not None and of.activa)
    cuerpo = texto_largo(contenido, "la providencia del pase", 5, LARGO_TEXTO)
    validar_fojas(fojas)
    origen = exp.oficina_actual
    act = _nueva_actuacion(session, exp, alcance.actor, TipoActuacion.PASE, origen, cuerpo, fojas)
    exp.estado = EstadoExpediente.EN_PASE
    await session.flush()
    pase = PaseModel(
        id=uuid.uuid7(),
        expediente_id=exp.id,
        actuacion_id=act.id,
        desde_oficina=origen,
        hacia_oficina=destino,
        enviado_en=act.creada_en,
        enviado_por=_firma(alcance.actor),
        motivo_anulacion="",
    )
    session.add(pase)
    _evento(
        session,
        alcance.actor,
        "expedientes.pase",
        "expediente",
        str(exp.id),
        {"desde": origen, "hacia": destino, "orden": act.orden},
    )
    await session.commit()
    return pase


async def recibir(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, id_pase: uuid.UUID
) -> ExpedienteModel:
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    pendiente = await _pase_pendiente(session, exp.id)
    if pendiente is None or pendiente.id != id_pase:
        raise ExpedienteInvalido("Ese pase ya no está pendiente. Actualizá la pantalla.")
    exigir_destino(_situacion(exp, pendiente), alcance.oficinas)
    momento = ahora_utc()
    pendiente.recibido_en, pendiente.recibido_por = momento, _firma(alcance.actor)
    exp.oficina_actual = pendiente.hacia_oficina
    exp.estado = EstadoExpediente.EN_OFICINA
    exp.actualizado_en = momento
    _evento(
        session,
        alcance.actor,
        "expedientes.recibir",
        "expediente",
        str(exp.id),
        {"desde": pendiente.desde_oficina, "hacia": pendiente.hacia_oficina},
    )
    await session.commit()
    return exp


async def anular_pase(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    id_pase: uuid.UUID,
    motivo: str,
) -> ExpedienteModel:
    """Deshace un pase que nadie recibió (por ejemplo, a una oficina equivocada).

    La providencia queda en el expediente con su folio: las fojas no se borran.
    """
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    pendiente = await _pase_pendiente(session, exp.id)
    if pendiente is None or pendiente.id != id_pase:
        raise ExpedienteInvalido("Ese pase ya no está pendiente. Actualizá la pantalla.")
    if not (alcance.gestiona or pendiente.desde_oficina in alcance.oficinas):
        raise SinPermisoExpediente(
            "Solo la oficina que dio el pase o Mesa de Entradas puede anularlo."
        )
    razon = texto_largo(motivo, "el motivo", 5, LARGO_MOTIVO)
    momento = ahora_utc()
    pendiente.anulado_en, pendiente.anulado_por = momento, _firma(alcance.actor)
    pendiente.motivo_anulacion = razon
    exp.estado = EstadoExpediente.EN_OFICINA  # vuelve a quedar en la oficina que lo pasó
    exp.actualizado_en = momento
    _evento(
        session,
        alcance.actor,
        "expedientes.anular_pase",
        "expediente",
        str(exp.id),
        {"desde": pendiente.desde_oficina, "hacia": pendiente.hacia_oficina, "motivo": razon},
    )
    await session.commit()
    return exp


async def archivar(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, motivo: str
) -> ExpedienteModel:
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    razon = texto_largo(motivo, "el motivo del archivo", 5, LARGO_MOTIVO)
    _nueva_actuacion(
        session, exp, alcance.actor, TipoActuacion.ARCHIVO, exp.oficina_actual, razon, 0
    )
    exp.estado = EstadoExpediente.ARCHIVADO
    _evento(
        session,
        alcance.actor,
        "expedientes.archivar",
        "expediente",
        str(exp.id),
        {"oficina": exp.oficina_actual, "motivo": razon},
    )
    await session.commit()
    return exp


async def desarchivar(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, motivo: str
) -> ExpedienteModel:
    _exigir_gestiona(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    if exp.estado != EstadoExpediente.ARCHIVADO:
        raise ExpedienteInvalido("El expediente no está archivado.")
    razon = texto_largo(motivo, "el motivo para desarchivar", 5, LARGO_MOTIVO)
    _nueva_actuacion(
        session, exp, alcance.actor, TipoActuacion.DESARCHIVO, exp.oficina_actual, razon, 0
    )
    exp.estado = EstadoExpediente.EN_OFICINA
    _evento(
        session,
        alcance.actor,
        "expedientes.desarchivar",
        "expediente",
        str(exp.id),
        {"oficina": exp.oficina_actual, "motivo": razon},
    )
    await session.commit()
    return exp


async def contar_bandeja(session: AsyncSession, alcance: Alcance) -> dict[str, int]:
    """Para el tablero de inicio: cuántos hay en mis oficinas y cuántos para recibir."""
    if not alcance.oficinas:
        return {"en_mi_oficina": 0, "para_recibir": 0}
    oficinas = list(alcance.oficinas)
    en_oficina = await session.scalar(
        select(func.count()).where(
            ExpedienteModel.oficina_actual.in_(oficinas),
            ExpedienteModel.estado == EstadoExpediente.EN_OFICINA,
        )
    )
    recibir = await session.scalar(
        select(func.count()).where(
            PaseModel.hacia_oficina.in_(oficinas),
            PaseModel.recibido_en.is_(None),
            PaseModel.anulado_en.is_(None),
        )
    )
    return {"en_mi_oficina": int(en_oficina or 0), "para_recibir": int(recibir or 0)}
