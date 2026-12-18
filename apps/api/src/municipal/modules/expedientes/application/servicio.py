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
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from municipal.config import get_settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.expedientes.domain.conservacion import conservar_hasta, validar_anios
from municipal.modules.expedientes.domain.documento import bloques_de, para_guardar
from municipal.modules.expedientes.domain.flujos import (
    HITOS,
    Clase,
    Condicion,
    Flecha,
    Hechos,
    Opcion,
    PasoFlujo,
    Recorrido,
    Requisito,
    anteriores,
    avance,
    condiciones_de,
    cumple,
    devoluciones,
    exigir_opcion,
    faltantes,
    leer_condiciones,
    oficina_del_paso,
    paso_inicial,
    texto_requisito,
    validar_recorrido,
    validar_tipo,
)
from municipal.modules.expedientes.domain.integridad import (
    DatosActuacion,
    bloqueada,
    cifrar_clave,
    clave_correcta,
    huella_actuacion,
    huella_archivo,
    tras_fallo,
    validar_clave_nueva,
)
from municipal.modules.expedientes.domain.nota import (
    LogoInvalido,
    NotaDoc,
    nota_docx,
    nota_pdf,
    preparar_logo,
)
from municipal.modules.expedientes.domain.pdf_expediente import (
    ActuacionPdf,
    AdjuntoPdf,
    ExpedientePdf,
    PasePdf,
    armar_pdf,
)
from municipal.modules.expedientes.domain.plazos import (
    EstadoPlazo,
    estado_plazo,
    plazo_de_la_parada,
    validar_plazo,
)
from municipal.modules.expedientes.domain.reglas import (
    ETIQUETA_ACTUACION,
    ETIQUETA_ESTADO,
    LARGO_MOTIVO,
    LARGO_NOTA,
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
    ClaveFirmaModel,
    ConfiguracionModel,
    ExpedienteModel,
    FlujoFlechaModel,
    FlujoModel,
    FlujoPasoModel,
    IntegranteModel,
    MembreteLogoModel,
    NumeradorModel,
    OficinaModel,
    PaseModel,
    TipoTramiteModel,
    VinculoModel,
)
from municipal.modules.identidad.domain.actor import Actor, Permiso
from municipal.shared.domain.tiempo import ahora_utc, fecha_local, hoy_local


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
    """Expedientes que ve el usuario: todos (Mesa de Entradas), todos menos los reservados que no
    pasaron por sus oficinas (administradores que consultan todo) o los que pasaron por alguna de
    sus oficinas (iniciadora, actual, o un pase desde o hacia ella). None = todos."""
    if alcance.gestiona:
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
    # Un expediente agregado se ve también por donde pasó el principal al que se unió.
    principal = aliased(ExpedienteModel)
    pase_principal = (
        select(PaseModel.id)
        .where(
            PaseModel.expediente_id == principal.id,
            or_(PaseModel.desde_oficina.in_(oficinas), PaseModel.hacia_oficina.in_(oficinas)),
        )
        .exists()
    )
    por_principal = (
        select(principal.id)
        .where(
            principal.id == ExpedienteModel.agregado_a,
            or_(
                principal.oficina_iniciadora.in_(oficinas),
                principal.oficina_actual.in_(oficinas),
                pase_principal,
            ),
        )
        .exists()
    )
    por_oficina = or_(
        ExpedienteModel.oficina_iniciadora.in_(oficinas),
        ExpedienteModel.oficina_actual.in_(oficinas),
        por_pase,
        por_principal,
    )
    if alcance.consulta_todo:
        return or_(ExpedienteModel.reservado.is_(False), por_oficina)
    return por_oficina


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
    tipo: str | None = None,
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
    flujo: tuple[FlujoModel, int] | None = None
    if tipo:
        flujo_vigente = await _flujo_vigente(session, tipo)
        rec = await recorrido_del_flujo(session, flujo_vigente.id)
        flujo = (flujo_vigente, paso_inicial(rec, of.codigo, of.codigo))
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
        tipo_codigo=flujo[0].tipo_codigo if flujo else None,
        flujo_id=flujo[0].id if flujo else None,
        paso_actual=flujo[1] if flujo else None,
        llego_en=momento,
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
            "tipo": fila.tipo_codigo,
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


# --- Tipos de trámite y flujos -----------------------------------------------------------------

# Lo cumplido en Compras, Gasto y Tesorería para un expediente. Lo calcula quien conoce esos
# módulos (el asistente) y se pasa acá, para no importar módulos que dependen de expedientes.
CalculadorHitos = Callable[[AsyncSession, Alcance, uuid.UUID], Awaitable[frozenset[Any]]]


async def listar_tipos(session: AsyncSession, solo_activos: bool = False) -> list[TipoTramiteModel]:
    consulta = select(TipoTramiteModel).order_by(TipoTramiteModel.nombre)
    if solo_activos:
        consulta = consulta.where(TipoTramiteModel.activo.is_(True))
    return list((await session.execute(consulta)).scalars())


async def _flujo_vigente(session: AsyncSession, tipo: str) -> FlujoModel:
    t = await session.get(TipoTramiteModel, tipo)
    if t is None or not t.activo:
        raise ExpedienteInvalido("Elegí un tipo de trámite válido.")
    fila = (
        await session.execute(
            select(FlujoModel)
            .where(FlujoModel.tipo_codigo == tipo)
            .order_by(FlujoModel.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if fila is None:
        raise ExpedienteInvalido(f"El tipo de trámite {t.nombre} todavía no tiene flujo cargado.")
    return fila


async def flujos_vigentes(
    session: AsyncSession,
) -> list[tuple[TipoTramiteModel, FlujoModel, Recorrido]]:
    """Cada tipo con su última versión del flujo (para Configuración)."""
    resultado = []
    for t in await listar_tipos(session):
        try:
            f = await _flujo_vigente(session, t.codigo) if t.activo else None
        except ExpedienteInvalido:
            f = None
        if f is None:
            f = (
                await session.execute(
                    select(FlujoModel)
                    .where(FlujoModel.tipo_codigo == t.codigo)
                    .order_by(FlujoModel.version.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()
        if f is not None:
            resultado.append((t, f, await recorrido_del_flujo(session, f.id)))
    return resultado


async def recorrido_del_flujo(session: AsyncSession, id_flujo: uuid.UUID) -> Recorrido:
    filas = (
        await session.execute(
            select(FlujoPasoModel)
            .where(FlujoPasoModel.flujo_id == id_flujo)
            .order_by(FlujoPasoModel.orden)
        )
    ).scalars()
    flechas = (
        await session.execute(
            select(FlujoFlechaModel)
            .where(FlujoFlechaModel.flujo_id == id_flujo)
            .order_by(FlujoFlechaModel.desde, FlujoFlechaModel.hacia)
        )
    ).scalars()
    return Recorrido(
        tuple(
            PasoFlujo(
                f.orden,
                f.oficina_codigo,
                f.tarea,
                leer_condiciones(f.requisitos),
                f.plazo_dias,
                Clase(f.clase or Clase.PASO),
                f.pos_x,
                f.pos_y,
            )
            for f in filas
        ),
        tuple(Flecha(f.desde, f.hacia, f.etiqueta) for f in flechas),
    )


async def _nombres_oficinas(session: AsyncSession) -> dict[str, str]:
    return {o.codigo: o.nombre for o in await listar_oficinas(session)}


async def _hechos(
    session: AsyncSession,
    alcance: Alcance,
    exp: ExpedienteModel,
    condiciones: Sequence[Condicion],
    hitos: CalculadorHitos | None,
) -> Hechos:
    """Lo que ya tiene el expediente. Las actuaciones «aquí» son las que agregó la oficina actual
    desde la última vez que recibió el expediente (o desde la carátula)."""
    desde = 0
    ultimo = (
        await session.execute(
            select(ActuacionModel.orden)
            .join(PaseModel, PaseModel.actuacion_id == ActuacionModel.id)
            .where(
                PaseModel.expediente_id == exp.id,
                PaseModel.hacia_oficina == exp.oficina_actual,
                PaseModel.recibido_en.is_not(None),
            )
            .order_by(ActuacionModel.orden.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if ultimo is not None:
        desde = ultimo
    aqui = (
        (
            await session.execute(
                select(ActuacionModel.id).where(
                    ActuacionModel.expediente_id == exp.id,
                    ActuacionModel.oficina_codigo == exp.oficina_actual,
                    ActuacionModel.orden > desde,
                    ActuacionModel.tipo.in_([TipoActuacion.NOTA, TipoActuacion.APROBACION]),
                )
            )
        )
        .scalars()
        .all()
    )
    con_adjunto = 0
    if aqui:
        con_adjunto = int(
            await session.scalar(
                select(func.count(func.distinct(AdjuntoModel.actuacion_id))).where(
                    AdjuntoModel.actuacion_id.in_(list(aqui))
                )
            )
            or 0
        )
    aprobaciones = frozenset(
        (
            await session.execute(
                select(ActuacionModel.oficina_codigo).where(
                    ActuacionModel.expediente_id == exp.id,
                    ActuacionModel.tipo == TipoActuacion.APROBACION,
                )
            )
        ).scalars()
    )
    cumplidos: frozenset[Any] = frozenset()
    if hitos is not None and any(c.requisito in HITOS for c in condiciones):
        cumplidos = await hitos(session, alcance, exp.id)
    return Hechos(cumplidos, aprobaciones, len(aqui), con_adjunto)


@dataclass(frozen=True, slots=True)
class RequisitoEstado:
    clave: str  # Requisito (actuacion, aprobacion, preventiva…)
    texto: str
    cumplido: bool


@dataclass(frozen=True, slots=True)
class PasoEstado:
    orden: int
    oficina: str
    tarea: str
    estado: str  # hecho | actual | pendiente


@dataclass(frozen=True, slots=True)
class CaminoEstado:
    paso: int | None  # None = termina el recorrido
    oficina: str | None
    tarea: str | None
    respuestas: str  # «¿Supera el monto? Sí»
    listo: bool  # los requisitos de este camino están hechos


@dataclass(frozen=True, slots=True)
class EstadoFlujo:
    """Para la pantalla: el recorrido, qué falta para pasar, a quién sigue y a quién devolver."""

    tipo_codigo: str
    tipo_nombre: str
    version: int
    paso_actual: int
    pasos: list[PasoEstado]
    requisitos: list[RequisitoEstado]  # los del paso actual (y los siguientes de la misma oficina)
    siguiente: str | None  # oficina a la que va el pase cuando todo esté hecho
    siguiente_tarea: str | None
    listo_para_pasar: bool
    devolver_a: list[str]
    falta_aprobacion_aqui: bool  # el paso pide la aprobación de la oficina que lo tiene
    plazo: EstadoPlazo | None = None  # del paso actual, si tiene plazo y está en la oficina
    # Si hay una decisión: cada camino posible (la oficina que da el pase elige la respuesta).
    caminos: list[CaminoEstado] = field(default_factory=list)
    recorrido: Recorrido | None = None  # para dibujarlo


async def _visitadas(session: AsyncSession, exp: ExpedienteModel) -> frozenset[str]:
    """Oficinas por donde pasó el expediente: la iniciadora y las que recibieron un pase."""
    recibieron = (
        await session.execute(
            select(PaseModel.hacia_oficina).where(
                PaseModel.expediente_id == exp.id, PaseModel.recibido_en.is_not(None)
            )
        )
    ).scalars()
    return frozenset({exp.oficina_iniciadora, *recibieron})


async def estado_flujo(
    session: AsyncSession,
    alcance: Alcance,
    exp: ExpedienteModel,
    hitos: CalculadorHitos | None,
) -> EstadoFlujo | None:
    if exp.flujo_id is None or exp.paso_actual is None or exp.tipo_codigo is None:
        return None
    flujo = await session.get(FlujoModel, exp.flujo_id)
    tipo = await session.get(TipoTramiteModel, exp.tipo_codigo)
    rec = await recorrido_del_flujo(session, exp.flujo_id)
    nombre = await _nombres_oficinas(session)
    a = avance(rec, exp.paso_actual, exp.oficina_iniciadora)
    condiciones = [c for p in a.a_cumplir for c in p.condiciones]
    for o in a.opciones:
        condiciones.extend(c for p in o.extra for c in p.condiciones)
    h = await _hechos(session, alcance, exp, condiciones, hitos)
    vistas: set[Condicion] = set()
    requisitos: list[RequisitoEstado] = []
    for c in condiciones:
        if c in vistas:
            continue
        vistas.add(c)
        ok = cumple(c, h)
        requisitos.append(
            RequisitoEstado(
                c.requisito.value, texto_requisito(c, nombre, exp.oficina_actual, ok), ok
            )
        )
    actuales = {p.orden for p in a.a_cumplir}
    # Hechos: los pasos anteriores de oficinas por donde pasó (en una decisión pudo ir por otra
    # rama, que queda pendiente).
    visitadas = await _visitadas(session, exp)
    hechos = {
        p.orden
        for p in anteriores(rec, exp.paso_actual)
        if oficina_del_paso(p, exp.oficina_iniciadora) in visitadas
    } - actuales
    lista = [
        PasoEstado(
            p.orden,
            oficina_del_paso(p, exp.oficina_iniciadora),
            p.tarea,
            "actual" if p.orden in actuales else "hecho" if p.orden in hechos else "pendiente",
        )
        for p in rec.en_orden()
        if p.clase == Clase.PASO
    ]
    sigue = oficina_del_paso(a.destino, exp.oficina_iniciadora) if a.destino else None
    caminos = [
        CaminoEstado(
            paso=o.destino.orden if o.destino else None,
            oficina=oficina_del_paso(o.destino, exp.oficina_iniciadora) if o.destino else None,
            tarea=o.destino.tarea if o.destino else None,
            respuestas=o.texto_respuestas(),
            listo=not faltantes(a, h, o),
        )
        for o in a.opciones
    ]
    return EstadoFlujo(
        tipo_codigo=exp.tipo_codigo,
        tipo_nombre=tipo.nombre if tipo else exp.tipo_codigo,
        version=flujo.version if flujo else 1,
        paso_actual=exp.paso_actual,
        pasos=lista,
        requisitos=requisitos,
        siguiente=sigue,
        siguiente_tarea=a.destino.tarea if a.destino else None,
        listo_para_pasar=any(c.listo for c in caminos),
        devolver_a=[
            oficina_del_paso(p, exp.oficina_iniciadora)
            for p in devoluciones(rec, exp.paso_actual, exp.oficina_iniciadora, visitadas)
        ],
        falta_aprobacion_aqui=any(
            c.requisito == Requisito.APROBACION
            and c.oficina == exp.oficina_actual
            and not cumple(c, h)
            for c in condiciones
        ),
        plazo=plazo_del_expediente(exp, rec, _hoy()),
        caminos=caminos if a.hay_decision else [],
        recorrido=rec,
    )


async def asignar_tipo(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, tipo: str
) -> ExpedienteModel:
    """Le da tipo de trámite a un expediente que no tiene (por ejemplo, los registrados antes de
    los flujos). Lo hace Mesa de Entradas o la oficina que lo tiene. Empieza en el primer paso del
    flujo que corresponde a la oficina donde está."""
    _exigir_participa(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    if exp.tipo_codigo is not None:
        raise ExpedienteInvalido("El expediente ya tiene tipo de trámite.")
    s = _situacion(exp, await _pase_pendiente(session, exp.id))
    if not alcance.gestiona:
        exigir_en_oficina(s, alcance.oficinas)
    elif s.estado != EstadoExpediente.EN_OFICINA:
        raise ExpedienteInvalido(
            "Se le puede dar tipo cuando el expediente está en una oficina "
            "(no en pase ni archivado)."
        )
    flujo = await _flujo_vigente(session, tipo)
    rec = await recorrido_del_flujo(session, flujo.id)
    exp.tipo_codigo = flujo.tipo_codigo
    exp.flujo_id = flujo.id
    exp.paso_actual = paso_inicial(rec, exp.oficina_actual, exp.oficina_iniciadora)
    exp.actualizado_en = ahora_utc()
    _evento(
        session,
        alcance.actor,
        "expedientes.asignar_tipo",
        "expediente",
        str(exp.id),
        {"tipo": flujo.tipo_codigo, "version": flujo.version, "paso": exp.paso_actual},
    )
    await session.commit()
    return exp


# --- Actuaciones, pases y archivo --------------------------------------------------------------


def _situacion(exp: ExpedienteModel, pendiente: PaseModel | None) -> Situacion:
    return Situacion(
        EstadoExpediente(exp.estado),
        exp.oficina_actual,
        pendiente.hacia_oficina if pendiente else None,
    )


def _datos_huella(a: ActuacionModel, adjuntos: tuple[str, ...]) -> DatosActuacion:
    return DatosActuacion(
        str(a.expediente_id),
        a.orden,
        str(a.tipo),
        a.oficina_codigo,
        a.texto,
        a.fojas,
        a.folio_desde,
        a.folio_hasta,
        a.autor_id,
        a.autor_nombre,
        a.creada_en,
        adjuntos,
        bool(a.firmada),
        a.formato,
    )


def _nueva_actuacion(
    session: AsyncSession,
    exp: ExpedienteModel,
    actor: Actor,
    tipo: TipoActuacion,
    oficina: str,
    contenido: str,
    fojas: int,
    adjuntos: tuple[str, ...] = (),
    firmada: bool = False,
    formato: str | None = None,
) -> ActuacionModel:
    """Agrega la actuación foliada y la sella con su huella, encadenada con la anterior.
    `adjuntos` son las huellas SHA-256 de sus archivos, en el orden en que se guardan."""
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
        firmada=firmada,
        formato=formato,
    )
    fila.huella = huella_actuacion(exp.ultima_huella, _datos_huella(fila, adjuntos))
    exp.ultima_huella = fila.huella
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
    aprobacion: bool = False,
    clave_firma: str | None = None,
    formato: str | None = None,
) -> ActuacionModel:
    """Con `aprobacion`, la actuación queda como el OK de la oficina (por ejemplo, Intendencia);
    un flujo puede exigirla para dar el pase. Con `clave_firma`, queda firmada. Con `formato` (el
    HTML del editor), el texto plano sale de ahí y se guarda también el formato."""
    _exigir_participa(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    con_formato: str | None = None
    if formato is not None and formato.strip():
        contenido, con_formato = para_guardar(formato)
    cuerpo = texto_largo(contenido, "el texto de la actuación", 3, LARGO_NOTA)
    validar_fojas(fojas)
    if len(archivos) > MAX_ADJUNTOS:
        raise ExpedienteInvalido(f"Se pueden adjuntar hasta {MAX_ADJUNTOS} archivos por actuación.")
    if sum(len(a.contenido) for a in archivos) > MAX_TOTAL_ADJUNTOS:
        mb = MAX_TOTAL_ADJUNTOS // (1024 * 1024)
        raise ExpedienteInvalido(f"Entre todos los archivos no pueden superar {mb} MB.")
    validados = [validar_adjunto(a.nombre_archivo, a.contenido, tamano_maximo) for a in archivos]
    tipo = TipoActuacion.APROBACION if aprobacion else TipoActuacion.NOTA
    huellas = tuple(huella_archivo(a.contenido) for a in validados)
    act = _nueva_actuacion(
        session,
        exp,
        alcance.actor,
        tipo,
        exp.oficina_actual,
        cuerpo,
        fojas,
        huellas,
        firmada,
        con_formato,
    )
    await session.flush()
    for a, h in zip(validados, huellas, strict=True):
        session.add(
            AdjuntoModel(
                id=uuid.uuid7(),
                sha256=h,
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
            "aprobacion": aprobacion,
            "firmada": firmada,
            "con_formato": con_formato is not None,
            "huella": act.huella,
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
    hitos: CalculadorHitos | None = None,
    clave_firma: str | None = None,
    paso_destino: int | None = None,
) -> PaseModel:
    """Sin tipo de trámite: a cualquier oficina activa. Con flujo: solo a la oficina que sigue y
    con los requisitos hechos (`hitos` calcula lo cumplido en Compras, Gasto y Tesorería). Si el
    recorrido tiene una decisión, `paso_destino` dice qué respuesta eligió la oficina."""
    _exigir_participa(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    of = await session.get(OficinaModel, destino)
    validar_destino(exp.oficina_actual, destino, of is not None and of.activa)
    cuerpo = texto_largo(contenido, "la providencia del pase", 5, LARGO_TEXTO)
    validar_fojas(fojas)
    paso_hacia: int | None = None
    opcion: Opcion | None = None
    if exp.flujo_id is not None and exp.paso_actual is not None:
        rec = await recorrido_del_flujo(session, exp.flujo_id)
        a = avance(rec, exp.paso_actual, exp.oficina_iniciadora)
        condiciones = condiciones_de(a) + [
            c for o in a.opciones for p in o.extra for c in p.condiciones
        ]
        h = await _hechos(session, alcance, exp, condiciones, hitos)
        opcion = exigir_opcion(
            a,
            destino,
            exp.oficina_iniciadora,
            h,
            await _nombres_oficinas(session),
            exp.oficina_actual,
            paso_destino,
        )
        paso_hacia = opcion.destino.orden if opcion.destino else None
    return await _pasar(
        session,
        alcance,
        exp,
        TipoActuacion.PASE,
        destino,
        cuerpo,
        fojas,
        paso_hacia,
        firmada,
        respuestas=opcion.texto_respuestas() if opcion else "",
    )


async def _pasar(
    session: AsyncSession,
    alcance: Alcance,
    exp: ExpedienteModel,
    tipo: TipoActuacion,
    destino: str,
    cuerpo: str,
    fojas: int,
    paso_hacia: int | None,
    firmada: bool = False,
    respuestas: str = "",
) -> PaseModel:
    origen = exp.oficina_actual
    act = _nueva_actuacion(
        session, exp, alcance.actor, tipo, origen, cuerpo, fojas, firmada=firmada
    )
    exp.estado = EstadoExpediente.EN_PASE
    await session.flush()
    devolucion = tipo == TipoActuacion.DEVOLUCION
    pase = PaseModel(
        id=uuid.uuid7(),
        expediente_id=exp.id,
        actuacion_id=act.id,
        desde_oficina=origen,
        hacia_oficina=destino,
        enviado_en=act.creada_en,
        enviado_por=_firma(alcance.actor),
        motivo_anulacion="",
        paso_hacia=paso_hacia,
        devolucion=devolucion,
    )
    session.add(pase)
    _evento(
        session,
        alcance.actor,
        "expedientes.devolver" if devolucion else "expedientes.pase",
        "expediente",
        str(exp.id),
        {
            "desde": origen,
            "hacia": destino,
            "orden": act.orden,
            "paso": paso_hacia,
            "firmada": firmada,
            "huella": act.huella,
            **({"respuestas": respuestas} if respuestas else {}),
        },
    )
    await session.commit()
    return pase


async def devolver(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    *,
    destino: str,
    motivo: str,
    fojas: int,
    clave_firma: str | None = None,
) -> PaseModel:
    """Devuelve un expediente con flujo a una oficina anterior del recorrido, con motivo (por
    ejemplo, «falta un dato, corríjanlo»). No exige requisitos. Al recibirlo, la oficina vuelve a
    estar en su paso y tiene que cumplir de nuevo lo que pida."""
    _exigir_participa(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    if exp.flujo_id is None or exp.paso_actual is None:
        raise ExpedienteInvalido(
            "Solo los expedientes con tipo de trámite se devuelven. Usá «Dar pase»."
        )
    rec = await recorrido_del_flujo(session, exp.flujo_id)
    previos = devoluciones(
        rec, exp.paso_actual, exp.oficina_iniciadora, await _visitadas(session, exp)
    )
    paso = next(
        (p for p in previos if oficina_del_paso(p, exp.oficina_iniciadora) == destino), None
    )
    if paso is None:
        raise ExpedienteInvalido("Elegí una oficina anterior del flujo para devolverlo.")
    of = await session.get(OficinaModel, destino)
    if of is None or not of.activa:
        raise ExpedienteInvalido("La oficina elegida no está activa.")
    razon = texto_largo(motivo, "el motivo de la devolución", 5, LARGO_TEXTO)
    validar_fojas(fojas)
    return await _pasar(
        session, alcance, exp, TipoActuacion.DEVOLUCION, destino, razon, fojas, paso.orden, firmada
    )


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
    exp.llego_en = momento
    if pendiente.paso_hacia is not None:
        exp.paso_actual = pendiente.paso_hacia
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
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    motivo: str,
    clave_firma: str | None = None,
) -> ExpedienteModel:
    _exigir_participa(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    razon = texto_largo(motivo, "el motivo del archivo", 5, LARGO_MOTIVO)
    _nueva_actuacion(
        session,
        exp,
        alcance.actor,
        TipoActuacion.ARCHIVO,
        exp.oficina_actual,
        razon,
        0,
        firmada=firmada,
    )
    exp.estado = EstadoExpediente.ARCHIVADO
    exp.archivado_en = ahora_utc()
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
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    motivo: str,
    clave_firma: str | None = None,
) -> ExpedienteModel:
    _exigir_gestiona(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    if exp.estado != EstadoExpediente.ARCHIVADO:
        raise ExpedienteInvalido("El expediente no está archivado.")
    razon = texto_largo(motivo, "el motivo para desarchivar", 5, LARGO_MOTIVO)
    _nueva_actuacion(
        session,
        exp,
        alcance.actor,
        TipoActuacion.DESARCHIVO,
        exp.oficina_actual,
        razon,
        0,
        firmada=firmada,
    )
    exp.archivado_en = None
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
        return {"en_mi_oficina": 0, "para_recibir": 0, "vencidos": 0}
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
    con_flujo = list(
        (
            await session.execute(
                select(ExpedienteModel).where(
                    ExpedienteModel.oficina_actual.in_(oficinas),
                    ExpedienteModel.estado == EstadoExpediente.EN_OFICINA,
                    ExpedienteModel.flujo_id.is_not(None),
                )
            )
        ).scalars()
    )
    vencidos = sum(1 for p in (await plazos_de(session, con_flujo)).values() if p.vencido)
    return {
        "en_mi_oficina": int(en_oficina or 0),
        "para_recibir": int(recibir or 0),
        "vencidos": vencidos,
    }


# --- Firma electrónica con clave de firma -------------------------------------------------------


async def _configuracion(session: AsyncSession) -> ConfiguracionModel:
    cfg = await session.get(ConfiguracionModel, 1)
    if cfg is None:  # la migración la crea; si faltara, firma no obligatoria
        return ConfiguracionModel(id=1, firma_obligatoria=False, actualizado_por="")
    return cfg


async def _firmar(session: AsyncSession, actor: Actor, clave: str | None) -> bool:
    """Comprueba la clave de firma de quien actúa. Sin clave: no firma (o error si la firma es
    obligatoria). Un intento fallido queda contado aunque la acción no se haga; al quinto, la
    clave se bloquea 15 minutos. Se llama ANTES de tomar el expediente (confirma su propia
    transacción)."""
    if not clave:
        if (await _configuracion(session)).firma_obligatoria:
            raise ExpedienteInvalido(
                "Escribí tu clave de firma: en este municipio las actuaciones se firman."
            )
        return False
    fila = await session.get(ClaveFirmaModel, actor.id[:80], with_for_update=True)
    if fila is None:
        raise ExpedienteInvalido(
            "Todavía no creaste tu clave de firma. Creala en Expedientes → Mi clave de firma."
        )
    ahora = ahora_utc()
    if bloqueada(fila.bloqueada_hasta, ahora):
        raise ExpedienteInvalido(
            "Tu clave de firma está bloqueada por intentos fallidos. Probá de nuevo en 15 minutos."
        )
    if not clave_correcta(clave, fila.clave):
        fila.intentos_fallidos, fila.bloqueada_hasta = tras_fallo(fila.intentos_fallidos, ahora)
        _evento(session, actor, "expedientes.firma_fallida", "clave_firma", fila.actor_id, {})
        await session.commit()
        raise ExpedienteInvalido("La clave de firma no es correcta.")
    if fila.intentos_fallidos or fila.bloqueada_hasta:
        fila.intentos_fallidos, fila.bloqueada_hasta = 0, None
    await session.commit()
    return True


@dataclass(frozen=True, slots=True)
class EstadoFirma:
    tiene_clave: bool
    obligatoria: bool
    bloqueada_hasta: Any  # datetime | None


async def estado_firma(session: AsyncSession, actor: Actor) -> EstadoFirma:
    fila = await session.get(ClaveFirmaModel, actor.id[:80])
    cfg = await _configuracion(session)
    hasta = fila.bloqueada_hasta if fila and bloqueada(fila.bloqueada_hasta, ahora_utc()) else None
    return EstadoFirma(fila is not None, cfg.firma_obligatoria, hasta)


async def guardar_clave_firma(
    session: AsyncSession, alcance: Alcance, *, actual: str | None, nueva: str, repetida: str
) -> None:
    """Crea la clave de firma de la persona o la cambia (para cambiarla pide la actual)."""
    _exigir_participa(alcance)
    validar_clave_nueva(nueva, repetida)
    actor = alcance.actor
    fila = await session.get(ClaveFirmaModel, actor.id[:80], with_for_update=True)
    ahora = ahora_utc()
    if fila is not None:
        if bloqueada(fila.bloqueada_hasta, ahora):
            raise ExpedienteInvalido(
                "Tu clave de firma está bloqueada por intentos fallidos. Probá en 15 minutos."
            )
        if not actual or not clave_correcta(actual, fila.clave):
            fila.intentos_fallidos, fila.bloqueada_hasta = tras_fallo(fila.intentos_fallidos, ahora)
            await session.commit()
            raise ExpedienteInvalido("La clave de firma actual no es correcta.")
        fila.clave = cifrar_clave(nueva)
        fila.intentos_fallidos, fila.bloqueada_hasta = 0, None
        fila.nombre, fila.email = _firma(actor), actor.email[:254]
        fila.actualizado_en, fila.actualizado_por = ahora, _firma(actor)
        accion = "expedientes.clave_firma_cambiada"
    else:
        session.add(
            ClaveFirmaModel(
                actor_id=actor.id[:80],
                nombre=_firma(actor),
                email=actor.email[:254],
                clave=cifrar_clave(nueva),
                intentos_fallidos=0,
                bloqueada_hasta=None,
                actualizado_en=ahora,
                actualizado_por=_firma(actor),
            )
        )
        accion = "expedientes.clave_firma_creada"
    _evento(session, actor, accion, "clave_firma", actor.id, {})
    await session.commit()


async def listar_claves_firma(session: AsyncSession, alcance: Alcance) -> list[ClaveFirmaModel]:
    _exigir_gestiona(alcance)
    return list(
        (await session.execute(select(ClaveFirmaModel).order_by(ClaveFirmaModel.nombre))).scalars()
    )


async def blanquear_clave_firma(session: AsyncSession, alcance: Alcance, actor_id: str) -> None:
    """Mesa de Entradas borra la clave de quien la olvidó; la persona crea una nueva."""
    _exigir_gestiona(alcance)
    fila = await session.get(ClaveFirmaModel, actor_id, with_for_update=True)
    if fila is None:
        raise NoExiste("Esa persona no tiene clave de firma.")
    await session.delete(fila)
    _evento(
        session,
        alcance.actor,
        "expedientes.clave_firma_blanqueada",
        "clave_firma",
        actor_id,
        {"de": fila.nombre},
    )
    await session.commit()


async def fijar_firma_obligatoria(session: AsyncSession, alcance: Alcance, valor: bool) -> None:
    _exigir_gestiona(alcance)
    cfg = await session.get(ConfiguracionModel, 1, with_for_update=True)
    if cfg is None:
        raise ExpedienteInvalido("Falta la configuración de expedientes (migración).")
    anterior = cfg.firma_obligatoria
    cfg.firma_obligatoria = valor
    cfg.actualizado_en, cfg.actualizado_por = ahora_utc(), _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "expedientes.firma_obligatoria",
        "configuracion",
        "1",
        {"antes": anterior, "despues": valor},
    )
    await session.commit()


# --- Verificación de integridad -----------------------------------------------------------------


async def verificar_integridad(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID
) -> list[str]:
    """Recalcula las huellas de los archivos y de cada actuación, en cadena. Devuelve los
    problemas encontrados (vacía = íntegro)."""
    det = await detalle(session, alcance, id_expediente)
    problemas: list[str] = []
    huellas_adj: dict[uuid.UUID, list[str]] = {}
    filas = (
        await session.execute(
            select(AdjuntoModel)
            .where(AdjuntoModel.expediente_id == id_expediente)
            .order_by(AdjuntoModel.id)
        )
    ).scalars()
    for a in filas:
        await session.refresh(a, ["contenido"])
        real = huella_archivo(a.contenido)
        if a.sha256 != real:
            problemas.append(f"El archivo «{a.nombre_archivo}» no coincide con su huella.")
        huellas_adj.setdefault(a.actuacion_id, []).append(a.sha256 or real)
    anterior: str | None = None
    for act in det.actuaciones:
        esperada = huella_actuacion(
            anterior, _datos_huella(act, tuple(huellas_adj.get(act.id, [])))
        )
        if act.huella != esperada:
            problemas.append(
                f"La actuación {act.orden} fue modificada o falta una anterior "
                "(no coincide con su huella)."
            )
        anterior = act.huella
    if det.expediente.ultima_huella != anterior:
        problemas.append("Falta la última actuación o se agregó una por fuera del sistema.")
    return problemas


# --- Una nota sola en PDF o Word ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ArchivoNota:
    nombre: str
    tipo_mime: str
    contenido: bytes


TIPO_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


async def nota_descargable(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    id_actuacion: uuid.UUID,
    formato: str,
    zona: str,
) -> ArchivoNota:
    """Una actuación sola, con membrete, lugar y fecha, su formato y el bloque de firma, en PDF
    («pdf») o Word («docx»). Lo puede bajar quien puede ver el expediente; queda en auditoría."""
    if formato not in ("pdf", "docx"):
        raise ExpedienteInvalido("Formato no válido.")
    det = await detalle(session, alcance, id_expediente)  # controla que lo pueda ver
    act = next((a for a in det.actuaciones if a.id == id_actuacion), None)
    if act is None:
        raise NoExiste("La actuación no existe.")
    exp = det.expediente
    nombres = await _nombres_oficinas(session)
    caratula = identificacion(exp.numero, exp.letra, exp.anio)
    nota = NotaDoc(
        organismo="Municipalidad de Rivadavia",
        provincia="San Juan",
        lugar="Rivadavia",
        caratula=caratula,
        asunto=exp.asunto,
        orden=act.orden,
        tipo=ETIQUETA_ACTUACION.get(TipoActuacion(act.tipo), act.tipo),
        oficina=nombres.get(act.oficina_codigo, act.oficina_codigo),
        autor=act.autor_nombre,
        creada_en=act.creada_en,
        zona=zona,
        folio_desde=act.folio_desde,
        folio_hasta=act.folio_hasta,
        firmada=bool(act.firmada),
        huella=act.huella,
        bloques=bloques_de(act.texto, act.formato),
    )
    logo = await session.get(MembreteLogoModel, "decretos" if nota.es_decreto else "notas")
    if logo is not None:
        nota = replace(nota, logo=logo.imagen)
    if formato == "pdf":
        archivo = ArchivoNota(nota.nombre_archivo("pdf"), "application/pdf", nota_pdf(nota))
    else:
        archivo = ArchivoNota(nota.nombre_archivo("docx"), TIPO_DOCX, nota_docx(nota))
    _evento(
        session,
        alcance.actor,
        "expediente.nota_descargada",
        "expediente",
        str(exp.id),
        {"caratula": caratula, "orden": act.orden, "formato": formato},
    )
    await session.commit()
    return archivo


# --- Expediente completo en PDF -----------------------------------------------------------------


async def expediente_pdf(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, zona: str
) -> tuple[str, bytes]:
    """Arma la copia completa en PDF (carátula, índice, pases, actuaciones y archivos) y deja
    constancia en la auditoría de quién la descargó. Devuelve la carátula y el archivo."""
    problemas = await verificar_integridad(session, alcance, id_expediente)
    det = await detalle(session, alcance, id_expediente)
    exp = det.expediente
    nombres = await _nombres_oficinas(session)
    tipos = {t.codigo: t.nombre for t in await listar_tipos(session)}
    for lista in det.adjuntos.values():
        for x in lista:
            await session.refresh(x, ["contenido"])

    def oficina(codigo: str) -> str:
        return nombres.get(codigo, codigo)

    actuaciones = tuple(
        ActuacionPdf(
            orden=a.orden,
            creada_en=a.creada_en,
            tipo=ETIQUETA_ACTUACION.get(TipoActuacion(a.tipo), a.tipo),
            oficina=oficina(a.oficina_codigo),
            autor=a.autor_nombre,
            texto=a.texto,
            fojas=a.fojas,
            folio_desde=a.folio_desde,
            folio_hasta=a.folio_hasta,
            firmada=a.firmada,
            huella=a.huella,
            formato=a.formato,
            adjuntos=tuple(
                AdjuntoPdf(x.nombre_archivo, x.tipo, x.sha256, x.contenido)
                for x in det.adjuntos.get(a.id, [])
            ),
        )
        for a in det.actuaciones
    )
    pases = tuple(
        PasePdf(
            enviado_en=p.enviado_en,
            desde=oficina(p.desde_oficina),
            hacia=oficina(p.hacia_oficina),
            enviado_por=p.enviado_por,
            recibido_en=p.recibido_en,
            recibido_por=p.recibido_por,
            anulado=p.anulado_en is not None,
            devolucion=p.devolucion,
        )
        for p in det.pases
    )
    caratula = identificacion(exp.numero, exp.letra, exp.anio)
    datos = ExpedientePdf(
        caratula=caratula,
        asunto=exp.asunto,
        fecha_caratula=exp.fecha_caratula,
        tipo_tramite=tipos.get(exp.tipo_codigo) if exp.tipo_codigo else None,
        oficina_iniciadora=oficina(exp.oficina_iniciadora),
        oficina_actual=oficina(exp.oficina_actual),
        estado=ETIQUETA_ESTADO.get(EstadoExpediente(exp.estado), exp.estado),
        fojas_iniciales=exp.fojas_iniciales,
        ultimo_folio=exp.ultimo_folio,
        ultima_huella=exp.ultima_huella,
        problemas_integridad=tuple(problemas),
        generado_en=ahora_utc(),
        generado_por=_firma(alcance.actor),
        zona=zona,
        actuaciones=actuaciones,
        pases=pases,
        reservado=exp.reservado,
    )
    contenido = armar_pdf(datos)
    _evento(
        session,
        alcance.actor,
        "expediente.pdf_descargado",
        "expediente",
        str(exp.id),
        {"caratula": caratula, "integro": not problemas, "bytes": len(contenido)},
    )
    await session.commit()
    return caratula, contenido


# --- Plazos por paso ----------------------------------------------------------------------------


def _hoy() -> date:
    return hoy_local(get_settings().municipio_timezone)


def plazo_del_expediente(
    exp: ExpedienteModel, pasos: Recorrido | Sequence[PasoFlujo], hoy: date
) -> EstadoPlazo | None:
    """El plazo de la oficina que lo tiene ahora: los días de su paso (o de sus pasos seguidos),
    contados desde que le llegó. Solo si está en la oficina (no en pase ni archivado)."""
    if exp.estado != EstadoExpediente.EN_OFICINA or exp.paso_actual is None:
        return None
    a = avance(pasos, exp.paso_actual, exp.oficina_iniciadora)
    dias = plazo_de_la_parada(p.plazo_dias for p in a.a_cumplir)
    if dias is None:
        return None
    llego = fecha_local(exp.llego_en, get_settings().municipio_timezone)
    return estado_plazo(llego, dias, hoy)


async def plazos_de(
    session: AsyncSession, expedientes: Sequence[ExpedienteModel]
) -> dict[uuid.UUID, EstadoPlazo]:
    """Los plazos de varios expedientes (para las listas), leyendo cada flujo una sola vez."""
    flujos = {e.flujo_id for e in expedientes if e.flujo_id is not None}
    pasos: dict[uuid.UUID, Recorrido] = {f: await recorrido_del_flujo(session, f) for f in flujos}
    hoy = _hoy()
    resultado: dict[uuid.UUID, EstadoPlazo] = {}
    for e in expedientes:
        if e.flujo_id is None:
            continue
        p = plazo_del_expediente(e, pasos[e.flujo_id], hoy)
        if p is not None:
            resultado[e.id] = p
    return resultado


async def fijar_plazo(
    session: AsyncSession, alcance: Alcance, id_flujo: uuid.UUID, orden: int, dias: int | None
) -> FlujoPasoModel:
    """Mesa de Entradas carga o cambia el plazo de un paso. Rige también para los expedientes
    que ya están en ese paso, contando desde que llegaron a la oficina."""
    _exigir_gestiona(alcance)
    valor = validar_plazo(dias)
    paso = await session.get(FlujoPasoModel, (id_flujo, orden), with_for_update=True)
    if paso is None:
        raise NoExiste("Ese paso del recorrido no existe.")
    anterior = paso.plazo_dias
    paso.plazo_dias = valor
    _evento(
        session,
        alcance.actor,
        "expedientes.fijar_plazo",
        "flujo_paso",
        f"{id_flujo}:{orden}",
        {"anterior": anterior, "nuevo": valor},
    )
    await session.commit()
    return paso


# --- Editor de recorridos (Mesa de Entradas) ---------------------------------------------------


def _estructura(r: Recorrido) -> tuple[Any, ...]:
    """Lo que cambia el funcionamiento del recorrido (no las posiciones ni los plazos)."""
    cajas = tuple(
        sorted(
            (n.orden, n.clase.value, n.oficina, " ".join(n.tarea.split()), n.condiciones)
            for n in r.nodos
        )
    )
    flechas = tuple(sorted((f.desde, f.hacia, f.etiqueta) for f in r.flechas))
    return cajas, flechas


def _normalizar(r: Recorrido) -> Recorrido:
    """Textos sin espacios de más; solo las flechas que salen de una decisión llevan respuesta."""
    nodos = tuple(replace(n, tarea=" ".join(n.tarea.split())) for n in r.nodos)
    decisiones = {n.orden for n in nodos if n.clase == Clase.DECISION}
    flechas = tuple(
        Flecha(f.desde, f.hacia, " ".join(f.etiqueta.split()) if f.desde in decisiones else "")
        for f in r.flechas
    )
    return Recorrido(nodos, flechas)


async def _guardar_version(
    session: AsyncSession, tipo: str, version: int, r: Recorrido, quien: str
) -> FlujoModel:
    f = FlujoModel(
        id=uuid.uuid7(), tipo_codigo=tipo, version=version, creado_en=ahora_utc(), creado_por=quien
    )
    session.add(f)
    await session.flush()
    for n in r.nodos:
        session.add(
            FlujoPasoModel(
                flujo_id=f.id,
                orden=n.orden,
                oficina_codigo=n.oficina if n.clase == Clase.PASO else None,
                tarea=n.tarea,
                requisitos=[c.a_json() for c in n.condiciones],
                plazo_dias=n.plazo_dias,
                clase=n.clase.value,
                pos_x=n.x,
                pos_y=n.y,
            )
        )
    await session.flush()
    for fl in r.flechas:
        session.add(
            FlujoFlechaModel(flujo_id=f.id, desde=fl.desde, hacia=fl.hacia, etiqueta=fl.etiqueta)
        )
    await session.flush()
    return f


async def crear_tipo(
    session: AsyncSession, alcance: Alcance, codigo: str, nombre: str
) -> TipoTramiteModel:
    """Mesa de Entradas crea un tipo de trámite nuevo. Arranca con un recorrido mínimo para
    dibujar: Inicio → la oficina que inicia agrega la nota → Fin."""
    _exigir_gestiona(alcance)
    cod, nom = validar_tipo(codigo, nombre)
    if await session.get(TipoTramiteModel, cod) is not None:
        raise Repetido(f"Ya existe un tipo de trámite con el código {cod}.")
    repetido = await session.scalar(
        select(TipoTramiteModel.codigo).where(func.lower(TipoTramiteModel.nombre) == nom.lower())
    )
    if repetido is not None:
        raise Repetido("Ya existe un tipo de trámite con ese nombre.")
    quien = _firma(alcance.actor)
    t = TipoTramiteModel(
        codigo=cod,
        nombre=nom,
        activo=True,
        conservacion_anios=None,
        actualizado_en=ahora_utc(),
        actualizado_por=quien,
    )
    session.add(t)
    await session.flush()
    inicial = Recorrido(
        (
            PasoFlujo(1, None, "Inicio", clase=Clase.INICIO, x=40, y=34),
            PasoFlujo(2, None, "Nota inicial", (Condicion(Requisito.ACTUACION),), x=300, y=16),
            PasoFlujo(3, None, "Fin", clase=Clase.FIN, x=640, y=34),
        ),
        (Flecha(1, 2), Flecha(2, 3)),
    )
    await _guardar_version(session, cod, 1, inicial, quien)
    _evento(session, alcance.actor, "expedientes.crear_tipo", "tipo_tramite", cod, {"nombre": nom})
    await session.commit()
    return t


async def cambiar_tipo(
    session: AsyncSession, alcance: Alcance, codigo: str, nombre: str, activo: bool
) -> TipoTramiteModel:
    """Cambia el nombre de un tipo o lo da de baja (los expedientes que ya lo tienen siguen)."""
    _exigir_gestiona(alcance)
    t = await session.get(TipoTramiteModel, codigo, with_for_update=True)
    if t is None:
        raise NoExiste("Ese tipo de trámite no existe.")
    _, nom = validar_tipo(codigo, nombre)
    repetido = await session.scalar(
        select(TipoTramiteModel.codigo).where(
            func.lower(TipoTramiteModel.nombre) == nom.lower(), TipoTramiteModel.codigo != codigo
        )
    )
    if repetido is not None:
        raise Repetido("Ya existe un tipo de trámite con ese nombre.")
    antes = {"nombre": t.nombre, "activo": t.activo}
    t.nombre, t.activo = nom, activo
    t.actualizado_en, t.actualizado_por = ahora_utc(), _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "expedientes.cambiar_tipo",
        "tipo_tramite",
        codigo,
        {"antes": antes, "despues": {"nombre": nom, "activo": activo}},
    )
    await session.commit()
    return t


@dataclass(frozen=True, slots=True)
class Guardado:
    flujo: FlujoModel
    version_nueva: bool  # False: solo se movieron cajas o cambiaron plazos


async def guardar_recorrido(
    session: AsyncSession, alcance: Alcance, tipo: str, version_base: int, recorrido: Recorrido
) -> Guardado:
    """Guarda el recorrido dibujado. Si cambia cómo funciona (cajas, oficinas, requisitos,
    flechas), se crea una versión nueva y los expedientes en trámite siguen con la suya. Si solo
    se movieron cajas o cambiaron plazos, se actualiza la versión vigente."""
    _exigir_gestiona(alcance)
    t = await session.get(TipoTramiteModel, tipo, with_for_update=True)
    if t is None:
        raise NoExiste("Ese tipo de trámite no existe.")
    actual = (
        await session.execute(
            select(FlujoModel)
            .where(FlujoModel.tipo_codigo == tipo)
            .order_by(FlujoModel.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if actual is not None and actual.version != version_base:
        raise ExpedienteInvalido(
            "Otra persona guardó este recorrido mientras lo editabas. Actualizá la pantalla."
        )
    r = _normalizar(recorrido)
    for n in r.nodos:
        validar_plazo(n.plazo_dias)
    activas = frozenset(o.codigo for o in await listar_oficinas(session) if o.activa)
    validar_recorrido(r, activas)
    quien = _firma(alcance.actor)
    previo = await recorrido_del_flujo(session, actual.id) if actual is not None else None
    if actual is not None and previo is not None and _estructura(previo) == _estructura(r):
        filas = {
            f.orden: f
            for f in (
                await session.execute(
                    select(FlujoPasoModel).where(FlujoPasoModel.flujo_id == actual.id)
                )
            ).scalars()
        }
        for n in r.nodos:
            fila = filas[n.orden]
            fila.pos_x, fila.pos_y, fila.plazo_dias = n.x, n.y, n.plazo_dias
        _evento(
            session,
            alcance.actor,
            "expedientes.acomodar_recorrido",
            "flujo",
            str(actual.id),
            {"tipo": tipo, "version": actual.version},
        )
        await session.commit()
        return Guardado(actual, False)
    nueva = await _guardar_version(session, tipo, (actual.version if actual else 0) + 1, r, quien)
    _evento(
        session,
        alcance.actor,
        "expedientes.guardar_recorrido",
        "flujo",
        str(nueva.id),
        {
            "tipo": tipo,
            "version": nueva.version,
            "cajas": len(r.nodos),
            "flechas": len(r.flechas),
        },
    )
    await session.commit()
    return Guardado(nueva, True)


# --- Conservación de archivados -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Conservacion:
    anios: int | None  # None: el plazo no está definido para su tipo
    hasta: date | None
    cumplido: bool


async def conservacion_de(
    session: AsyncSession, expedientes: Sequence[ExpedienteModel]
) -> dict[uuid.UUID, Conservacion]:
    """Hasta cuándo conservar cada expediente archivado, según el plazo de su tipo."""
    archivados = [e for e in expedientes if e.archivado_en is not None]
    if not archivados:
        return {}
    anios_tipo = {t.codigo: t.conservacion_anios for t in await listar_tipos(session)}
    sin_tipo = (await _configuracion(session)).conservacion_sin_tipo_anios
    zona = get_settings().municipio_timezone
    hoy = _hoy()
    resultado: dict[uuid.UUID, Conservacion] = {}
    for e in archivados:
        if e.archivado_en is None:
            continue
        anios = anios_tipo.get(e.tipo_codigo) if e.tipo_codigo else sin_tipo
        if anios is None:
            resultado[e.id] = Conservacion(None, None, False)
            continue
        hasta = conservar_hasta(fecha_local(e.archivado_en, zona), anios)
        resultado[e.id] = Conservacion(anios, hasta, hoy > hasta)
    return resultado


async def listar_archivo(
    session: AsyncSession, alcance: Alcance, solo_cumplidos: bool = False
) -> list[tuple[ExpedienteModel, Conservacion]]:
    """Archivados, del más viejo al más nuevo, con su plazo de conservación. Para Mesa de
    Entradas y quien consulta todo."""
    if not (alcance.gestiona or alcance.consulta_todo):
        raise SinPermisoExpediente("Solo Mesa de Entradas puede ver el archivo completo.")
    consulta = select(ExpedienteModel).where(ExpedienteModel.estado == EstadoExpediente.ARCHIVADO)
    condicion = _visibles(alcance)
    if condicion is not None:
        consulta = consulta.where(condicion)
    filas = list(
        (
            await session.execute(
                consulta.order_by(
                    ExpedienteModel.archivado_en, ExpedienteModel.anio, ExpedienteModel.numero
                ).limit(1000)
            )
        ).scalars()
    )
    cons = await conservacion_de(session, filas)
    lista = [(e, cons[e.id]) for e in filas if e.id in cons]
    return [x for x in lista if x[1].cumplido] if solo_cumplidos else lista


async def conservacion_sin_tipo(session: AsyncSession) -> int | None:
    return (await _configuracion(session)).conservacion_sin_tipo_anios


async def fijar_conservacion(
    session: AsyncSession, alcance: Alcance, tipo: str | None, anios: int | None
) -> None:
    """Mesa de Entradas carga los años de conservación de un tipo (o de los sin tipo)."""
    _exigir_gestiona(alcance)
    valor = validar_anios(anios)
    momento = ahora_utc()
    if tipo is None:
        conf = await _configuracion(session)
        anterior = conf.conservacion_sin_tipo_anios
        conf.conservacion_sin_tipo_anios = valor
        conf.actualizado_en, conf.actualizado_por = momento, _firma(alcance.actor)
    else:
        fila = await session.get(TipoTramiteModel, tipo, with_for_update=True)
        if fila is None:
            raise NoExiste("Ese tipo de trámite no existe.")
        anterior = fila.conservacion_anios
        fila.conservacion_anios = valor
        fila.actualizado_en, fila.actualizado_por = momento, _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "expedientes.fijar_conservacion",
        "tipo_tramite",
        tipo or "SIN_TIPO",
        {"anterior": anterior, "nuevo": valor},
    )
    await session.commit()


# --- Reservados ---------------------------------------------------------------------------------


async def marcar_reservado(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    reservado: bool,
    motivo: str,
) -> ExpedienteModel:
    """Mesa de Entradas marca o desmarca un expediente como reservado, siempre con motivo."""
    _exigir_gestiona(alcance)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    if exp.reservado == reservado:
        raise ExpedienteInvalido(
            "El expediente ya es reservado." if reservado else "El expediente no es reservado."
        )
    razon = texto_largo(motivo, "el motivo", 5, LARGO_MOTIVO)
    momento = ahora_utc()
    exp.reservado = reservado
    exp.reservado_motivo = razon if reservado else None
    exp.reservado_por = _firma(alcance.actor) if reservado else None
    exp.reservado_en = momento if reservado else None
    exp.actualizado_en = momento
    _evento(
        session,
        alcance.actor,
        "expedientes.reservar" if reservado else "expedientes.quitar_reserva",
        "expediente",
        str(exp.id),
        {"expediente": identificacion(exp.numero, exp.letra, exp.anio), "motivo": razon},
    )
    await session.commit()
    return exp


# --- Vincular y agregar expedientes -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Vinculo:
    fila: VinculoModel
    otro: ExpedienteModel
    # vinculo: relacionado | agregado_aqui: el otro se agregó a este | agregado_a: este se
    # agregó al otro
    sentido: str


async def _por_identificacion(
    session: AsyncSession, alcance: Alcance, numero: str
) -> ExpedienteModel:
    datos = interpretar_identificacion(numero)
    if datos is None or datos[1] is None or datos[2] is None:
        raise ExpedienteInvalido(
            "Escribí el número completo del otro expediente, por ejemplo 12-INT-2026."
        )
    n, letra, anio = datos
    fila = (
        await session.execute(
            select(ExpedienteModel).where(
                ExpedienteModel.numero == n,
                ExpedienteModel.letra == letra,
                ExpedienteModel.anio == anio,
            )
        )
    ).scalar_one_or_none()
    if fila is None:
        raise NoExiste(f"No encontramos el expediente {n}-{letra}-{anio}.")
    await _exigir_visible(session, alcance, fila.id)
    return fila


async def _vinculo_vigente(
    session: AsyncSession, a: uuid.UUID, b: uuid.UUID
) -> VinculoModel | None:
    return (
        await session.execute(
            select(VinculoModel).where(
                VinculoModel.quitado_en.is_(None),
                or_(
                    and_(VinculoModel.expediente_id == a, VinculoModel.vinculado_id == b),
                    and_(VinculoModel.expediente_id == b, VinculoModel.vinculado_id == a),
                ),
            )
        )
    ).scalar_one_or_none()


async def vinculos(session: AsyncSession, alcance: Alcance, exp: ExpedienteModel) -> list[Vinculo]:
    """Vínculos vigentes del expediente con otros que la persona puede ver."""
    filas = (
        await session.execute(
            select(VinculoModel)
            .where(
                VinculoModel.quitado_en.is_(None),
                or_(VinculoModel.expediente_id == exp.id, VinculoModel.vinculado_id == exp.id),
            )
            .order_by(VinculoModel.creado_en)
        )
    ).scalars()
    condicion = _visibles(alcance)
    resultado: list[Vinculo] = []
    for v in filas:
        otro_id = v.vinculado_id if v.expediente_id == exp.id else v.expediente_id
        consulta = select(ExpedienteModel).where(ExpedienteModel.id == otro_id)
        if condicion is not None:
            consulta = consulta.where(condicion)
        otro = (await session.execute(consulta)).scalar_one_or_none()
        if otro is None:
            continue  # no lo puede ver: no se muestra ni el número
        if v.clase == "agregado":
            sentido = "agregado_aqui" if v.expediente_id == exp.id else "agregado_a"
        else:
            sentido = "vinculo"
        resultado.append(Vinculo(v, otro, sentido))
    return resultado


def _puede_relacionar(alcance: Alcance, exp: ExpedienteModel) -> bool:
    return alcance.gestiona or (
        exp.estado == EstadoExpediente.EN_OFICINA and exp.oficina_actual in alcance.oficinas
    )


async def vincular(
    session: AsyncSession, alcance: Alcance, id_expediente: uuid.UUID, otro: str, motivo: str
) -> ExpedienteModel:
    """Deja anotado que dos expedientes están relacionados. Cada uno sigue su camino."""
    _exigir_participa(alcance)
    await _exigir_visible(session, alcance, id_expediente)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    if not _puede_relacionar(alcance, exp):
        raise SinPermisoExpediente(
            "Vincula la oficina que tiene el expediente (o Mesa de Entradas)."
        )
    vinculado = await _por_identificacion(session, alcance, otro)
    if vinculado.id == exp.id:
        raise ExpedienteInvalido("Elegí otro expediente: no se puede vincular consigo mismo.")
    if await _vinculo_vigente(session, exp.id, vinculado.id) is not None:
        raise ExpedienteInvalido("Esos expedientes ya están vinculados.")
    razon = texto_largo(motivo, "el motivo", 5, LARGO_MOTIVO)
    momento = ahora_utc()
    session.add(
        VinculoModel(
            id=uuid.uuid7(),
            expediente_id=exp.id,
            vinculado_id=vinculado.id,
            clase="vinculo",
            motivo=razon,
            creado_en=momento,
            creado_por=_firma(alcance.actor),
        )
    )
    exp.actualizado_en = momento
    datos = {
        "expediente": identificacion(exp.numero, exp.letra, exp.anio),
        "vinculado": identificacion(vinculado.numero, vinculado.letra, vinculado.anio),
        "motivo": razon,
    }
    _evento(session, alcance.actor, "expedientes.vincular", "expediente", str(exp.id), datos)
    await session.commit()
    return exp


async def desvincular(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    id_vinculo: uuid.UUID,
    motivo: str,
) -> ExpedienteModel:
    _exigir_participa(alcance)
    await _exigir_visible(session, alcance, id_expediente)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    v = await session.get(VinculoModel, id_vinculo, with_for_update=True)
    if v is None or v.quitado_en is not None or exp.id not in (v.expediente_id, v.vinculado_id):
        raise NoExiste("Ese vínculo ya no está. Actualizá la pantalla.")
    if v.clase != "vinculo":
        raise ExpedienteInvalido("Un expediente agregado se separa con «Desagregar».")
    if not _puede_relacionar(alcance, exp):
        raise SinPermisoExpediente(
            "Quita el vínculo la oficina que tiene el expediente (o Mesa de Entradas)."
        )
    razon = texto_largo(motivo, "el motivo", 5, LARGO_MOTIVO)
    momento = ahora_utc()
    v.quitado_en, v.quitado_por, v.motivo_quitado = momento, _firma(alcance.actor), razon
    exp.actualizado_en = momento
    _evento(
        session,
        alcance.actor,
        "expedientes.desvincular",
        "expediente",
        str(exp.id),
        {"vinculo": str(v.id), "motivo": razon},
    )
    await session.commit()
    return exp


async def agregar_expediente(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    otro: str,
    motivo: str,
    clave_firma: str | None = None,
) -> ExpedienteModel:
    """Une otro expediente a este (el principal). Los dos tienen que estar en la oficina de la
    persona. El agregado deja de circular solo; sus fojas pasan a contarse en el principal."""
    _exigir_participa(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    await _exigir_visible(session, alcance, id_expediente)
    exp = await _expediente(session, id_expediente, para_actualizar=True)
    exigir_en_oficina(_situacion(exp, await _pase_pendiente(session, exp.id)), alcance.oficinas)
    agregado = await _por_identificacion(session, alcance, otro)
    if agregado.id == exp.id:
        raise ExpedienteInvalido("Elegí otro expediente: no se puede agregar a sí mismo.")
    agregado = await _expediente(session, agregado.id, para_actualizar=True)
    situacion = _situacion(agregado, await _pase_pendiente(session, agregado.id))
    exigir_en_oficina(situacion, alcance.oficinas)
    if agregado.oficina_actual != exp.oficina_actual:
        raise ExpedienteInvalido(
            "Los dos expedientes tienen que estar en la misma oficina para agregarlos."
        )
    tiene_agregados = await session.scalar(
        select(func.count()).where(ExpedienteModel.agregado_a == agregado.id)
    )
    if tiene_agregados:
        raise ExpedienteInvalido(
            "Ese expediente tiene otros agregados: agregá este a aquel, o desagregalos primero."
        )
    if await _vinculo_vigente(session, exp.id, agregado.id) is not None:
        raise ExpedienteInvalido(
            "Esos expedientes están vinculados: quitá el vínculo antes de agregarlo."
        )
    razon = texto_largo(motivo, "el motivo", 5, LARGO_MOTIVO)
    ident_principal = identificacion(exp.numero, exp.letra, exp.anio)
    ident_agregado = identificacion(agregado.numero, agregado.letra, agregado.anio)
    fojas = agregado.ultimo_folio
    principal_act = _nueva_actuacion(
        session,
        exp,
        alcance.actor,
        TipoActuacion.AGREGACION,
        exp.oficina_actual,
        f"Se agrega el expediente {ident_agregado} ({agregado.asunto}), "
        f"con {fojas} {'foja' if fojas == 1 else 'fojas'}. Motivo: {razon}",
        fojas,
        firmada=firmada,
    )
    folios = (
        f" a fojas {principal_act.folio_desde} a {principal_act.folio_hasta}"
        if principal_act.folio_desde is not None
        else ""
    )
    _nueva_actuacion(
        session,
        agregado,
        alcance.actor,
        TipoActuacion.AGREGACION,
        agregado.oficina_actual,
        f"Se agrega al expediente {ident_principal}{folios}. Motivo: {razon}",
        0,
        firmada=firmada,
    )
    momento = ahora_utc()
    agregado.estado = EstadoExpediente.AGREGADO
    agregado.agregado_a = exp.id
    session.add(
        VinculoModel(
            id=uuid.uuid7(),
            expediente_id=exp.id,
            vinculado_id=agregado.id,
            clase="agregado",
            motivo=razon,
            creado_en=momento,
            creado_por=_firma(alcance.actor),
        )
    )
    _evento(
        session,
        alcance.actor,
        "expedientes.agregar",
        "expediente",
        str(exp.id),
        {"principal": ident_principal, "agregado": ident_agregado, "motivo": razon},
    )
    await session.commit()
    return exp


async def desagregar(
    session: AsyncSession,
    alcance: Alcance,
    id_expediente: uuid.UUID,
    motivo: str,
    clave_firma: str | None = None,
) -> ExpedienteModel:
    """Mesa de Entradas separa un expediente agregado: vuelve a circular solo, en la oficina que
    tiene el principal. Las fojas ya contadas en el principal quedan como están."""
    _exigir_gestiona(alcance)
    firmada = await _firmar(session, alcance.actor, clave_firma)
    agregado = await _expediente(session, id_expediente, para_actualizar=True)
    if agregado.estado != EstadoExpediente.AGREGADO or agregado.agregado_a is None:
        raise ExpedienteInvalido("El expediente no está agregado a otro.")
    exp = await _expediente(session, agregado.agregado_a, para_actualizar=True)
    if exp.estado != EstadoExpediente.EN_OFICINA:
        raise ExpedienteInvalido(
            "El expediente principal tiene que estar en una oficina (no en pase ni archivado)."
        )
    razon = texto_largo(motivo, "el motivo", 5, LARGO_MOTIVO)
    ident_principal = identificacion(exp.numero, exp.letra, exp.anio)
    ident_agregado = identificacion(agregado.numero, agregado.letra, agregado.anio)
    _nueva_actuacion(
        session,
        exp,
        alcance.actor,
        TipoActuacion.DESAGREGACION,
        exp.oficina_actual,
        f"Se desagrega el expediente {ident_agregado}. Motivo: {razon}",
        0,
        firmada=firmada,
    )
    _nueva_actuacion(
        session,
        agregado,
        alcance.actor,
        TipoActuacion.DESAGREGACION,
        exp.oficina_actual,
        f"Se desagrega del expediente {ident_principal}. Motivo: {razon}",
        0,
        firmada=firmada,
    )
    momento = ahora_utc()
    agregado.estado = EstadoExpediente.EN_OFICINA
    agregado.oficina_actual = exp.oficina_actual
    agregado.agregado_a = None
    agregado.llego_en = momento
    v = await _vinculo_vigente(session, exp.id, agregado.id)
    if v is not None:
        v.quitado_en, v.quitado_por, v.motivo_quitado = momento, _firma(alcance.actor), razon
    _evento(
        session,
        alcance.actor,
        "expedientes.desagregar",
        "expediente",
        str(agregado.id),
        {"principal": ident_principal, "agregado": ident_agregado, "motivo": razon},
    )
    await session.commit()
    return agregado


# --- Logos del membrete (Configuración) ----------------------------------------------------------

LOGOS_MEMBRETE = ("notas", "decretos")


@dataclass(frozen=True, slots=True)
class EstadoLogo:
    clave: str
    cargado: bool
    actualizado_por: str | None
    actualizado_en: datetime | None


async def estado_membrete(session: AsyncSession, alcance: Alcance) -> list[EstadoLogo]:
    if not (alcance.participa or alcance.actor.puede(Permiso.CONFIGURAR)):
        raise SinPermisoExpediente(SIN_ACCESO)
    filas = {
        f.clave: f
        for f in (
            await session.execute(
                select(
                    MembreteLogoModel.clave,
                    MembreteLogoModel.actualizado_por,
                    MembreteLogoModel.actualizado_en,
                )
            )
        ).all()
    }
    return [
        EstadoLogo(
            c,
            c in filas,
            filas[c].actualizado_por if c in filas else None,
            filas[c].actualizado_en if c in filas else None,
        )
        for c in LOGOS_MEMBRETE
    ]


async def logo_membrete(session: AsyncSession, alcance: Alcance, clave: str) -> bytes:
    if not (alcance.participa or alcance.actor.puede(Permiso.CONFIGURAR)):
        raise SinPermisoExpediente(SIN_ACCESO)
    fila = await session.get(MembreteLogoModel, clave) if clave in LOGOS_MEMBRETE else None
    if fila is None:
        raise NoExiste("No hay logo cargado.")
    return fila.imagen


def _configura(alcance: Alcance) -> None:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoExpediente("Solo un administrador cambia los logos del membrete.")


async def guardar_logo(
    session: AsyncSession, alcance: Alcance, clave: str, contenido: bytes
) -> None:
    _configura(alcance)
    if clave not in LOGOS_MEMBRETE:
        raise NoExiste("Ese logo no existe.")
    try:
        imagen = preparar_logo(contenido)
    except LogoInvalido as exc:
        raise ExpedienteInvalido(str(exc)) from exc
    fila = await session.get(MembreteLogoModel, clave)
    quien = (alcance.actor.nombre or alcance.actor.id)[:120]
    if fila is None:
        session.add(
            MembreteLogoModel(
                clave=clave, imagen=imagen, actualizado_en=ahora_utc(), actualizado_por=quien
            )
        )
    else:
        fila.imagen, fila.actualizado_en, fila.actualizado_por = imagen, ahora_utc(), quien
    _evento(
        session,
        alcance.actor,
        "expediente.logo_membrete",
        "membrete",
        clave,
        {"bytes": len(imagen)},
    )
    await session.commit()


async def quitar_logo(session: AsyncSession, alcance: Alcance, clave: str) -> None:
    _configura(alcance)
    fila = await session.get(MembreteLogoModel, clave) if clave in LOGOS_MEMBRETE else None
    if fila is None:
        raise NoExiste("No hay logo cargado.")
    await session.delete(fila)
    _evento(session, alcance.actor, "expediente.logo_membrete_quitado", "membrete", clave, {})
    await session.commit()
