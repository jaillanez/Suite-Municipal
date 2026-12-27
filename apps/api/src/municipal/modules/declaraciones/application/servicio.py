"""Casos de uso de la declaración jurada anual de los comercios.

El comercio entra con su cuenta del portal, carga sus datos, baja la hoja, la firma, sube los
papeles y presenta. La oficina de Comercio (la de Habilitaciones) y los administradores reciben,
comparan con ARCA a mano y resuelven.

Los correos se arman acá y se mandan DESPUÉS del commit. Cada cuenta ve solo lo suyo: nunca se le
dice si un CUIT ya declaró desde otra.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from municipal.config import Settings
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.configuracion.application import servicio as parametros
from municipal.modules.declaraciones.domain import pdf
from municipal.modules.declaraciones.domain.reglas import (
    CAMPOS,
    CORRIGE_EL_COMERCIO,
    ETIQUETA_ESTADO,
    ETIQUETA_PAPEL,
    SE_RECTIFICA,
    SIN_DATOS,
    Datos,
    DeclaracionInvalida,
    Estado,
    Papel,
    Parte,
    Situacion,
    categoria,
    codigo_control,
    exigir_paso,
    fuera_de_termino,
    papeles_que_faltan,
    partes_que_faltan,
    validar,
    validar_parte,
)
from municipal.modules.declaraciones.infrastructure.models import (
    ArchivoModel,
    DeclaracionModel,
    EjercicioModel,
    HistorialModel,
)
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.gasto.application.servicio import _evento, _firma, _hoy
from municipal.modules.habilitaciones.application import servicio as habilitaciones
from municipal.modules.habilitaciones.domain.reglas import (
    nombre_archivo,
    solo_digitos,
    tipo_por_contenido,
)
from municipal.modules.identidad.domain.actor import Cuenta
from municipal.modules.rentas.application import registro as rentas_registro
from municipal.modules.rentas.application import servicio as rentas
from municipal.modules.rentas.domain import calculo
from municipal.modules.rentas.domain.calculo import SIN_ZONA, ZONAS, Regimen
from municipal.modules.rentas.domain.catalogo import RentasInvalida
from municipal.modules.rentas.infrastructure.models import ComercioModel
from municipal.modules.rentas.infrastructure.models import (
    ConfiguracionModel as ConfiguracionRentasModel,
)
from municipal.shared.domain.tiempo import ahora_utc, formatear_fecha
from municipal.shared.infrastructure.correo import Mensaje

ACTOR_PORTAL = "portal-comercio"
POR_COMERCIO = "El comercio (por internet)"
MAX_ARCHIVOS = 10
MAX_SIN_PRESENTAR = 20
NO_ABIERTA = "La presentación por internet no está abierta."
RENGLONES = 200
POR_PAGINA = 8


class NoExiste(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class Recibido:
    papel: str
    nombre: str
    contenido: bytes


@dataclass(frozen=True, slots=True)
class Resultado[T]:
    valor: T
    mensajes: list[Mensaje] = field(default_factory=list)


def datos_de(d: DeclaracionModel) -> Datos:
    return Datos(**{f.name: getattr(d, f.name) for f in fields(Datos)})


def control_de(d: DeclaracionModel) -> str:
    return codigo_control(datos_de(d), d.ejercicio)


def numero_de(d: DeclaracionModel) -> str:
    return f"{d.numero}/{d.ejercicio}" if d.numero else ""


async def _organismo(session: AsyncSession) -> str:
    valores = {p.definicion.clave: p.valor for p in await parametros.listar(session, True)}
    municipio = valores.get("municipio_nombre") or ""
    return f"Municipalidad de {municipio}" if municipio else "Municipalidad"


def _anotar(session: AsyncSession, d: DeclaracionModel, por: str, que: str, detalle: str) -> None:
    session.add(
        HistorialModel(
            id=uuid.uuid4(),
            declaracion_id=d.id,
            en=ahora_utc(),
            por=por,
            que=que,
            detalle=detalle,
        )
    )


def _auditar_portal(session: AsyncSession, d: DeclaracionModel, accion: str) -> None:
    # CUIT, importes y contacto no van a la auditoría: ya están en la declaración.
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=ACTOR_PORTAL,
            accion=f"declaraciones.{accion}",
            entidad="declaracion",
            entidad_id=str(d.id),
            datos={"ejercicio": d.ejercicio, "numero": d.numero, "estado": d.estado},
        ),
    )


def _auditar(
    session: AsyncSession, alcance: Alcance, d: DeclaracionModel, accion: str, **datos: Any
) -> None:
    _evento(
        session,
        alcance.actor,
        f"declaraciones.{accion}",
        "declaracion",
        str(d.id),
        {"ejercicio": d.ejercicio, "numero": d.numero, "estado": d.estado, **datos},
    )


# --- Ejercicios --------------------------------------------------------------------------------


async def ejercicios(session: AsyncSession) -> list[EjercicioModel]:
    return list(await session.scalars(select(EjercicioModel).order_by(EjercicioModel.anio.desc())))


def se_presenta(e: EjercicioModel) -> bool:
    """Por internet, hoy. Abre sola el día cargado: el 1 de enero no trabaja nadie."""
    return e.abierta and e.abre_el <= _hoy()


async def _ejercicio(session: AsyncSession, anio: int, *, bloquear: bool = False) -> EjercicioModel:
    e = await session.get(EjercicioModel, anio, with_for_update=bloquear, populate_existing=True)
    if e is None:
        raise NoExiste("Ese ejercicio no está cargado.")
    return e


async def guardar_ejercicio(
    session: AsyncSession,
    alcance: Alcance,
    anio: int,
    *,
    vence_el: date,
    abierta: bool,
    abre_el: date,
    iva_obligatoria: bool,
    sin_iva: bool,
) -> EjercicioModel:
    """Cambia un ejercicio o carga uno nuevo, cuando sale la ordenanza de ese año."""
    await habilitaciones.exigir_opera(session, alcance)
    if not 2027 <= anio <= _hoy().year + 1:
        raise DeclaracionInvalida("Ese año no se puede cargar.")
    if vence_el.year != anio:
        raise DeclaracionInvalida(f"El vencimiento tiene que ser una fecha de {anio}.")
    if abre_el > vence_el:
        raise DeclaracionInvalida("Tiene que abrir antes del vencimiento.")
    e = await session.get(EjercicioModel, anio, with_for_update=True)
    anterior = None
    if e is None:
        e = EjercicioModel(anio=anio, ultimo_numero=0)
        session.add(e)
    else:
        anterior = _ejercicio_dict(e)
    e.vence_el = vence_el
    e.abierta = abierta
    e.abre_el = abre_el
    e.iva_obligatoria = iva_obligatoria
    e.sin_iva = sin_iva
    e.actualizado_en = ahora_utc()
    e.actualizado_por = _firma(alcance.actor)
    _evento(
        session,
        alcance.actor,
        "declaraciones.ejercicio",
        "ejercicio",
        str(anio),
        {"anterior": anterior, "nuevo": _ejercicio_dict(e)},
    )
    await session.commit()
    return e


def _ejercicio_dict(e: EjercicioModel) -> dict[str, Any]:
    return {
        "vence_el": e.vence_el.isoformat(),
        "abierta": e.abierta,
        "abre_el": e.abre_el.isoformat(),
        "iva_obligatoria": e.iva_obligatoria,
        "sin_iva": e.sin_iva,
    }


# --- Lo que hace el comercio -------------------------------------------------------------------


def _direccion(cfg: Settings, d: DeclaracionModel) -> str:
    base = (cfg.sitio_comercio_url or cfg.web_url).rstrip("/")
    return f"{base}/mi-cuenta/declaraciones/{d.id}"


def _correo(d: DeclaracionModel, asunto: str, cuerpo: str) -> list[Mensaje]:
    if not d.correo:  # cargada en papel, sin correo
        return []
    texto = f"Hola, {d.firmante}.\n\n{cuerpo}\n\nDirección de Comercio"
    return [Mensaje(d.correo, asunto, texto)]


def _crear(datos: Datos, ejercicio: int, origen: str) -> DeclaracionModel:
    momento = ahora_utc()
    return DeclaracionModel(
        id=uuid.uuid4(),
        ejercicio=ejercicio,
        numero=None,
        estado=Estado.BORRADOR.value,
        origen=origen,
        rectifica_id=None,
        **{f.name: getattr(datos, f.name) for f in fields(Datos)},
        cuenta_id="",
        presentada_el=None,
        fuera_de_termino=False,
        motivo="",
        arca_resultado="",
        arca_detalle="",
        arca_por="",
        arca_en=None,
        zona="",
        categoria="",
        calculo=None,
        comercio_id=None,
        creada_en=momento,
        actualizada_en=momento,
    )


async def empezar(
    session: AsyncSession, cuenta: Cuenta, anio: int, datos: Datos
) -> DeclaracionModel:
    """Guarda el primer paso, los datos del comercio. Los avisos van al correo de la cuenta, que
    está confirmado."""
    e = await session.get(EjercicioModel, anio)
    if e is None or not se_presenta(e):
        raise DeclaracionInvalida(NO_ABIERTA)
    inicial = replace(
        SIN_DATOS, correo=cuenta.correo, **{c: getattr(datos, c) for c in CAMPOS[Parte.COMERCIO]}
    )
    limpio = validar_parte(inicial, Parte.COMERCIO)
    sin_presentar = await session.scalar(
        select(func.count())
        .select_from(DeclaracionModel)
        .where(
            DeclaracionModel.cuenta_id == cuenta.id,
            DeclaracionModel.estado == Estado.BORRADOR.value,
        )
    )
    if (sin_presentar or 0) >= MAX_SIN_PRESENTAR:
        raise DeclaracionInvalida("Tenés muchas declaraciones sin presentar. Terminá una de esas.")
    d = _crear(limpio, anio, "WEB")
    d.cuenta_id = cuenta.id
    session.add(d)
    await session.flush()
    _anotar(session, d, POR_COMERCIO, "Empezó la declaración", "")
    _auditar_portal(session, d, "empezada")
    await session.commit()
    return d


def _es_suya(cuenta: Cuenta) -> ColumnElement[bool]:
    """Las que hizo con su cuenta, y las que trajo en papel dejando ese mismo correo."""
    D = DeclaracionModel
    return or_(D.cuenta_id == cuenta.id, and_(D.cuenta_id == "", D.correo == cuenta.correo))


async def las_de(session: AsyncSession, cuenta: Cuenta) -> list[DeclaracionModel]:
    filas = await session.scalars(
        select(DeclaracionModel)
        .where(_es_suya(cuenta))
        .order_by(DeclaracionModel.creada_en.desc())
        .limit(RENGLONES)
    )
    return list(filas)


async def la_de(
    session: AsyncSession, cuenta: Cuenta, id_: uuid.UUID, *, para_modificar: bool = False
) -> DeclaracionModel:
    """Una ajena se contesta igual que una que no existe."""
    consulta = select(DeclaracionModel).where(DeclaracionModel.id == id_, _es_suya(cuenta))
    if para_modificar:
        consulta = consulta.with_for_update()
    d = (await session.execute(consulta)).scalar_one_or_none()
    if d is None:
        raise NoExiste("No encontramos esa declaración en tu cuenta.")
    return d


async def _para_corregir(session: AsyncSession, cuenta: Cuenta, id_: uuid.UUID) -> DeclaracionModel:
    d = await la_de(session, cuenta, id_, para_modificar=True)
    if Estado(d.estado) not in CORRIGE_EL_COMERCIO:
        raise DeclaracionInvalida("Esta declaración ya está presentada: no se puede cambiar.")
    return d


async def guardar_parte(
    session: AsyncSession, cuenta: Cuenta, id_: uuid.UUID, parte: Parte, datos: Datos
) -> bool:
    """Guarda un paso. Devuelve si hay que volver a firmar: la hoja firmada decía otra cosa."""
    d = await _para_corregir(session, cuenta, id_)
    anteriores = datos_de(d)
    completa = not partes_que_faltan(anteriores)
    cambios = {c: getattr(datos, c) for c in CAMPOS[parte] if c != "correo"}
    limpio = validar_parte(replace(anteriores, correo=cuenta.correo, **cambios), parte)
    if d.rectifica_id and limpio.cuit != d.cuit:
        raise DeclaracionInvalida("Una rectificativa es siempre del mismo CUIT.")
    antes = control_de(d)
    for f in fields(Datos):
        setattr(d, f.name, getattr(limpio, f.name))
    d.actualizada_en = ahora_utc()
    refirmar = False
    if control_de(d) != antes:
        refirmar = Papel.FIRMADA.value in {a.papel for a in await archivos(session, d.id)}
        await _dar_de_baja(session, d.id, Papel.FIRMADA)
        if completa:
            _anotar(session, d, POR_COMERCIO, "Cambió los datos", "")
            _auditar_portal(session, d, "corregida")
        elif not partes_que_faltan(limpio):
            _anotar(session, d, POR_COMERCIO, "Completó los datos", "")
    await session.commit()
    return refirmar


async def archivos(session: AsyncSession, id_: uuid.UUID) -> list[ArchivoModel]:
    orden = [p.value for p in Papel]
    filas = await session.scalars(
        select(ArchivoModel)
        .where(ArchivoModel.declaracion_id == id_, ArchivoModel.vigente)
        .order_by(ArchivoModel.subido_en)
    )
    return sorted(filas, key=lambda a: orden.index(a.papel))


async def _dar_de_baja(session: AsyncSession, id_: uuid.UUID, papel: Papel) -> None:
    await session.execute(
        update(ArchivoModel)
        .where(
            ArchivoModel.declaracion_id == id_,
            ArchivoModel.papel == papel.value,
            ArchivoModel.vigente,
        )
        .values(vigente=False)
    )


async def _guardar_archivos(
    session: AsyncSession,
    cfg: Settings,
    d: DeclaracionModel,
    recibidos: Sequence[Recibido],
    por: str,
) -> None:
    cargados = await archivos(session, d.id)
    if len(recibidos) + len(cargados) > MAX_ARCHIVOS + len(Papel):
        raise DeclaracionInvalida(f"Hasta {MAX_ARCHIVOS} archivos.")
    for r in recibidos:
        if r.papel not in {p.value for p in Papel}:
            raise DeclaracionInvalida("Ese papel no corresponde.")
        nombre = nombre_archivo(r.nombre)
        tipo = tipo_por_contenido(r.contenido)
        if tipo is None:
            raise DeclaracionInvalida(f"«{nombre}» no es un PDF ni una foto.")
        if len(r.contenido) > cfg.habilitaciones_archivo_max_mb * 1024 * 1024:
            raise DeclaracionInvalida(
                f"«{nombre}» pesa más de {cfg.habilitaciones_archivo_max_mb} MB."
            )
        papel = Papel(r.papel)
        if papel is not Papel.OTRO:  # de los demás hay uno solo: el último
            await _dar_de_baja(session, d.id, papel)
        session.add(
            ArchivoModel(
                id=uuid.uuid4(),
                declaracion_id=d.id,
                papel=papel.value,
                nombre=nombre,
                tipo=tipo,
                tamano=len(r.contenido),
                contenido=r.contenido,
                vigente=True,
                subido_en=ahora_utc(),
                subido_por=por,
            )
        )
        await session.flush()
        _anotar(session, d, por, "Subió un papel", ETIQUETA_PAPEL[papel])


async def subir(
    session: AsyncSession, cfg: Settings, cuenta: Cuenta, id_: uuid.UUID, r: Recibido
) -> None:
    d = await _para_corregir(session, cuenta, id_)
    await _guardar_archivos(session, cfg, d, [r], POR_COMERCIO)
    d.actualizada_en = ahora_utc()
    await session.commit()


async def _exigir_papeles(session: AsyncSession, e: EjercicioModel, d: DeclaracionModel) -> None:
    faltan = papeles_que_faltan(
        {a.papel for a in await archivos(session, d.id)},
        iva_obligatoria=e.iva_obligatoria,
        caracter=d.caracter,
    )
    if faltan:
        raise DeclaracionInvalida(
            "Falta adjuntar: " + ", ".join(ETIQUETA_PAPEL[p] for p in faltan) + "."
        )


async def _asentar_presentacion(
    session: AsyncSession, d: DeclaracionModel, el: date, por: str
) -> None:
    """Pasa a «presentada». El número y la fecha son los de la primera vez."""
    exigir_paso(Estado(d.estado), Estado.PRESENTADA)
    e = await _ejercicio(session, d.ejercicio, bloquear=True)
    await _exigir_papeles(session, e, d)
    if d.numero is None:
        e.ultimo_numero += 1
        d.numero = e.ultimo_numero
        d.presentada_el = el
        d.fuera_de_termino = fuera_de_termino(el, e.vence_el)
        if d.rectifica_id:
            await _reemplazar(session, d, por)
    d.estado = Estado.PRESENTADA.value
    d.motivo = ""
    # Lo que se había comparado con ARCA era de los datos anteriores.
    d.arca_resultado = d.arca_detalle = d.arca_por = ""
    d.arca_en = None
    d.actualizada_en = ahora_utc()
    _anotar(session, d, por, "Presentó la declaración", f"N.º {numero_de(d)}")


async def _reemplazar(session: AsyncSession, d: DeclaracionModel, por: str) -> None:
    assert d.rectifica_id is not None
    anterior = await _declaracion(session, d.rectifica_id, bloquear=True)
    exigir_paso(Estado(anterior.estado), Estado.REEMPLAZADA)
    if anterior.estado != Estado.RECHAZADA.value:
        # Quien cumplió a término y después corrige no queda fuera de término por corregir.
        d.fuera_de_termino = anterior.fuera_de_termino
    anterior.estado = Estado.REEMPLAZADA.value
    anterior.actualizada_en = ahora_utc()
    _anotar(session, anterior, por, "Reemplazada", f"Por la rectificativa n.º {numero_de(d)}")


async def presentar(
    session: AsyncSession, cfg: Settings, cuenta: Cuenta, id_: uuid.UUID
) -> Resultado[DeclaracionModel]:
    d = await _para_corregir(session, cuenta, id_)
    if d.numero is None and not se_presenta(await _ejercicio(session, d.ejercicio)):
        raise DeclaracionInvalida(NO_ABIERTA)
    validar(datos_de(d))
    await _asentar_presentacion(session, d, _hoy(), POR_COMERCIO)
    _auditar_portal(session, d, "presentada")
    await session.commit()
    return Resultado(d, _correo_presentada(d, _direccion(cfg, d)))


def _correo_presentada(d: DeclaracionModel, enlace: str) -> list[Mensaje]:
    assert d.presentada_el is not None
    cuerpo = (
        f"Recibimos la declaración jurada {d.ejercicio} de «{d.comercio}», con el n.º "
        f"{numero_de(d)} y fecha {formatear_fecha(d.presentada_el)}.\n\nLa Dirección de Comercio "
        "la va a revisar. En tu cuenta bajás el comprobante, ves cómo sigue y, si te "
        f"equivocaste, la corregís:\n{enlace}"
    )
    return _correo(d, f"Declaración jurada {d.ejercicio} presentada, n.º {numero_de(d)}", cuerpo)


async def rectificar(session: AsyncSession, cuenta: Cuenta, id_: uuid.UUID) -> uuid.UUID:
    """Empieza la corrección de una ya presentada. La anterior vale hasta que se presente ésta."""
    d = await la_de(session, cuenta, id_, para_modificar=True)
    if Estado(d.estado) not in SE_RECTIFICA:
        raise DeclaracionInvalida("Esta declaración no se puede rectificar.")
    nueva = (
        await session.execute(
            select(DeclaracionModel).where(
                DeclaracionModel.rectifica_id == d.id,
                DeclaracionModel.estado == Estado.BORRADOR.value,
            )
        )
    ).scalar_one_or_none()
    if nueva is None:
        nueva = _crear(datos_de(d), d.ejercicio, "WEB")
        nueva.rectifica_id = d.id
        nueva.cuenta_id = cuenta.id
        nueva.correo = cuenta.correo
        session.add(nueva)
        await session.flush()
        _anotar(session, nueva, POR_COMERCIO, "Empezó una rectificativa", f"De la {numero_de(d)}")
        _auditar_portal(session, nueva, "rectificativa_empezada")
    await session.commit()
    return nueva.id


async def anterior_de(session: AsyncSession, d: DeclaracionModel) -> DeclaracionModel | None:
    return await session.get(DeclaracionModel, d.rectifica_id) if d.rectifica_id else None


async def hoja(session: AsyncSession, d: DeclaracionModel) -> bytes:
    if partes_que_faltan(datos_de(d)):
        raise DeclaracionInvalida("Primero completá los datos de la declaración.")
    e = await _ejercicio(session, d.ejercicio)
    return pdf.hoja_para_firmar(
        datos_de(d),
        organismo=await _organismo(session),
        ejercicio=d.ejercicio,
        sin_iva=e.sin_iva,
        control=control_de(d),
    )


async def comprobante(session: AsyncSession, d: DeclaracionModel) -> bytes:
    if d.presentada_el is None:
        raise DeclaracionInvalida("Todavía no la presentaste.")
    anterior = await anterior_de(session, d)
    return pdf.comprobante(
        datos_de(d),
        organismo=await _organismo(session),
        ejercicio=d.ejercicio,
        numero=numero_de(d),
        presentada=d.presentada_el,
        fuera_de_termino=d.fuera_de_termino,
        rectifica=numero_de(anterior) if anterior else "",
        papeles=[ETIQUETA_PAPEL[Papel(a.papel)] for a in await archivos(session, d.id)],
        control=control_de(d),
    )


# --- Lo que hace la oficina --------------------------------------------------------------------


async def _declaracion(
    session: AsyncSession, id_: uuid.UUID, *, bloquear: bool = False
) -> DeclaracionModel:
    d = await session.get(DeclaracionModel, id_, with_for_update=bloquear, populate_existing=True)
    if d is None:
        raise NoExiste("Esa declaración no existe.")
    return d


async def _de_la_oficina(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID, *, bloquear: bool = False
) -> DeclaracionModel:
    await habilitaciones.exigir_opera(session, alcance)
    d = await _declaracion(session, id_, bloquear=bloquear)
    if d.estado == Estado.BORRADOR.value:  # el comercio todavía no la entregó
        raise NoExiste("Esa declaración no existe.")
    return d


@dataclass(frozen=True, slots=True)
class Bandeja:
    filas: list[DeclaracionModel]  # de la página pedida
    cantidades: dict[str, int]
    total: int


async def bandeja(
    session: AsyncSession,
    alcance: Alcance,
    *,
    ejercicio: int,
    estado: str,
    buscado: str,
    pagina: int,
) -> Bandeja:
    await habilitaciones.exigir_opera(session, alcance)
    D = DeclaracionModel
    del_anio = (D.ejercicio == ejercicio, D.estado != Estado.BORRADOR.value)
    cantidades = {
        e: n
        for e, n in await session.execute(
            select(D.estado, func.count()).where(*del_anio).group_by(D.estado)
        )
    }
    consulta = select(D).where(*del_anio)
    if estado:
        consulta = consulta.where(D.estado == estado)
    texto = " ".join(buscado.split())
    if texto:
        condiciones = [
            D.nombre.icontains(texto, autoescape=True),
            D.comercio.icontains(texto, autoescape=True),
        ]
        numeros = solo_digitos(texto)
        if numeros and numeros == texto.replace("-", "").replace(".", ""):
            condiciones.append(D.cuit.contains(numeros))
            if len(numeros) < 7:
                condiciones.append(D.numero == int(numeros))
        consulta = consulta.where(or_(*condiciones))
    total = await session.scalar(select(func.count()).select_from(consulta.subquery()))
    filas = await session.scalars(
        consulta.order_by(D.numero.desc()).limit(POR_PAGINA).offset((pagina - 1) * POR_PAGINA)
    )
    return Bandeja(list(filas), cantidades, total or 0)


@dataclass(frozen=True, slots=True)
class Tasa:
    """Lo que pagaría por mes, según la zona. Es una cuenta: no genera ninguna deuda."""

    zona: str
    categoria: str
    total: Decimal | None
    pasos: list[str]
    avisos: list[str]


@dataclass(frozen=True, slots=True)
class Ficha:
    declaracion: DeclaracionModel
    archivos: list[ArchivoModel]
    historial: list[HistorialModel]
    tasas: list[Tasa]
    comercios: list[ComercioModel]
    otras: list[DeclaracionModel]  # del mismo CUIT


async def _tasa(session: AsyncSession, d: DeclaracionModel, zona: str) -> Tasa:
    """Con los valores que rigen el 1 de enero de ese ejercicio."""
    regimen = Regimen(d.actividad)
    declarado = d.importe or Decimal(0)
    cfg = await session.get(ConfiguracionRentasModel, 1)
    if cfg is None:  # la migración siembra la fila
        raise NoExiste("Falta la configuración de Rentas.")
    try:
        t, criterios, _, sin_confirmar = await rentas._tarifa(session, cfg, date(d.ejercicio, 1, 1))
        cat = categoria(t, regimen, declarado)
    except RentasInvalida as exc:
        return Tasa(zona, "", None, [], [str(exc)])
    avisos = [f"«{n}» todavía no está confirmada en Rentas." for n in sin_confirmar]
    if not declarado and regimen not in (Regimen.SEGUROS, Regimen.BANCOS, Regimen.EDUCATIVO):
        aviso = "Declaró $ 0: la escala de la ordenanza empieza en $ 1."
        return Tasa(zona, cat, None, [], [aviso, *avisos])
    try:
        r = calculo.comercio(
            t, criterios, regimen=regimen, zona=zona, facturacion=declarado, alumnos=d.alumnos
        )
    except RentasInvalida as exc:
        return Tasa(zona, cat, None, [], [str(exc), *avisos])
    return Tasa(zona, cat, r.total, [p.detalle for p in r.pasos], [*r.avisos, *avisos])


async def ver(session: AsyncSession, alcance: Alcance, id_: uuid.UUID) -> Ficha:
    d = await _de_la_oficina(session, alcance, id_)
    zonas = ("",) if Regimen(d.actividad) in SIN_ZONA else ZONAS
    historial = await session.scalars(
        select(HistorialModel)
        .where(HistorialModel.declaracion_id == id_)
        .order_by(HistorialModel.en)
    )
    otras = await session.scalars(
        select(DeclaracionModel)
        .where(
            DeclaracionModel.cuit == d.cuit,
            DeclaracionModel.id != d.id,
            DeclaracionModel.estado != Estado.BORRADOR.value,
        )
        .order_by(DeclaracionModel.ejercicio.desc(), DeclaracionModel.numero.desc())
        .limit(20)
    )
    return Ficha(
        d,
        await archivos(session, id_),
        list(historial),
        [await _tasa(session, d, z) for z in zonas],
        await rentas_registro.comercios_del_titular(session, d.cuit),
        list(otras),
    )


async def cargar_papel(
    session: AsyncSession,
    cfg: Settings,
    alcance: Alcance,
    anio: int,
    datos: Datos,
    recibida_el: date,
    recibidos: Sequence[Recibido],
) -> Resultado[DeclaracionModel]:
    """La que trajeron en papel. Lleva los mismos papeles: la ordenanza no distingue."""
    await habilitaciones.exigir_opera(session, alcance)
    if recibida_el > _hoy():
        raise DeclaracionInvalida("La fecha en que la recibiste no puede ser futura.")
    await _ejercicio(session, anio)
    d = _crear(validar(datos, exigir_correo=False), anio, "PAPEL")
    session.add(d)
    await session.flush()
    por = _firma(alcance.actor)
    await _guardar_archivos(session, cfg, d, recibidos, por)
    await _asentar_presentacion(session, d, recibida_el, por)
    _auditar(session, alcance, d, "cargada_en_papel")
    await session.commit()
    return Resultado(d, _correo_presentada(d, _direccion(cfg, d)))


async def anotar_arca(
    session: AsyncSession, alcance: Alcance, id_: uuid.UUID, resultado: str, detalle: str
) -> None:
    """Lo que la persona vio al comparar con la constancia de ARCA. El sistema no consulta ARCA."""
    d = await _de_la_oficina(session, alcance, id_, bloquear=True)
    if d.estado != Estado.PRESENTADA.value:
        raise DeclaracionInvalida("Solo se compara con ARCA una declaración presentada.")
    if resultado not in ("COINCIDE", "NO_COINCIDE"):
        raise DeclaracionInvalida("Elegí si los datos coinciden.")
    detalle = " ".join(detalle.split())[:1000]
    if resultado == "NO_COINCIDE" and len(detalle) < 3:
        raise DeclaracionInvalida("Escribí qué no coincide.")
    d.arca_resultado = resultado
    d.arca_detalle = detalle
    d.arca_por = _firma(alcance.actor)
    d.arca_en = d.actualizada_en = ahora_utc()
    que = "Comparó con ARCA: " + ("coincide" if resultado == "COINCIDE" else "no coincide")
    _anotar(session, d, d.arca_por, que, detalle)
    _auditar(session, alcance, d, "comparada_con_arca", resultado=resultado)
    await session.commit()


def _motivo(texto: str) -> str:
    limpio = texto.strip()[:2000]
    if len(limpio) < 3:
        raise DeclaracionInvalida("Escribí el motivo.")
    return limpio


async def devolver(
    session: AsyncSession, cfg: Settings, alcance: Alcance, id_: uuid.UUID, a: Estado, motivo: str
) -> Resultado[DeclaracionModel]:
    """La observa (el comercio corrige) o la rechaza. El motivo le llega al comercio."""
    d = await _de_la_oficina(session, alcance, id_, bloquear=True)
    if a not in (Estado.OBSERVADA, Estado.RECHAZADA):
        raise DeclaracionInvalida("Ese paso no corresponde.")
    exigir_paso(Estado(d.estado), a)
    motivo = _motivo(motivo)
    if a is Estado.OBSERVADA and not d.correo:
        raise DeclaracionInvalida(
            "No tiene correo cargado: no puede corregirla por internet. Rechazala o pedile los "
            "papeles y cargala de nuevo."
        )
    d.estado = a.value
    d.motivo = motivo
    d.actualizada_en = ahora_utc()
    _anotar(session, d, _firma(alcance.actor), ETIQUETA_ESTADO[a], motivo)
    _auditar(session, alcance, d, "observada" if a is Estado.OBSERVADA else "rechazada")
    mensajes: list[Mensaje] = []
    if d.correo:
        if a is Estado.OBSERVADA:
            asunto = f"Hay algo para corregir en tu declaración jurada n.º {numero_de(d)}"
            sigue = "Corregila desde tu cuenta y volvé a presentarla. Conserva el número y la fecha"
        else:
            asunto = f"Tu declaración jurada n.º {numero_de(d)} fue rechazada"
            sigue = "Podés verla en tu cuenta"
        mensajes = _correo(
            d,
            asunto,
            f"La Dirección de Comercio revisó tu declaración:\n\n{motivo}\n\n"
            f"{sigue}:\n{_direccion(cfg, d)}",
        )
    await session.commit()
    return Resultado(d, mensajes)


async def aceptar(
    session: AsyncSession,
    alcance: Alcance,
    id_: uuid.UUID,
    zona: str,
    comercio_id: uuid.UUID | None,
) -> Resultado[DeclaracionModel]:
    """Deja el encuadre asentado y, si se elige un comercio, pasa lo declarado a su ficha. No genera
    cuotas, anticipos ni multas."""
    d = await _de_la_oficina(session, alcance, id_, bloquear=True)
    exigir_paso(Estado(d.estado), Estado.ACEPTADA)
    if Regimen(d.actividad) in SIN_ZONA:
        zona = ""
    elif zona not in ZONAS:
        raise DeclaracionInvalida("Elegí la zona del comercio: A o B.")
    tasa = await _tasa(session, d, zona)
    if comercio_id is not None:
        diciembre = d.situacion == Situacion.DICIEMBRE
        a_la_ficha: dict[str, object] = {
            "ingresos": d.importe,
            "ingresos_mes": date(d.ejercicio - 1, 12, 1) if diciembre else None,
            "declarado_el": d.presentada_el,
            "estacional": d.situacion == Situacion.ESTACIONAL,
        }
        if d.alumnos is not None:
            a_la_ficha["alumnos"] = d.alumnos
        if zona:
            a_la_ficha["zona"] = zona
        try:
            await rentas_registro.anotar_declaracion(
                session, alcance, comercio_id, d.cuit, a_la_ficha
            )
        except RentasInvalida as exc:
            raise DeclaracionInvalida(str(exc)) from exc
    d.estado = Estado.ACEPTADA.value
    d.zona = zona
    d.categoria = tasa.categoria
    d.calculo = {
        "total": None if tasa.total is None else str(tasa.total),
        "pasos": tasa.pasos,
        "avisos": tasa.avisos,
    }
    d.comercio_id = comercio_id
    d.motivo = ""
    d.actualizada_en = ahora_utc()
    encuadre = ", ".join(x for x in (d.categoria, f"Zona {zona}" if zona else "") if x)
    _anotar(session, d, _firma(alcance.actor), "Aceptada", encuadre)
    _auditar(session, alcance, d, "aceptada", categoria=d.categoria, zona=zona)
    await session.commit()
    cuerpo = (
        f"La Dirección de Comercio aceptó la declaración jurada n.º {numero_de(d)} de "
        f"«{d.comercio}»." + (f"\n\nQuedó en: {encuadre}." if encuadre else "")
    )
    return Resultado(d, _correo(d, f"Declaración jurada n.º {numero_de(d)} aceptada", cuerpo))


async def reabrir(session: AsyncSession, alcance: Alcance, id_: uuid.UUID, motivo: str) -> None:
    """Vuelve a revisión. Lo que ya pasó a la ficha del comercio queda como está."""
    d = await _de_la_oficina(session, alcance, id_, bloquear=True)
    if d.estado not in (Estado.ACEPTADA.value, Estado.RECHAZADA.value):
        raise DeclaracionInvalida("Solo se reabre una declaración aceptada o rechazada.")
    motivo = _motivo(motivo)
    d.estado = Estado.PRESENTADA.value
    d.motivo = d.zona = d.categoria = ""
    d.calculo = None
    d.comercio_id = None
    d.actualizada_en = ahora_utc()
    _anotar(session, d, _firma(alcance.actor), "Reabierta", motivo)
    _auditar(session, alcance, d, "reabierta")
    await session.commit()


async def archivo(session: AsyncSession, alcance: Alcance, id_: uuid.UUID) -> ArchivoModel:
    await habilitaciones.exigir_opera(session, alcance)
    a = await session.get(ArchivoModel, id_, options=[undefer(ArchivoModel.contenido)])
    if a is None:
        raise NoExiste("Ese archivo no existe.")
    await _de_la_oficina(session, alcance, a.declaracion_id)
    return a
