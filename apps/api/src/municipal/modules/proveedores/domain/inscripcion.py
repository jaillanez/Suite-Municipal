"""Inscripción de un proveedor en el registro del municipio.

Sin la inscripción vigente (estado INSCRIPTO) un proveedor no puede venderle al municipio ni ser
invitado a cotizar. El proveedor no tiene cuenta: presenta un formulario público y sigue el trámite
con un enlace personal que le llega por correo.

Los estados y sus pasos son una PROPUESTA de esta etapa (no hay normativa cargada todavía). Los
papeles y los rubros no están acá: se configuran desde la aplicación.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from municipal.modules.proveedores.domain.cuit import CuitInvalido, normalizar_cuit


class EstadoInscripcion(StrEnum):
    PRESENTADA = "presentada"  # la presentó el proveedor; espera revisión
    OBSERVADA = "observada"  # el municipio pidió correcciones; el proveedor corrige con su enlace
    INSCRIPTO = "inscripto"  # puede venderle al municipio y ser invitado
    RECHAZADA = "rechazada"  # no se inscribe; puede volver a presentarse
    SUSPENDIDO = "suspendido"  # estaba inscripto y se le suspendió


ETIQUETAS_ESTADO: dict[EstadoInscripcion, str] = {
    EstadoInscripcion.PRESENTADA: "Presentada, en revisión",
    EstadoInscripcion.OBSERVADA: "Observada, debe corregir",
    EstadoInscripcion.INSCRIPTO: "Inscripto",
    EstadoInscripcion.RECHAZADA: "Rechazada",
    EstadoInscripcion.SUSPENDIDO: "Suspendido",
}

# Pasos que puede dar el personal del municipio desde la bandeja de revisión.
_TRANSICIONES_REVISION: dict[EstadoInscripcion, frozenset[EstadoInscripcion]] = {
    EstadoInscripcion.PRESENTADA: frozenset(
        {EstadoInscripcion.OBSERVADA, EstadoInscripcion.INSCRIPTO, EstadoInscripcion.RECHAZADA}
    ),
    EstadoInscripcion.OBSERVADA: frozenset({EstadoInscripcion.RECHAZADA}),
    EstadoInscripcion.INSCRIPTO: frozenset({EstadoInscripcion.SUSPENDIDO}),
    EstadoInscripcion.SUSPENDIDO: frozenset({EstadoInscripcion.INSCRIPTO}),
    EstadoInscripcion.RECHAZADA: frozenset(),
}

# Estos pasos necesitan un motivo, que se le muestra al proveedor.
REQUIEREN_MOTIVO: frozenset[EstadoInscripcion] = frozenset(
    {EstadoInscripcion.OBSERVADA, EstadoInscripcion.RECHAZADA, EstadoInscripcion.SUSPENDIDO}
)

# Estados en los que el proveedor puede corregir y volver a presentar con su enlace.
EDITABLE_POR_PROVEEDOR: frozenset[EstadoInscripcion] = frozenset({EstadoInscripcion.OBSERVADA})

# Estados en los que un CUIT puede presentar una inscripción nueva desde el formulario público.
ADMITE_NUEVA_PRESENTACION: frozenset[EstadoInscripcion] = frozenset({EstadoInscripcion.RECHAZADA})


class TransicionInvalida(ValueError):
    pass


class DatosInvalidos(ValueError):
    """Un dato del formulario no es válido. `campo` indica cuál."""

    def __init__(self, campo: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.campo = campo


def pasos_posibles(desde: EstadoInscripcion) -> frozenset[EstadoInscripcion]:
    return _TRANSICIONES_REVISION[desde]


def validar_paso(desde: EstadoInscripcion, hacia: EstadoInscripcion, motivo: str) -> str:
    """Valida un paso de revisión y devuelve el motivo limpio."""
    if hacia not in _TRANSICIONES_REVISION[desde]:
        raise TransicionInvalida(
            f"No se puede pasar de «{ETIQUETAS_ESTADO[desde]}» a «{ETIQUETAS_ESTADO[hacia]}»."
        )
    limpio = motivo.strip()
    if hacia in REQUIEREN_MOTIVO and len(limpio) < 5:
        raise DatosInvalidos("motivo", "Escribí el motivo: el proveedor lo va a leer.")
    if len(limpio) > 1000:
        raise DatosInvalidos("motivo", "El motivo no puede superar 1000 caracteres.")
    return limpio


class CondicionIva(StrEnum):
    """Condiciones frente al IVA de ARCA que puede tener un proveedor."""

    RESPONSABLE_INSCRIPTO = "responsable_inscripto"
    MONOTRIBUTO = "monotributo"
    EXENTO = "exento"
    NO_ALCANZADO = "no_alcanzado"


ETIQUETAS_IVA: dict[CondicionIva, str] = {
    CondicionIva.RESPONSABLE_INSCRIPTO: "IVA Responsable Inscripto",
    CondicionIva.MONOTRIBUTO: "Responsable Monotributo",
    CondicionIva.EXENTO: "IVA Exento",
    CondicionIva.NO_ALCANZADO: "IVA no alcanzado",
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_TELEFONO_RE = re.compile(r"^[0-9+()\- ]{6,30}$")
_CP_RE = re.compile(r"^[A-Za-z0-9]{4,8}$")


@dataclass(frozen=True, slots=True)
class DatosProveedor:
    cuit: str
    razon_social: str
    nombre_fantasia: str
    domicilio_fiscal: str
    localidad: str
    provincia: str
    codigo_postal: str
    telefono: str
    email: str
    condicion_iva: CondicionIva
    ingresos_brutos: str


def _texto(campo: str, etiqueta: str, valor: str, minimo: int, maximo: int) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) < minimo:
        raise DatosInvalidos(campo, f"{etiqueta}: completá este dato.")
    if len(limpio) > maximo:
        raise DatosInvalidos(campo, f"{etiqueta}: no puede superar {maximo} caracteres.")
    return limpio


def validar_datos(
    *,
    cuit: str,
    razon_social: str,
    nombre_fantasia: str,
    domicilio_fiscal: str,
    localidad: str,
    provincia: str,
    codigo_postal: str,
    telefono: str,
    email: str,
    condicion_iva: str,
    ingresos_brutos: str,
) -> DatosProveedor:
    try:
        cuit_ok = normalizar_cuit(cuit)
    except CuitInvalido as exc:
        raise DatosInvalidos("cuit", str(exc)) from exc
    try:
        iva = CondicionIva(condicion_iva)
    except ValueError as exc:
        raise DatosInvalidos("condicion_iva", "Elegí la condición frente al IVA.") from exc
    correo = email.strip().lower()
    if not _EMAIL_RE.match(correo) or len(correo) > 200:
        raise DatosInvalidos("email", "El correo no es válido.")
    tel = " ".join(telefono.split())
    if not _TELEFONO_RE.match(tel):
        raise DatosInvalidos("telefono", "El teléfono no es válido: usá solo números y guiones.")
    cp = codigo_postal.strip()
    if not _CP_RE.match(cp):
        raise DatosInvalidos("codigo_postal", "El código postal no es válido.")
    return DatosProveedor(
        cuit=cuit_ok,
        razon_social=_texto("razon_social", "Razón social o nombre", razon_social, 3, 200),
        nombre_fantasia=" ".join(nombre_fantasia.split())[:200],
        domicilio_fiscal=_texto("domicilio_fiscal", "Domicilio fiscal", domicilio_fiscal, 5, 200),
        localidad=_texto("localidad", "Localidad", localidad, 2, 100),
        provincia=_texto("provincia", "Provincia", provincia, 2, 60),
        codigo_postal=cp.upper(),
        telefono=tel,
        email=correo,
        condicion_iva=iva,
        ingresos_brutos=_texto(
            "ingresos_brutos", "Número de Ingresos Brutos", ingresos_brutos, 3, 30
        ),
    )


# --- Archivos adjuntos -----------------------------------------------------------------------

TIPOS_ARCHIVO: dict[str, str] = {
    "application/pdf": "PDF",
    "image/jpeg": "JPG",
    "image/png": "PNG",
}


def tipo_por_contenido(contenido: bytes) -> str | None:
    """Tipo real del archivo según sus primeros bytes (no se confía en la extensión)."""
    if contenido.startswith(b"%PDF-"):
        return "application/pdf"
    if contenido.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contenido.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


@dataclass(frozen=True, slots=True)
class Adjunto:
    documento_id: str
    nombre_archivo: str
    tipo: str
    contenido: bytes
    vencimiento: date | None


def validar_adjunto(
    *,
    documento_id: str,
    nombre_documento: str,
    exige_vencimiento: bool,
    nombre_archivo: str,
    contenido: bytes,
    vencimiento: date | None,
    hoy: date,
    tamano_maximo: int,
) -> Adjunto:
    campo = f"documento:{documento_id}"
    if not contenido:
        raise DatosInvalidos(campo, f"{nombre_documento}: el archivo está vacío.")
    if len(contenido) > tamano_maximo:
        mb = tamano_maximo // (1024 * 1024)
        raise DatosInvalidos(campo, f"{nombre_documento}: el archivo supera {mb} MB.")
    tipo = tipo_por_contenido(contenido)
    if tipo is None:
        raise DatosInvalidos(campo, f"{nombre_documento}: solo se aceptan archivos PDF, JPG o PNG.")
    if exige_vencimiento:
        if vencimiento is None:
            raise DatosInvalidos(campo, f"{nombre_documento}: indicá la fecha de vencimiento.")
        if vencimiento < hoy:
            raise DatosInvalidos(campo, f"{nombre_documento}: el documento está vencido.")
    nombre = re.sub(r"[^\w.\- ]", "_", nombre_archivo.strip())[:150] or "archivo"
    return Adjunto(
        documento_id, nombre, tipo, contenido, vencimiento if exige_vencimiento else None
    )
