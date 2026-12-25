"""Padrón comercial: los comercios inscriptos y lo que se averiguó de cada uno.

No es el registro de contribuyentes de Rentas ni la adhesión a la tarjeta: son tres cosas
distintas. La inscripción es la clave y no se edita. El texto de búsqueda se guarda ya
normalizado, con el nombre de la calle sin abreviaturas.
"""

from __future__ import annotations

import re
import uuid

from municipal.modules.habilitaciones.domain.direcciones import analizar
from municipal.modules.habilitaciones.domain.reglas import HabilitacionInvalida
from municipal.modules.habilitaciones.domain.texto import normalizar

_NS_PADRON = uuid.UUID("6f9619ff-8b86-d011-b42d-00c04fc964ff")

# Campo → (etiqueta, largo máximo). Los que se pueden editar desde la ficha.
CAMPOS: dict[str, tuple[str, int]] = {
    "nombre_titular": ("Titular", 200),
    "razon_social": ("Razón social", 200),
    "cuit": ("CUIT", 13),
    "domicilio_declarado": ("Domicilio declarado", 300),
    "nombre_fantasia": ("Nombre de fantasía", 200),
    "rubro": ("Rubro", 120),
    "localidad": ("Localidad", 80),
    "domicilio_encontrado": ("Domicilio encontrado", 300),
    "telefono": ("Teléfono", 40),
    "instagram": ("Instagram", 300),
    "facebook": ("Facebook", 300),
    "web": ("Sitio web", 300),
    "whatsapp": ("WhatsApp", 40),
}
# Lo que no viene del padrón: al editarlo a mano, la procedencia pasa a ser el municipio.
INVESTIGADOS = frozenset(
    {
        "nombre_fantasia",
        "rubro",
        "telefono",
        "domicilio_encontrado",
        "instagram",
        "facebook",
        "web",
        "whatsapp",
    }
)
_LOCALIDADES = ("la bebida", "marquesado", "meglioli", "la presilla", "undiano", "rivadavia")
_ABREVIADAS = {
    "av": "avenida",
    "avda": "avenida",
    "cjon": "callejon",
    "gral": "general",
    "gob": "gobernador",
    "dr": "doctor",
    "sgto": "sargento",
    "sarg": "sargento",
    "pje": "pasaje",
}
_RELLENO = frozenset(
    (  # noqa: SIM905
        "de del la el los las y o s n sn esq esquina km lote mz manzana barrio cp p san juan "
        "province provincia argentina oeste este norte sur proyectada calle"
    ).split()
)
_CUIT = re.compile(r"^\d{11}$")


def id_de_inscripcion(inscripcion: str) -> uuid.UUID:
    return uuid.uuid5(_NS_PADRON, f"padron|{inscripcion}")


def limpiar_campos(datos: dict[str, str]) -> dict[str, str]:
    """Solo lo que vino: un campo que falta no se toca."""
    salida: dict[str, str] = {}
    for campo, valor in datos.items():
        if campo not in CAMPOS:
            raise HabilitacionInvalida("Ese dato no se puede cambiar.")
        etiqueta, maximo = CAMPOS[campo]
        texto = " ".join((valor or "").split())
        if len(texto) > maximo:
            raise HabilitacionInvalida(f"{etiqueta}: máximo {maximo} caracteres.")
        if campo == "cuit" and texto:
            texto = re.sub(r"\D", "", texto)
            if not _CUIT.match(texto):
                raise HabilitacionInvalida("El CUIT tiene 11 números.")
        salida[campo] = texto
    return salida


def validar_punto(lat: float | None, lon: float | None) -> None:
    if (lat is None) != (lon is None):
        raise HabilitacionInvalida("La ubicación necesita latitud y longitud.")
    if lat is not None and lon is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HabilitacionInvalida("La ubicación no es válida.")


def _palabras_calle(domicilio: str) -> set[str]:
    """Palabras que identifican la calle: sin números, localidades ni palabras de relleno."""
    texto = normalizar(domicilio)
    for localidad in _LOCALIDADES:
        texto = texto.replace(localidad, " ")
    utiles = [t for t in texto.split() if not t.isdigit() and t not in _RELLENO]
    palabras = [_ABREVIADAS.get(t, t) for t in utiles]
    return {t for t in palabras if len(t) > 2 and t not in _RELLENO}


def _altura(domicilio: str) -> str | None:
    """Número de puerta. No confunde un código postal de San Juan (5xxx) con la altura."""
    texto = re.sub(r"\bcp\s*\d+", " ", normalizar(domicilio))
    texto = re.sub(r"\bj?5\d{3}\b", " ", texto)
    encontrado = re.search(r"\b\d{1,5}\b", texto)
    return encontrado.group() if encontrado else None


def domicilios_difieren(declarado: str, encontrado: str) -> bool:
    """¿Apuntan a lugares distintos? Compara calle y número, no el texto (que siempre difiere)."""
    if not declarado or not encontrado:
        return False
    a, b = _altura(declarado), _altura(encontrado)
    mismo_numero = a is None or b is None or a == b
    return not (_palabras_calle(declarado) & _palabras_calle(encontrado) and mismo_numero)


def nombre_visible(fantasia: str, razon_social: str, titular: str) -> str:
    return fantasia or razon_social or titular or "(sin nombre)"


def texto_busqueda(partes: list[str], domicilio: str) -> str:
    palabras: list[str] = []
    for parte in (*partes, domicilio):
        palabras.extend(normalizar(parte or "").split())
    if domicilio:
        palabras.extend(analizar(domicilio).nombre_normalizado.split())
    return " ".join(dict.fromkeys(palabras))
