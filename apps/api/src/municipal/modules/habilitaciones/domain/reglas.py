"""Habilitaciones comerciales (traído de suite-tarjeta): la solicitud pública y el circuito
provisoria → inspección → definitiva → decreto. Dominio puro: estados, transiciones, plazos y
validaciones. Sin base ni red.

En suite-tarjeta el circuito quedó como SUPUESTO a confirmar con el área de Comercio: por eso los
plazos y las reglas condicionales no son constantes acá, salen de `Parametros`, que se edita en
Habilitaciones → Configuración.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum


class HabilitacionInvalida(ValueError):
    """Un dato o un paso que no corresponde. El mensaje es para la persona."""


# --- Solicitud ---------------------------------------------------------------------------------


class EstadoSolicitud(StrEnum):
    RECIBIDA = "RECIBIDA"
    EN_REVISION = "EN_REVISION"
    FALTA_DOCUMENTACION = "FALTA_DOCUMENTACION"
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"


ETIQUETA_SOLICITUD: dict[EstadoSolicitud, str] = {
    EstadoSolicitud.RECIBIDA: "Recibida",
    EstadoSolicitud.EN_REVISION: "En revisión",
    EstadoSolicitud.FALTA_DOCUMENTACION: "Falta documentación",
    EstadoSolicitud.APROBADA: "Aprobada",
    EstadoSolicitud.RECHAZADA: "Rechazada",
}

# Igual que en suite-tarjeta: «recibida» no salta a «aprobada» sin pasar por revisión, y aprobada
# y rechazada son finales. «Aprobada» no es «habilitada»: la solicitud está completa y sigue.
_PASOS_SOLICITUD: dict[EstadoSolicitud, tuple[EstadoSolicitud, ...]] = {
    EstadoSolicitud.RECIBIDA: (
        EstadoSolicitud.EN_REVISION,
        EstadoSolicitud.FALTA_DOCUMENTACION,
        EstadoSolicitud.RECHAZADA,
    ),
    EstadoSolicitud.EN_REVISION: (
        EstadoSolicitud.FALTA_DOCUMENTACION,
        EstadoSolicitud.APROBADA,
        EstadoSolicitud.RECHAZADA,
    ),
    EstadoSolicitud.FALTA_DOCUMENTACION: (
        EstadoSolicitud.EN_REVISION,
        EstadoSolicitud.APROBADA,
        EstadoSolicitud.RECHAZADA,
    ),
    EstadoSolicitud.APROBADA: (),
    EstadoSolicitud.RECHAZADA: (),
}

# Todavía sin resolver: ni aprobadas ni rechazadas.
ESTADOS_ABIERTOS = tuple(e for e, pasos in _PASOS_SOLICITUD.items() if pasos)

# Pasos que exigen explicar el motivo (lo ve el solicitante).
REQUIEREN_MOTIVO = frozenset({EstadoSolicitud.FALTA_DOCUMENTACION, EstadoSolicitud.RECHAZADA})


def pasos_solicitud(estado: EstadoSolicitud) -> tuple[EstadoSolicitud, ...]:
    return _PASOS_SOLICITUD[estado]


def exigir_paso_solicitud(desde: EstadoSolicitud, hacia: EstadoSolicitud) -> None:
    if hacia not in _PASOS_SOLICITUD[desde]:
        raise HabilitacionInvalida(
            f"Una solicitud «{ETIQUETA_SOLICITUD[desde].lower()}» no puede pasar a "
            f"«{ETIQUETA_SOLICITUD[hacia].lower()}»."
        )


@dataclass(frozen=True, slots=True)
class DatosSolicitud:
    titular_nombre: str
    titular_apellido: str
    dni: str
    razon_social: str
    nombre_fantasia: str
    calle: str
    numero: str
    nomenclatura_catastral: str
    rubro: str
    telefono: str
    email: str


class DatoInvalido(HabilitacionInvalida):
    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo


def _texto(valor: str, maximo: int) -> str:
    return " ".join((valor or "").split())[:maximo]


def solo_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def validar_solicitud(d: DatosSolicitud) -> DatosSolicitud:
    """Normaliza y valida el formulario. Mismas reglas que suite-tarjeta: identidad separada,
    domicilio en calle + número + nomenclatura catastral de 12 dígitos, teléfono y correo."""
    limpio = DatosSolicitud(
        titular_nombre=_texto(d.titular_nombre, 120),
        titular_apellido=_texto(d.titular_apellido, 120),
        dni=solo_digitos(d.dni),
        razon_social=_texto(d.razon_social, 200),
        nombre_fantasia=_texto(d.nombre_fantasia, 200),
        calle=_texto(d.calle, 200),
        numero=_texto(d.numero, 20),
        nomenclatura_catastral=solo_digitos(d.nomenclatura_catastral),
        rubro=_texto(d.rubro, 120),
        telefono=_texto(d.telefono, 40),
        email=(d.email or "").strip().lower()[:255],
    )
    obligatorios = {
        "titular_nombre": "Escribí el nombre del titular.",
        "titular_apellido": "Escribí el apellido del titular.",
        "dni": "Escribí el DNI del titular.",
        "razon_social": "Escribí la razón social.",
        "calle": "Elegí la calle.",
        "numero": "Escribí el número.",
        "nomenclatura_catastral": "Escribí la nomenclatura catastral.",
        "rubro": "Elegí el rubro.",
        "telefono": "Escribí un teléfono.",
        "email": "Escribí un correo electrónico.",
    }
    for campo, mensaje in obligatorios.items():
        if not getattr(limpio, campo):
            raise DatoInvalido(campo, mensaje)
    if not 7 <= len(limpio.dni) <= 8:
        raise DatoInvalido("dni", "El DNI tiene 7 u 8 números.")
    if len(limpio.nomenclatura_catastral) != 12:
        raise DatoInvalido(
            "nomenclatura_catastral",
            "La nomenclatura catastral tiene 12 números (está en la boleta de Contribución "
            "sobre Inmuebles).",
        )
    if not 10 <= len(solo_digitos(limpio.telefono)) <= 15:
        raise DatoInvalido("telefono", "Escribí el teléfono con la característica (10 números).")
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", limpio.email):
        raise DatoInvalido("email", "El correo electrónico no es válido.")
    return limpio


def domicilio(calle: str, numero: str) -> str:
    return " ".join(x for x in (calle, numero) if x).strip()


def nombre_comercio(razon_social: str, nombre_fantasia: str) -> str:
    return nombre_fantasia or razon_social


# --- Archivos ----------------------------------------------------------------------------------


def tipo_por_contenido(contenido: bytes) -> str | None:
    """Tipo real del archivo según sus primeros bytes (no se confía en la extensión)."""
    if contenido.startswith(b"%PDF-"):
        return "application/pdf"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    return None


def nombre_archivo(nombre: str) -> str:
    return re.sub(r"[^\w.\- ]", "_", (nombre or "").strip())[:150] or "archivo"


# --- Habilitación ------------------------------------------------------------------------------


class EstadoHabilitacion(StrEnum):
    PROVISORIA = "PROVISORIA"  # permite trabajar mientras se completa el trámite
    CON_OBSERVACIONES = "CON_OBSERVACIONES"  # inspección no conforme, con plazo para subsanar
    DEFINITIVA = "DEFINITIVA"
    SIN_EFECTO = "SIN_EFECTO"  # dada de baja por el municipio


ETIQUETA_HABILITACION: dict[str, str] = {
    "PROVISORIA": "Provisoria",
    "CON_OBSERVACIONES": "Con observaciones",
    "DEFINITIVA": "Definitiva",
    "VENCIDA": "Vencida",
    "CADUCADA": "Caducada",
    "SIN_EFECTO": "Sin efecto",
}


@dataclass(frozen=True, slots=True)
class Parametros:
    """Los plazos y reglas del circuito (los de suite-tarjeta). Se editan en Configuración."""

    provisoria_dias: int
    permite_prorroga: bool
    prorroga_dias: int
    max_prorrogas: int
    al_vencer_caduca: bool
    inspeccion_obligatoria: bool
    dias_subsanar: int
    definitiva_vence: bool
    definitiva_vigencia_dias: int
    aviso_previo_dias: int


LIMITES: dict[str, tuple[int, int]] = {
    "provisoria_dias": (1, 365),
    "prorroga_dias": (1, 365),
    "max_prorrogas": (0, 10),
    "dias_subsanar": (1, 365),
    "definitiva_vigencia_dias": (0, 3650),
    "aviso_previo_dias": (0, 90),
}


def validar_parametros(p: Parametros) -> None:
    for campo, (minimo, maximo) in LIMITES.items():
        valor = getattr(p, campo)
        if not minimo <= valor <= maximo:
            raise HabilitacionInvalida(f"«{campo}» va de {minimo} a {maximo}.")
    if p.definitiva_vence and p.definitiva_vigencia_dias < 1:
        raise HabilitacionInvalida("Si la definitiva vence, indicá cuántos días dura.")


def vencida(vence: date | None, hoy: date) -> bool:
    return vence is not None and hoy > vence


def estado_efectivo(
    estado: EstadoHabilitacion, vence: date | None, hoy: date, p: Parametros
) -> str:
    """El estado que se muestra: una habilitación con el plazo pasado figura VENCIDA (o
    CADUCADA, si así lo dice la configuración) sin que nadie tenga que marcarla."""
    if estado is EstadoHabilitacion.SIN_EFECTO:
        return estado.value
    if vencida(vence, hoy):
        return "CADUCADA" if p.al_vencer_caduca else "VENCIDA"
    return estado.value


def vigente(estado: EstadoHabilitacion, vence: date | None, hoy: date, p: Parametros) -> bool:
    return estado_efectivo(estado, vence, hoy, p) in (
        "PROVISORIA",
        "CON_OBSERVACIONES",
        "DEFINITIVA",
    )


def vencimiento_provisoria(desde: date, p: Parametros) -> date:
    return desde + timedelta(days=p.provisoria_dias)


def puede_prorrogar(
    estado: EstadoHabilitacion, prorrogas_usadas: int, vence: date | None, hoy: date, p: Parametros
) -> str | None:
    """None si se puede prorrogar; si no, el motivo para mostrar."""
    if estado not in (EstadoHabilitacion.PROVISORIA, EstadoHabilitacion.CON_OBSERVACIONES):
        return "Solo se prorroga una habilitación provisoria."
    if not p.permite_prorroga:
        return "La configuración no permite prórrogas."
    if prorrogas_usadas >= p.max_prorrogas:
        return f"Ya se usaron las {p.max_prorrogas} prórroga(s) permitidas."
    if p.al_vencer_caduca and vencida(vence, hoy):
        return "La provisoria caducó: no se puede prorrogar."
    return None


def vencimiento_prorroga(vence: date | None, hoy: date, p: Parametros) -> date:
    """Se suma desde el vencimiento actual; si ya pasó, desde hoy (no nace vencida)."""
    base = vence if vence is not None and vence >= hoy else hoy
    return base + timedelta(days=p.prorroga_dias)


def fecha_limite_subsanar(desde: date, p: Parametros) -> date:
    return desde + timedelta(days=p.dias_subsanar)


def puede_definitiva(
    estado: EstadoHabilitacion,
    inspeccion_conforme: bool,
    vence: date | None,
    hoy: date,
    p: Parametros,
) -> str | None:
    if estado not in (EstadoHabilitacion.PROVISORIA, EstadoHabilitacion.CON_OBSERVACIONES):
        return "La definitiva se otorga sobre una habilitación provisoria."
    if p.al_vencer_caduca and vencida(vence, hoy):
        return "La provisoria caducó: hay que empezar un trámite nuevo."
    if p.inspeccion_obligatoria and not inspeccion_conforme:
        return "Falta una inspección conforme."
    return None


def vencimiento_definitiva(desde: date, p: Parametros) -> date | None:
    if not p.definitiva_vence:
        return None
    return desde + timedelta(days=p.definitiva_vigencia_dias)


class Alerta(StrEnum):
    VENCIDA = "VENCIDA"
    SUBSANAR_VENCIDO = "SUBSANAR_VENCIDO"
    POR_VENCER = "POR_VENCER"
    LISTA_DEFINITIVA = "LISTA_DEFINITIVA"
    INSPECCION_PENDIENTE = "INSPECCION_PENDIENTE"


ETIQUETA_ALERTA: dict[Alerta, str] = {
    Alerta.VENCIDA: "Venció sin resolver",
    Alerta.SUBSANAR_VENCIDO: "Pasó el plazo para subsanar",
    Alerta.POR_VENCER: "Por vencer",
    Alerta.LISTA_DEFINITIVA: "Lista para la definitiva",
    Alerta.INSPECCION_PENDIENTE: "Falta la inspección",
}


def alerta(
    estado: EstadoHabilitacion,
    vence: date | None,
    subsanar_hasta: date | None,
    inspeccion_conforme: bool,
    hoy: date,
    p: Parametros,
) -> Alerta | None:
    """Lo que hay que hacer con la habilitación (la bandeja abre por esto), en orden de urgencia."""
    if estado is EstadoHabilitacion.SIN_EFECTO:
        return None
    if vencida(vence, hoy):
        return Alerta.VENCIDA
    if estado is EstadoHabilitacion.DEFINITIVA:
        if vence is not None and vence <= hoy + timedelta(days=p.aviso_previo_dias):
            return Alerta.POR_VENCER
        return None
    if (
        estado is EstadoHabilitacion.CON_OBSERVACIONES
        and subsanar_hasta is not None
        and hoy > subsanar_hasta
    ):
        return Alerta.SUBSANAR_VENCIDO
    if vence is not None and vence <= hoy + timedelta(days=p.aviso_previo_dias):
        return Alerta.POR_VENCER
    if inspeccion_conforme or not p.inspeccion_obligatoria:
        return Alerta.LISTA_DEFINITIVA
    return Alerta.INSPECCION_PENDIENTE


# --- Códigos -----------------------------------------------------------------------------------

ALFABETO_CODIGO = (
    "ABCDEFGHJKLMNPQRSTVWXYZ23456789"  # sin I, O, U, 0 ni 1 (los mismos que suite-tarjeta)
)


def generar_codigo() -> str:
    """Código de verificación del certificado (va en el QR): HAB-XXXX-XXXX."""
    cuerpo = "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(8))
    return f"HAB-{cuerpo[:4]}-{cuerpo[4:]}"


def normalizar_codigo(codigo: str) -> str:
    """Acepta lo que tipea la persona: sin guiones, en minúsculas, con o sin «HAB»."""
    limpio = re.sub(r"[^A-Za-z0-9]", "", codigo or "").upper()
    if limpio.startswith("HAB") and len(limpio) == 11:
        limpio = limpio[3:]
    if len(limpio) == 8:
        return f"HAB-{limpio[:4]}-{limpio[4:]}"
    return (codigo or "").strip().upper()


def codigo_valido(codigo: str) -> bool:
    return bool(re.fullmatch(r"HAB-[A-HJ-NP-TV-Z2-9]{4}-[A-HJ-NP-TV-Z2-9]{4}", codigo))


# --- Decreto -----------------------------------------------------------------------------------

# Texto inicial: el de suite-tarjeta. Se cambia en Configuración; cada decreto guarda el texto tal
# como se registró (si después cambia la plantilla, los anteriores no cambian).
PLANTILLA_DECRETO = (
    "DECRETO N.º {numero}/{anio}\n\n"
    "Rivadavia, San Juan, {fecha}.\n\n"
    'VISTO la solicitud de habilitación comercial del establecimiento "{nombre}", '
    "rubro {rubro}, sito en {domicilio}, y CONSIDERANDO que se ha cumplido con el trámite y la "
    "inspección correspondientes,\n\n"
    "EL INTENDENTE MUNICIPAL DE RIVADAVIA DECRETA:\n"
    "Artículo 1.º: Otorgar la habilitación comercial definitiva al establecimiento mencionado.\n"
    "Artículo 2.º: Regístrese, comuníquese y archívese.\n\n"
    "____________________\n{firmante}"
)
CAMPOS_PLANTILLA = ("numero", "anio", "fecha", "nombre", "rubro", "domicilio", "firmante")


def validar_plantilla(texto: str) -> str:
    limpio = (texto or "").strip()
    if len(limpio) < 20:
        raise HabilitacionInvalida("La plantilla del decreto está vacía o es muy corta.")
    if len(limpio) > 10_000:
        raise HabilitacionInvalida("La plantilla del decreto es demasiado larga.")
    usados = set(re.findall(r"\{(\w+)\}", limpio))
    desconocidos = usados - set(CAMPOS_PLANTILLA)
    if desconocidos:
        raise HabilitacionInvalida(
            f"La plantilla usa campos que no existen: {', '.join(sorted(desconocidos))}. "
            f"Se pueden usar: {', '.join('{' + c + '}' for c in CAMPOS_PLANTILLA)}."
        )
    return limpio


def texto_decreto(plantilla: str, valores: dict[str, str]) -> str:
    """Reemplaza solo los campos conocidos (las llaves sueltas quedan como están)."""
    salida = plantilla
    for campo in CAMPOS_PLANTILLA:
        salida = salida.replace("{" + campo + "}", valores.get(campo, ""))
    return salida
