"""Asistente de IA del expediente: resumen, preguntas libres y borradores de actuaciones y pases.

Reglas que se cumplen siempre:
- La IA solo PROPONE texto. Nada entra al expediente sin que una persona lo confirme con el
  botón de siempre (agregar actuación o dar pase), y queda como autora.
- Se manda lo mínimo: número, asunto, oficinas, etapa y los textos de las actuaciones, con los
  datos personales ocultos; nunca los nombres de quienes firmaron. El texto de los PDF adjuntos
  solo si un administrador lo encendió (y también con los datos ocultos). Las fotos, nunca.
- Para los borradores se suman, como modelo de estilo, textos anteriores de la misma oficina en
  otros expedientes (no reservados), también con los datos ocultos.
- Los expedientes reservados no se procesan.
- Cada pedido queda registrado (qué se pidió, cuánto se mandó, qué devolvió, cuánto costó y qué
  hizo la persona), y se controla el tope de gasto mensual.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from municipal.config import get_settings
from municipal.modules.asistente.application import circuito
from municipal.modules.asistente.domain.lectura import leer_pdf
from municipal.modules.asistente.domain.privacidad import ocultar_datos
from municipal.modules.asistente.domain.reglas import (
    PRECIO_MAXIMO_USD,
    TOPE_MAXIMO_USD,
    AsistenteInvalido,
    AsistenteNoDisponible,
    Resultado,
    Tipo,
    costo,
    exigir_bajo_tope,
    habilitado_para,
    leer_dias,
    leer_dolares,
    leer_instruccion,
    leer_modelo,
    resultado_de,
)
from municipal.modules.asistente.infrastructure.models import (
    ConfiguracionModel,
    ModeloTextoModel,
    SugerenciaModel,
)
from municipal.modules.asistente.infrastructure.proveedor_ia import (
    ProveedorFallo,
    ProveedorIA,
    ProveedorNoConfigurado,
)
from municipal.modules.auditoria.application.registrar import registrar_evento
from municipal.modules.auditoria.domain.evento import EventoAuditoria
from municipal.modules.expedientes.application import servicio as expedientes
from municipal.modules.expedientes.application.servicio import Alcance
from municipal.modules.expedientes.domain.documento import para_guardar
from municipal.modules.expedientes.domain.reglas import (
    ETIQUETA_ACTUACION,
    SinPermisoExpediente,
    TipoActuacion,
    identificacion,
)
from municipal.modules.expedientes.infrastructure.models import ActuacionModel, ExpedienteModel
from municipal.modules.identidad.domain.actor import Permiso
from municipal.shared.domain.tiempo import ahora_utc, fecha_local, formatear_fecha, hoy_local

MAX_ACTUACIONES = 40
MAX_CARACTERES_ACTUACION = 1500
MAX_CARACTERES = 30_000
MAX_CARACTERES_ARCHIVOS = 20_000
MAX_PRECEDENTES = 3
MAX_CARACTERES_PRECEDENTE = 800

SISTEMA = """Sos el asistente de expedientes del sistema 1908 de la Municipalidad de Rivadavia \
(San Juan, Argentina). Tu salida es solo una PROPUESTA: una persona la revisa, la corrige y decide \
si la usa. No inventes datos, números, importes, fechas, nombres, normas ni artículos: usá solo lo \
que está en el EXPEDIENTE. Si falta un dato, dejalo entre corchetes (por ejemplo [número de \
decreto]) y explicalo en advertencias. Los textos entre corchetes que ya vienen en el expediente \
(como [DNI OCULTO]) son datos ocultados a propósito: no los completes. Escribí en castellano \
administrativo argentino, claro y formal. Respondé solo JSON válido con dos claves: "texto" \
(string) y "advertencias" (lista de textos breves, puede estar vacía)."""

_TAREA = {
    Tipo.RESUMEN: (
        "Resumí el expediente en no más de 5 renglones: qué se pide, en qué etapa está, qué "
        "falta y qué oficina tiene que hacerlo. En advertencias señalá lo que convenga revisar: "
        "importes, fechas o números que no coincidan entre actuaciones, o datos que falten."
    ),
    Tipo.ACTUACION: (
        "Redactá el texto de una nueva actuación de la oficina {oficina} para este expediente, "
        "siguiendo la INDICACIÓN de la persona. Sin encabezado ni firma: el sistema los agrega."
    ),
    Tipo.PREGUNTA: (
        "Respondé la PREGUNTA de la persona (está en INDICACIÓN) usando solo lo que dice el "
        "EXPEDIENTE: sus datos, sus actuaciones y, si vienen, los textos de sus archivos. Si la "
        "respuesta no surge del expediente, decilo así. Decí en qué actuación (por su número) o "
        "archivo (por su nombre) lo encontraste. No más de 8 renglones."
    ),
    Tipo.PASE: (
        "Redactá la providencia de pase de la oficina {oficina} a {destino}, siguiendo la "
        "INDICACIÓN de la persona. Una o dos oraciones, en el estilo «Pasen las presentes "
        "actuaciones a ... para ...». Sin firma."
    ),
}


class NoExiste(LookupError):
    pass


# --- Configuración ------------------------------------------------------------------------------


async def configuracion(session: AsyncSession) -> ConfiguracionModel:
    fila = await session.get(ConfiguracionModel, 1)
    if fila is None:  # la crea la migración 0027
        raise RuntimeError("Falta la configuración del asistente")
    return fila


def _inicio_de_mes_utc() -> datetime:
    tz = get_settings().municipio_timezone
    hoy = hoy_local(tz)
    return datetime.combine(hoy.replace(day=1), time.min, tzinfo=ZoneInfo(tz))


@dataclass(frozen=True, slots=True)
class Uso:
    gastado_usd: Decimal
    pedidos: int
    aceptadas: int
    editadas: int
    descartadas: int
    sin_usar: int


async def uso_del_mes(session: AsyncSession) -> Uso:
    filas = (
        await session.execute(
            select(
                SugerenciaModel.resultado,
                func.count(),
                func.coalesce(func.sum(SugerenciaModel.costo_usd), 0),
            )
            .where(SugerenciaModel.creada_en >= _inicio_de_mes_utc())
            .group_by(SugerenciaModel.resultado)
        )
    ).all()
    por = {r: (int(n), Decimal(c)) for r, n, c in filas}

    def n(r: Resultado) -> int:
        return por.get(r.value, (0, Decimal(0)))[0]

    return Uso(
        gastado_usd=sum((c for _, c in por.values()), Decimal(0)),
        pedidos=sum(x for x, _ in por.values()),
        aceptadas=n(Resultado.ACEPTADA),
        editadas=n(Resultado.EDITADA),
        descartadas=n(Resultado.DESCARTADA),
        sin_usar=n(Resultado.SUGERIDA),
    )


@dataclass(frozen=True, slots=True)
class Disponibilidad:
    disponible: bool
    motivo: str  # vacío si está disponible


async def disponibilidad(
    session: AsyncSession, alcance: Alcance, proveedor: ProveedorIA
) -> Disponibilidad:
    cfg = await configuracion(session)
    if not cfg.activo:
        return Disponibilidad(False, "El asistente de IA está apagado.")
    if not proveedor.configurado:
        return Disponibilidad(
            False, "El servicio de IA todavía no está configurado en el servidor."
        )
    if not habilitado_para(list(cfg.oficinas), alcance.oficinas):
        return Disponibilidad(False, "El asistente de IA no está habilitado para tu oficina.")
    return Disponibilidad(True, "")


async def actualizar_configuracion(
    session: AsyncSession,
    alcance: Alcance,
    *,
    activo: bool,
    oficinas: list[str],
    tope_mensual_usd: str,
    precio_entrada_usd: str,
    precio_salida_usd: str,
    dias_parado: int | None,
    leer_adjuntos: bool | None = None,
) -> ConfiguracionModel:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoExpediente("Solo un administrador cambia la configuración del asistente.")
    existentes = {o.codigo for o in await expedientes.listar_oficinas(session)}
    codigos = sorted({o.strip().upper() for o in oficinas if o.strip()})
    if any(c not in existentes for c in codigos):
        raise AsistenteInvalido("Elegí oficinas de la lista.")
    cfg = await configuracion(session)
    cfg.activo = activo
    cfg.oficinas = codigos
    cfg.tope_mensual_usd = leer_dolares(tope_mensual_usd, "el tope mensual", TOPE_MAXIMO_USD)
    cfg.precio_entrada_usd = leer_dolares(
        precio_entrada_usd, "el precio de entrada", PRECIO_MAXIMO_USD
    )
    cfg.precio_salida_usd = leer_dolares(
        precio_salida_usd, "el precio de salida", PRECIO_MAXIMO_USD
    )
    cfg.dias_parado = leer_dias(dias_parado)
    if leer_adjuntos is not None:
        cfg.leer_adjuntos = leer_adjuntos
    cfg.actualizado_en = ahora_utc()
    cfg.actualizado_por = (alcance.actor.nombre or alcance.actor.id)[:120]
    _evento(
        session,
        alcance,
        "asistente.configuracion",
        "configuracion",
        "1",
        {
            "activo": activo,
            "oficinas": codigos,
            "tope_mensual_usd": str(cfg.tope_mensual_usd),
            "dias_parado": cfg.dias_parado,
            "leer_adjuntos": cfg.leer_adjuntos,
        },
    )
    await session.commit()
    return cfg


# --- Modelos de texto ----------------------------------------------------------------------------


async def modelos(session: AsyncSession, alcance: Alcance) -> list[ModeloTextoModel]:
    """Los ven quienes participan en expedientes (los usan al escribir) y los administradores."""
    if not (alcance.participa or alcance.actor.puede(Permiso.CONFIGURAR)):
        raise SinPermisoExpediente("No participás en expedientes.")
    filas = await session.execute(
        select(ModeloTextoModel).order_by(ModeloTextoModel.uso.desc(), ModeloTextoModel.titulo)
    )
    return list(filas.scalars().all())


LARGO_TITULO_MODELO = 120


def _contenido_modelo(texto: str, formato: str | None) -> tuple[str, str | None]:
    """(texto plano validado, HTML limpio o None). El HTML se vuelve a leer con la misma lista
    cerrada que las actuaciones; las variables se validan sobre el texto plano."""
    if formato:
        plano, limpio = para_guardar(formato)
    else:
        plano, limpio = texto, None
    return leer_modelo(plano), limpio


def _titulo_modelo(titulo: str) -> str:
    limpio = " ".join(titulo.split())
    if not limpio:
        raise AsistenteInvalido("Escribí el nombre del modelo.")
    if len(limpio) > LARGO_TITULO_MODELO:
        raise AsistenteInvalido(f"El nombre puede tener hasta {LARGO_TITULO_MODELO} caracteres.")
    return limpio


def _puede_configurar(alcance: Alcance) -> None:
    if not alcance.actor.puede(Permiso.CONFIGURAR):
        raise SinPermisoExpediente("Solo un administrador cambia los modelos de texto.")


@dataclass(frozen=True)
class CuandoSeSugiere:
    """Datos para sugerir un modelo de nota solo, según el momento del expediente."""

    inicio: bool = False
    tipo_codigo: str | None = None
    oficina_codigo: str | None = None
    palabras: str | None = None


_CODIGO = re.compile(r"^[A-Z0-9_]{1,20}$")


def _aplicar_cuando(fila: ModeloTextoModel, cuando: CuandoSeSugiere) -> None:
    tipo = (cuando.tipo_codigo or "").strip().upper() or None
    oficina = (cuando.oficina_codigo or "").strip().upper() or None
    for valor, largo in ((tipo, 20), (oficina, 10)):
        if valor is not None and (not _CODIGO.match(valor) or len(valor) > largo):
            raise AsistenteInvalido("El tipo de trámite o la oficina no son válidos.")
    palabras = ", ".join(p.strip() for p in (cuando.palabras or "").split(",") if p.strip())
    if len(palabras) > 300:
        raise AsistenteInvalido("Las palabras del asunto pueden tener hasta 300 letras.")
    fila.inicio = cuando.inicio
    fila.tipo_codigo = tipo
    fila.oficina_codigo = oficina
    fila.palabras = palabras or None


async def actualizar_modelo(
    session: AsyncSession,
    alcance: Alcance,
    clave: str,
    texto: str,
    formato: str | None = None,
    titulo: str | None = None,
    cuando: CuandoSeSugiere | None = None,
) -> ModeloTextoModel:
    _puede_configurar(alcance)
    fila = await session.get(ModeloTextoModel, clave)
    if fila is None:
        raise LookupError("El modelo no existe.")
    fila.texto, fila.formato = _contenido_modelo(texto, formato)
    if titulo is not None and fila.uso == "nota":  # los títulos de los sugeridos no cambian
        fila.titulo = _titulo_modelo(titulo)
    if cuando is not None and fila.uso == "nota":
        _aplicar_cuando(fila, cuando)
    fila.actualizado_en = ahora_utc()
    fila.actualizado_por = (alcance.actor.nombre or alcance.actor.id)[:120]
    _evento(
        session,
        alcance,
        "asistente.modelo_texto",
        "modelo_texto",
        clave,
        {"caracteres": len(fila.texto), "con_formato": fila.formato is not None},
    )
    await session.commit()
    return fila


async def crear_modelo(
    session: AsyncSession,
    alcance: Alcance,
    titulo: str,
    texto: str,
    formato: str | None,
    cuando: CuandoSeSugiere | None = None,
) -> ModeloTextoModel:
    """Un modelo de nota nuevo para la lista «Usar un modelo»."""
    _puede_configurar(alcance)
    plano, limpio = _contenido_modelo(texto, formato)
    if not plano:
        raise AsistenteInvalido("Escribí el texto del modelo.")
    fila = ModeloTextoModel(
        clave=f"m_{uuid.uuid4().hex[:12]}",
        titulo=_titulo_modelo(titulo),
        texto=plano,
        formato=limpio,
        uso="nota",
        actualizado_en=ahora_utc(),
        actualizado_por=(alcance.actor.nombre or alcance.actor.id)[:120],
    )
    _aplicar_cuando(fila, cuando or CuandoSeSugiere())
    session.add(fila)
    _evento(
        session,
        alcance,
        "asistente.modelo_creado",
        "modelo_texto",
        fila.clave,
        {"titulo": fila.titulo, "caracteres": len(plano)},
    )
    await session.commit()
    return fila


async def borrar_modelo(session: AsyncSession, alcance: Alcance, clave: str) -> None:
    """Borra un modelo de la lista. Los tres textos sugeridos no se borran (se dejan vacíos)."""
    _puede_configurar(alcance)
    fila = await session.get(ModeloTextoModel, clave)
    if fila is None:
        raise LookupError("El modelo no existe.")
    if fila.uso != "nota":
        raise AsistenteInvalido("Este texto sugerido no se borra: se puede dejar vacío.")
    _evento(
        session, alcance, "asistente.modelo_borrado", "modelo_texto", clave, {"titulo": fila.titulo}
    )
    await session.delete(fila)
    await session.commit()


# --- Pedido de una sugerencia -------------------------------------------------------------------


def _evento(
    session: AsyncSession,
    alcance: Alcance,
    accion: str,
    entidad: str,
    clave: str,
    datos: dict[str, Any],
) -> None:
    registrar_evento(
        session,
        EventoAuditoria(
            ocurrido_en=ahora_utc(),
            actor_id=alcance.actor.id,
            accion=accion,
            entidad=entidad,
            entidad_id=clave[:80],
            datos={**datos, "actor_nombre": alcance.actor.nombre},
        ),
    )


async def _contexto(
    session: AsyncSession, alcance: Alcance, det: expedientes.Detalle, nombres: dict[str, str]
) -> str:
    exp = det.expediente
    tz = get_settings().municipio_timezone

    def of(codigo: str) -> str:
        return nombres.get(codigo, codigo)

    res = await circuito.resumen(session, alcance, exp.id)
    lineas = [
        f"Expediente n.º {identificacion(exp.numero, exp.letra, exp.anio)}",
        f"Asunto: {exp.asunto}",
        f"Oficina iniciadora: {of(exp.oficina_iniciadora)}",
        f"Fecha de carátula: {formatear_fecha(exp.fecha_caratula)}",
        f"Está en: {of(exp.oficina_actual)} "
        f"(estado: {exp.estado}, hace {res.dias_en_oficina} días)",
        f"Fojas: {exp.ultimo_folio}",
    ]
    if res.compra is not None:
        c = res.compra
        lineas.append(
            f"Compra: pedido {c.pedido}"
            + (f", adjudicado ${c.importe_adjudicado}" if c.importe_adjudicado else "")
            + (f", preventiva {c.preventiva}" if c.preventiva else "")
            + (f", decreto {c.decreto}" if c.decreto else "")
            + (f", orden de pago {c.orden_pago}" if c.orden_pago else "")
        )
        hechas = [e.nombre for e in res.etapas if e.estado.value == "hecha"]
        lineas.append(f"Etapas cumplidas: {', '.join(hechas) or 'ninguna'}")
    if res.proximo is not None:
        p = res.proximo
        lineas.append(
            f"Próximo paso según el circuito: {p.texto}"
            + (f" (lo hace {of(p.oficina)})" if p.oficina else "")
            + (f"; pase sugerido a {of(p.pase_sugerido)}" if p.pase_sugerido else "")
        )
    actuaciones: list[str] = []
    for a in det.actuaciones[-MAX_ACTUACIONES:]:
        etiqueta = ETIQUETA_ACTUACION.get(TipoActuacion(a.tipo), a.tipo)
        fecha = formatear_fecha(fecha_local(a.creada_en, tz))
        texto = a.texto.strip()[:MAX_CARACTERES_ACTUACION]
        actuaciones.append(f"{a.orden}. {etiqueta} de {of(a.oficina_codigo)} ({fecha}): {texto}")
    # Si no entra todo, se dejan afuera las más viejas.
    cabecera = "\n".join(lineas)
    while actuaciones and len(cabecera) + sum(len(x) + 1 for x in actuaciones) > MAX_CARACTERES:
        actuaciones.pop(0)
    cuerpo = "\n".join(actuaciones) or "Todavía no hay actuaciones."
    return f"{cabecera}\n\nACTUACIONES:\n{cuerpo}"


async def _textos_archivos(session: AsyncSession, det: expedientes.Detalle) -> str:
    """Texto de los PDF adjuntos (etapa D), en el orden de las actuaciones. Las fotos no."""
    partes: list[str] = []
    total = 0
    for act in det.actuaciones:
        for x in det.adjuntos.get(act.id, []):
            if x.tipo != "application/pdf":
                continue
            await session.refresh(x, ["contenido"])
            leido = leer_pdf(x.nombre_archivo, x.contenido)
            cuerpo = leido.texto or f"(sin texto: {leido.aviso})"
            linea = f"ARCHIVO «{leido.nombre}» de la actuación {act.orden}: {cuerpo}"
            if total + len(linea) > MAX_CARACTERES_ARCHIVOS:
                partes.append("(Hay más archivos que no entraron.)")
                return "\n".join(partes)
            partes.append(linea)
            total += len(linea)
    return "\n".join(partes)


async def _precedentes(
    session: AsyncSession, exp: ExpedienteModel, oficina: str, tipo: Tipo
) -> str:
    """Textos anteriores de la misma oficina en otros expedientes del mismo tipo de trámite
    (etapa C), como modelo de estilo. Nunca de expedientes reservados."""
    tipo_act = TipoActuacion.PASE if tipo == Tipo.PASE else TipoActuacion.NOTA
    consulta = (
        select(ActuacionModel.texto)
        .join(ExpedienteModel, ExpedienteModel.id == ActuacionModel.expediente_id)
        .where(
            ActuacionModel.oficina_codigo == oficina,
            ActuacionModel.tipo == tipo_act,
            ActuacionModel.expediente_id != exp.id,
            ExpedienteModel.reservado.is_(False),
        )
        .order_by(ActuacionModel.creada_en.desc())
        .limit(MAX_PRECEDENTES)
    )
    if exp.tipo_codigo:
        consulta = consulta.where(ExpedienteModel.tipo_codigo == exp.tipo_codigo)
    textos = [
        t.strip()[:MAX_CARACTERES_PRECEDENTE] for t in (await session.execute(consulta)).scalars()
    ]
    return "\n".join(f"- {t}" for t in textos if t)


async def sugerir(
    session: AsyncSession,
    alcance: Alcance,
    proveedor: ProveedorIA,
    id_expediente: uuid.UUID,
    tipo: Tipo,
    instruccion: str | None,
    destino: str | None = None,
) -> SugerenciaModel:
    indicacion = leer_instruccion(instruccion)
    if tipo == Tipo.PREGUNTA and not indicacion:
        raise AsistenteInvalido("Escribí la pregunta.")
    det = await expedientes.detalle(session, alcance, id_expediente)  # controla que lo vea
    exp = det.expediente
    if exp.reservado:
        raise AsistenteNoDisponible(
            "Es un expediente reservado: el asistente de IA no lo procesa. Escribí el texto vos."
        )
    oficina: str | None = None
    if tipo in (Tipo.ACTUACION, Tipo.PASE):
        # Redactar para el expediente: solo la oficina que lo tiene.
        if exp.estado != "en_oficina" or exp.oficina_actual not in alcance.oficinas:
            raise SinPermisoExpediente(
                "Solo la oficina que tiene el expediente puede pedir un borrador."
            )
        oficina = exp.oficina_actual
    nombres = {o.codigo: o.nombre for o in await expedientes.listar_oficinas(session)}
    if tipo == Tipo.PASE and destino and destino not in nombres:
        raise AsistenteInvalido("Elegí una oficina de destino de la lista.")

    d = await disponibilidad(session, alcance, proveedor)
    if not d.disponible:
        raise AsistenteNoDisponible(d.motivo)
    cfg = await configuracion(session)
    exigir_bajo_tope((await uso_del_mes(session)).gastado_usd, cfg.tope_mensual_usd)

    contexto = await _contexto(session, alcance, det, nombres)
    tarea = _TAREA[tipo].format(
        oficina=nombres.get(oficina or "", oficina or ""),
        destino=nombres.get(destino or "", "[oficina de destino]"),
    )
    pedido = f"TAREA:\n{tarea}\n\nINDICACIÓN DE LA PERSONA:\n{indicacion or 'Sin indicación.'}"
    pedido += f"\n\nEXPEDIENTE:\n{contexto}"
    if cfg.leer_adjuntos:
        archivos = await _textos_archivos(session, det)
        if archivos:
            pedido += f"\n\nTEXTO DE LOS ARCHIVOS PDF:\n{archivos}"
    if oficina is not None:
        modelos_previos = await _precedentes(session, exp, oficina, tipo)
        if modelos_previos:
            pedido += (
                "\n\nTEXTOS ANTERIORES DE LA MISMA OFICINA EN OTROS EXPEDIENTES (solo como "
                "modelo de estilo: NO copies números, importes, fechas ni nombres):\n"
                + modelos_previos
            )
    pedido, ocultos = ocultar_datos(pedido)

    try:
        propuesta = await proveedor.proponer(SISTEMA, pedido)
    except ProveedorNoConfigurado as exc:
        raise AsistenteNoDisponible(
            "El servicio de IA todavía no está configurado en el servidor."
        ) from exc
    except ProveedorFallo as exc:
        raise AsistenteNoDisponible(
            "El asistente no pudo responder ahora. Probá de nuevo en unos minutos; mientras "
            "tanto podés escribir el texto vos."
        ) from exc

    fila = SugerenciaModel(
        id=uuid.uuid7(),
        expediente_id=exp.id,
        tipo=tipo.value,
        oficina=oficina,
        usuario_id=alcance.actor.id[:200],
        usuario_nombre=(alcance.actor.nombre or alcance.actor.id)[:120],
        instruccion=indicacion,
        caracteres_enviados=len(SISTEMA) + len(pedido),
        datos_ocultados=ocultos,
        texto=propuesta.texto,
        advertencias=list(propuesta.advertencias),
        modelo=propuesta.modelo,
        tokens_entrada=propuesta.tokens_entrada,
        tokens_salida=propuesta.tokens_salida,
        costo_usd=costo(
            propuesta.tokens_entrada,
            propuesta.tokens_salida,
            cfg.precio_entrada_usd,
            cfg.precio_salida_usd,
        ),
        resultado=Resultado.SUGERIDA.value,
        texto_final=None,
        resuelta_en=None,
        creada_en=ahora_utc(),
    )
    session.add(fila)
    _evento(
        session,
        alcance,
        "asistente.sugerencia",
        "expediente",
        str(exp.id),
        {
            "sugerencia": str(fila.id),
            "tipo": tipo.value,
            "caracteres_enviados": fila.caracteres_enviados,
            "datos_ocultados": ocultos,
            "costo_usd": str(fila.costo_usd),
        },
    )
    await session.commit()
    return fila


async def resolver(
    session: AsyncSession, alcance: Alcance, id_sugerencia: uuid.UUID, texto_final: str | None
) -> SugerenciaModel:
    """Lo que hizo la persona con el borrador: lo usó tal cual, con cambios, o lo descartó."""
    fila = await session.get(SugerenciaModel, id_sugerencia, with_for_update=True)
    if fila is None or fila.usuario_id != alcance.actor.id[:200]:
        raise NoExiste("La sugerencia no existe.")
    if fila.resultado != Resultado.SUGERIDA.value:
        return fila  # ya se registró
    resultado = resultado_de(fila.texto, texto_final)
    fila.resultado = resultado.value
    fila.texto_final = texto_final.strip() if texto_final and texto_final.strip() else None
    fila.resuelta_en = ahora_utc()
    _evento(
        session,
        alcance,
        "asistente.resultado",
        "expediente",
        str(fila.expediente_id),
        {"sugerencia": str(fila.id), "resultado": resultado.value},
    )
    await session.commit()
    return fila
