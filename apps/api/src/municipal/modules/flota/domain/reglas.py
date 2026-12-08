"""Reglas de Flota (mantenimiento de vehículos), traídas de suite-tarjeta.

El padrón de vehículos y máquinas del municipio:

- **Dominio único y normalizado**: `AB123CD` ≡ `ab 123 cd` ≡ `AB-123-CD`. Nunca se duplica: el alta
  y la importación **completan** la unidad que ya existe.
- **Procedencia por campo**: cada dato guarda de dónde salió (importación, póliza del seguro,
  carga manual) y con qué confianza. **Lo confirmado a mano no lo pisa nada**; una fuente externa
  solo completa vacíos.
- **No debe salir**: un documento **crítico** vencido (por defecto VTV y seguro) marca la unidad. El
  documento que manda por tipo es el de vencimiento más lejano.
- **QR**: código opaco de 10 símbolos al azar, no secuencial ni derivado. La dirección impresa no
  cambia nunca.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum


class FlotaInvalida(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class EstadoUnidad(StrEnum):
    BORRADOR = "BORRADOR"  # recién dada de alta o importada; falta confirmar
    ACTIVA = "ACTIVA"
    INOPERATIVA = "INOPERATIVA"
    BAJA = "BAJA"


ETIQUETA_ESTADO = {
    EstadoUnidad.BORRADOR: "Borrador",
    EstadoUnidad.ACTIVA: "Activa",
    EstadoUnidad.INOPERATIVA: "Inoperativa",
    EstadoUnidad.BAJA: "Baja",
}


class Criticidad(StrEnum):
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BAJA = "BAJA"


class TipoMedidor(StrEnum):
    ODOMETRO = "ODOMETRO"
    HOROMETRO = "HOROMETRO"
    CALENDARIO = "CALENDARIO"


class OrigenDato(StrEnum):
    # Los OCR_* vienen de suite-tarjeta (lectura de fotos). En 1908 la lectura automática de
    # fotos no está conectada: se conservan para los datos que se migren desde allá.
    OCR_PATENTE = "OCR_PATENTE"
    OCR_CEDULA = "OCR_CEDULA"
    OCR_TABLERO = "OCR_TABLERO"
    OCR_SEGURO = "OCR_SEGURO"
    OCR_VTV = "OCR_VTV"
    FUENTE_EXTERNA = "FUENTE_EXTERNA"
    IMPORTACION = "IMPORTACION"
    MANUAL = "MANUAL"


class TipoDocumento(StrEnum):
    VTV = "VTV"
    SEGURO = "SEGURO"
    CEDULA = "CEDULA"
    PATENTE_PROVINCIAL = "PATENTE_PROVINCIAL"
    PATENTE_MUNICIPAL = "PATENTE_MUNICIPAL"
    HABILITACION = "HABILITACION"


ETIQUETA_DOCUMENTO = {
    TipoDocumento.VTV: "VTV",
    TipoDocumento.SEGURO: "Seguro",
    TipoDocumento.CEDULA: "Cédula",
    TipoDocumento.PATENTE_PROVINCIAL: "Patente provincial",
    TipoDocumento.PATENTE_MUNICIPAL: "Patente municipal",
    TipoDocumento.HABILITACION: "Habilitación",
}

# Valores de fábrica de suite-tarjeta (parametría del grupo «Flota»): 30 días de aviso para cada
# documento; VTV y seguro son críticos. Se cambian en Flota → Configuración.
DIAS_AVISO_INICIAL = 30
CRITICOS_INICIALES = (TipoDocumento.VTV, TipoDocumento.SEGURO)


class EstadoDocumento(StrEnum):
    VIGENTE = "VIGENTE"
    POR_VENCER = "POR_VENCER"
    VENCIDO = "VENCIDO"
    SIN_FECHA = "SIN_FECHA"


class TipoEvidencia(StrEnum):
    PATENTE = "PATENTE"
    CEDULA = "CEDULA"
    TABLERO = "TABLERO"
    SEGURO = "SEGURO"
    VTV = "VTV"
    GENERAL = "GENERAL"
    DOCUMENTO = "DOCUMENTO"
    FALLA = "FALLA"


# Atributos de la unidad que tienen procedencia (los que se cargan o se corrigen).
CAMPOS_UNIDAD: tuple[str, ...] = (
    "dominio",
    "tipo",
    "marca",
    "modelo",
    "anio",
    "color",
    "nro_motor",
    "nro_chasis",
    "titular",
    "sede",
    "area_asignada",
    "criticidad",
    "tipo_medidor",
)


def campo_vacio(campo: str, valor: object) -> bool:
    if campo == "tipo":
        return valor == "OTRO"
    if campo in ("criticidad", "tipo_medidor"):
        return False  # siempre tienen un valor por defecto razonable
    return valor is None or valor == ""


# --- Dominio (patente) --------------------------------------------------------------------------

_FORMATOS = (
    re.compile(r"^[A-Z]{2}\d{3}[A-Z]{2}$"),  # Mercosur autos
    re.compile(r"^[A-Z]{3}\d{3}$"),  # viejo autos
    re.compile(r"^[A-Z]\d{3}[A-Z]{3}$"),  # Mercosur motos
    re.compile(r"^\d{3}[A-Z]{3}$"),  # viejo motos
)


def limpiar(texto: str) -> str:
    """Solo letras y números, en mayúsculas (sin validar el formato)."""
    return re.sub(r"[^A-Za-z0-9]", "", texto or "").upper()


def normalizar_dominio(texto: str | None) -> str | None:
    """Clave única del dominio, o None si no es una patente argentina válida."""
    if not texto:
        return None
    limpio = limpiar(texto)
    return limpio if any(f.match(limpio) for f in _FORMATOS) else None


def mostrar_dominio(dominio: str | None) -> str:
    """Formato legible: AB 123 CD / ABC 123."""
    if not dominio:
        return ""
    if re.match(r"^[A-Z]{2}\d{3}[A-Z]{2}$", dominio):
        return f"{dominio[:2]} {dominio[2:5]} {dominio[5:]}"
    if re.match(r"^[A-Z]{3}\d{3}$", dominio):
        return f"{dominio[:3]} {dominio[3:]}"
    return dominio


# --- Procedencia --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Procedencia:
    origen: OrigenDato
    confirmado: bool


def puede_escribir(actual: Procedencia | None, *, origen: OrigenDato, vacio: bool) -> bool:
    """¿Un dato de `origen` puede escribir este campo?

    - Lo confirmado a mano no se pisa NUNCA (ni por una fuente externa ni por una importación).
      Solo otra corrección manual lo cambia.
    - Una fuente externa (la póliza del seguro) solo COMPLETA campos vacíos.
    - Una importación puede mejorar un dato que no está confirmado. Confirmar el borrador confirma
      todos sus datos: en una unidad activa solo completan vacíos.
    """
    if origen is OrigenDato.MANUAL:
        return True
    if actual is not None and actual.confirmado:
        return False
    if origen is OrigenDato.FUENTE_EXTERNA:
        return vacio
    return True


# --- Vencimientos -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Documento:
    id: str
    tipo: TipoDocumento
    vencimiento: date | None


def estado_documento(vencimiento: date | None, *, hoy: date, dias_aviso: int) -> EstadoDocumento:
    if vencimiento is None:
        return EstadoDocumento.SIN_FECHA
    if vencimiento < hoy:
        return EstadoDocumento.VENCIDO
    if vencimiento <= hoy + timedelta(days=max(dias_aviso, 0)):
        return EstadoDocumento.POR_VENCER
    return EstadoDocumento.VIGENTE


def vigente_por_tipo(docs: Iterable[Documento]) -> dict[TipoDocumento, Documento]:
    """El documento que manda por tipo: el de vencimiento más lejano (una VTV renovada reemplaza
    a la anterior sin borrarla del legajo)."""
    mejor: dict[TipoDocumento, Documento] = {}
    for d in docs:
        actual = mejor.get(d.tipo)
        if actual is None or (d.vencimiento or date.min) > (actual.vencimiento or date.min):
            mejor[d.tipo] = d
    return mejor


def no_debe_salir(
    docs: Iterable[Documento], *, criticos: set[TipoDocumento], hoy: date
) -> list[TipoDocumento]:
    """Documentos CRÍTICOS vencidos. Si hay alguno, la unidad queda con la marca «no debe salir».
    Devuelve cuáles, para mostrar el porqué."""
    vencidos: list[TipoDocumento] = []
    for tipo, doc in vigente_por_tipo(docs).items():
        if tipo in criticos and doc.vencimiento is not None and doc.vencimiento < hoy:
            vencidos.append(tipo)
    return sorted(vencidos)


def semaforo(estados: Iterable[EstadoDocumento], *, no_sale: bool) -> str:
    """Resumen para el padrón: ROJO (no debe salir o algo vencido), AMARILLO (por vencer),
    VERDE (todo vigente), GRIS (sin documentación cargada)."""
    lista = list(estados)
    if no_sale or EstadoDocumento.VENCIDO in lista:
        return "ROJO"
    if EstadoDocumento.POR_VENCER in lista:
        return "AMARILLO"
    if EstadoDocumento.VIGENTE in lista:
        return "VERDE"
    return "GRIS"


@dataclass(frozen=True, slots=True)
class Resumen:
    semaforo: str
    no_debe_salir: list[TipoDocumento]
    estados: dict[TipoDocumento, EstadoDocumento]
    vigentes: set[str]  # ids de los documentos que mandan para su tipo


def resumir(
    docs: list[Documento], *, hoy: date, dias_aviso: dict[str, int], criticos: set[TipoDocumento]
) -> Resumen:
    vigentes = vigente_por_tipo(docs)
    estados = {
        t: estado_documento(
            d.vencimiento, hoy=hoy, dias_aviso=dias_aviso.get(t.value, DIAS_AVISO_INICIAL)
        )
        for t, d in vigentes.items()
    }
    bloqueo = no_debe_salir(docs, criticos=criticos, hoy=hoy)
    return Resumen(
        semaforo(estados.values(), no_sale=bool(bloqueo)),
        bloqueo,
        estados,
        {d.id for d in vigentes.values()},
    )


# --- Códigos ------------------------------------------------------------------------------------

# Sin caracteres que se confunden al leer (0/O, 1/I/L, U/V) ni vocales (no forma palabras).
_ALFABETO_QR = "23456789BCDFGHJKMNPQRSTWXYZ"
_CODIGO_QR = re.compile(rf"^[{_ALFABETO_QR}]{{10}}$")


def generar_codigo_qr() -> str:
    """Código opaco para la dirección del QR: 10 símbolos al azar (~47 bits). No es secuencial ni
    se deriva del dominio: no se puede adivinar el de otra unidad."""
    return "".join(secrets.choice(_ALFABETO_QR) for _ in range(10))


def codigo_qr_valido(codigo: str) -> bool:
    return bool(_CODIGO_QR.match(codigo or ""))


def prefijo_codigo(sigla_sede: str, sigla_tipo: str) -> str:
    """Las siglas salen de Flota → Configuración (sede: 3, tipo: 2)."""
    return f"FL-{sigla_sede}-{sigla_tipo}-"


def codigo_interno(prefijo: str, correlativo: int) -> str:
    """Código interno definitivo: FL-<SEDE>-<TIPO>-NNN (sede + tipo + correlativo)."""
    return f"{prefijo}{correlativo:03d}"


# --- Conversión de los datos de la unidad -------------------------------------------------------


def convertir(campo: str, valor: object) -> object:
    """Valor de un campo de la unidad con su tipo correcto (el tipo, la sede y el área se
    resuelven contra la configuración en la aplicación)."""
    texto = str(valor).strip() if valor is not None else ""
    if campo == "dominio":
        dom = normalizar_dominio(texto)
        if dom is None:
            raise FlotaInvalida(
                f"«{texto}» no es una patente válida (por ejemplo, AB123CD o ABC123)."
            )
        return dom
    if campo == "anio":
        if not texto:
            return None
        try:
            anio = int(float(texto))
        except ValueError as e:
            raise FlotaInvalida(f"Año inválido: «{texto}».") from e
        if not 1900 <= anio <= 2100:
            raise FlotaInvalida(f"Año fuera de rango: {anio}.")
        return anio
    if campo == "criticidad":
        return _enum(Criticidad, texto, "Criticidad")
    if campo == "tipo_medidor":
        return _enum(TipoMedidor, texto, "Medidor")
    if campo not in CAMPOS_UNIDAD:
        raise FlotaInvalida(f"Campo desconocido: {campo}.")
    return texto[:120]


def _enum(cls: type[StrEnum], texto: str, nombre: str) -> StrEnum:
    clave = texto.strip().upper().replace(" ", "_")
    try:
        return cls(clave)
    except ValueError as e:
        validos = ", ".join(v.value for v in cls)
        raise FlotaInvalida(f"{nombre}: «{texto}» no es válido ({validos}).") from e


def telefono_chofer(nombre: str, telefono: str) -> tuple[str, str]:
    tel = "".join(c for c in telefono if c.isdigit())
    if not nombre.strip() or len(tel) < 8:
        raise FlotaInvalida("Nombre y teléfono (con característica) son obligatorios.")
    return nombre.strip()[:120], tel[:20]


# --- Pedidos de mantenimiento -------------------------------------------------------------------


class EstadoPedido(StrEnum):
    NUEVA = "NUEVA"
    VISTA = "VISTA"
    RESUELTA = "RESUELTA"
    DESCARTADA = "DESCARTADA"


class OrigenPedido(StrEnum):
    WHATSAPP = "WHATSAPP"  # solo en datos migrados de suite-tarjeta
    CHECKLIST = "CHECKLIST"  # solo en datos migrados de suite-tarjeta
    WEB = "WEB"


class Prioridad(StrEnum):
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BAJA = "BAJA"


def prioridad_sugerida(criticidad: str) -> Prioridad:
    """La prioridad arranca con la criticidad de la unidad (una ambulancia pesa más que un auto
    de oficina). Flota la ajusta desde la bandeja."""
    return Prioridad(criticidad)


def numero_pedido(correlativo: int) -> str:
    return f"S-{correlativo:06d}"


# --- Fotos y archivos ---------------------------------------------------------------------------


def tipo_por_contenido(contenido: bytes) -> str | None:
    """Tipo real según los primeros bytes (no se confía en lo que declara el navegador)."""
    if contenido.startswith(b"%PDF-"):
        return "application/pdf"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP":
        return "image/webp"
    return None


def validar_archivo(contenido: bytes, tamano_maximo: int) -> str:
    """Devuelve el tipo real. Acepta JPG, PNG, WebP o PDF hasta el tamaño máximo."""
    if not contenido:
        raise FlotaInvalida("El archivo está vacío.")
    if len(contenido) > tamano_maximo:
        raise FlotaInvalida(f"El archivo supera {tamano_maximo // (1024 * 1024)} MB.")
    tipo = tipo_por_contenido(contenido)
    if tipo is None:
        raise FlotaInvalida("Solo se aceptan fotos JPG, PNG o WebP, o un PDF.")
    return tipo
