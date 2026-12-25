"""Normalización de direcciones. Python puro, sin base ni red.

El domicilio en San Juan tiene una particularidad: **las calles se parten por cardinal**.
"Cabot 2556 (Oeste)" y "Cabot 2556 (Este)" son lugares distintos, a kilómetros. El cardinal
viaja como campo propio, nunca pegado al nombre de la calle.

Estas funciones convierten un domicilio escrito a mano en sus piezas estructuradas (nombre de
calle, tipo de vía, cardinal, número de puerta, resto). La búsqueda contra el callejero canónico
vive en `application/callejero.py`; esto es solo el análisis de texto, determinístico y con casos de
prueba (ver tests/unit/test_direcciones.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from municipal.modules.habilitaciones.domain.texto import normalizar

# --------------------------------------------------------------------------- constantes

# Valores canónicos (strings, no Enum: el dominio no arrastra dependencias y esto se serializa).
ESTE = "ESTE"
OESTE = "OESTE"
NORTE = "NORTE"
SUR = "SUR"
SIN = "SIN"  # sin cardinal

CALLE = "CALLE"
AVENIDA = "AVENIDA"
PASAJE = "PASAJE"
RUTA = "RUTA"
CALLEJON = "CALLEJON"
OTRO = "OTRO"

# Abreviaturas → forma expandida. Declaradas acá, no dispersas por el código.
ABREVIATURAS: dict[str, str] = {
    "av": "avenida",
    "avda": "avenida",
    "avd": "avenida",
    "ave": "avenida",
    "cmte": "comandante",
    "cte": "comandante",
    "gral": "general",
    "grl": "general",
    "lib": "libertador",
    "gob": "gobernador",
    "dr": "doctor",
    "dra": "doctora",
    "sta": "santa",
    "sto": "santo",
    "sn": "san",
    "pje": "pasaje",
    "psje": "pasaje",
    "bo": "barrio",
    "bº": "barrio",
    "pte": "presidente",
    "cnel": "coronel",
    "crnl": "coronel",
    "sgto": "sargento",
    "sarg": "sargento",
    "ing": "ingeniero",
    "prof": "profesor",
    "mons": "monsenor",
    "cap": "capitan",
    "tte": "teniente",
    "vte": "vicente",
    "flia": "familia",
    "cjon": "callejon",
}

# Tipo de vía por primera palabra (tras expandir abreviaturas).
_TIPO_VIA: dict[str, str] = {
    "avenida": AVENIDA,
    "pasaje": PASAJE,
    "ruta": RUTA,
    "callejon": CALLEJON,
    "calle": CALLE,
}

_MESES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "setiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

# Palabras que no son parte del nombre de la calle (para comparar). Se conservan "san"/"juan":
# hay calles reales (San Martín, San Juan) y sacarlas confundiría nombres distintos.
_STOP = frozenset({"de", "del", "la", "el", "los", "las", "y", "provincia", "argentina"})

# Ruido que las direcciones de Google/relevamiento traen pegado (localidad, provincia, país). Se
# quita para que "Roza 806, J5400, Rivadavia, San Juan, Argentina" empareje con la calle "Roza".
# Incluye los marcadores de segmento como red de seguridad: si la segmentación no cortó (p. ej.
# el marcador venía pegado sin espacio), igual se descartan como tokens sueltos.
_RUIDO = frozenset(
    {
        "rivadavia",
        "marquesado",  # localidad de Rivadavia (aparece sola, sin calle)
        # "meglioli" NO va acá: es una calle real ("Meglioli Sur 713"); listarla borraba 26
        # direcciones reales. Regla: _RUIDO nunca debe contener nombres de calles.
        "undiano",
        "presilla",
        "bebida",  # "La Bebida": localidad de Rivadavia (aparece sola, sin calle)
        "province",
        "barrio",
        "cp",
        "codigo",
        "postal",
        "provincia",
        "argentina",
        "departamento",
        "depto",
        "dpto",
        "localidad",
    }
)
_RE_JCODE = re.compile(r"\bj?5\d{3}\b")  # códigos postales J5400 / 5400

# Marcadores que en una dirección de Google separan la calle del resto (barrio, código postal,
# localidad, provincia, país). La calle es lo que va ANTES del primer marcador. Segmentar por acá
# —no solo por coma— evita que "San Martín 3308 O Barrio X Avenida San Martín CP 5400" (una
# dirección completa sin comas) termine como una sola "calle" con el nombre repetido y basura.
_RE_MARCADOR = re.compile(
    r"\b(barrio|b[º°]|c\.?p\.?|codigo\s+postal|provincia|departamento|depto|dpto|argentina)\b",
    re.IGNORECASE,
)


def _segmento_calle(texto: str) -> str:
    """El primer segmento —la calle— de una dirección: antes de la primera coma y del primer
    marcador (barrio/CP/provincia/…). Si cortar dejaría el segmento vacío, se conserva el texto."""
    trozo = texto.split(",")[0]
    m = _RE_MARCADOR.search(trozo)
    if m and trozo[: m.start()].strip():
        trozo = trozo[: m.start()]
    return trozo


def _colapsar_repetido(nombre: str) -> str:
    """Colapsa un nombre repetido entero ("san martin san martin" → "san martin"). Señal de que
    la segmentación no atrapó todo: la dirección traía la calle escrita dos veces."""
    toks = nombre.split()
    n = len(toks)
    if n >= 2 and n % 2 == 0 and toks[: n // 2] == toks[n // 2 :]:
        return " ".join(toks[: n // 2])
    return nombre


def _quitar_ruido(texto_normalizado: str) -> str:
    sin_cp = _RE_JCODE.sub(" ", texto_normalizado)
    return " ".join(t for t in sin_cp.split() if t not in _RUIDO)


# --------------------------------------------------------------------------- cardinal

# Formas parentizadas o punteadas de un cardinal de una letra: "(o)", "(o.)", "o.".
_CARD_LETRA = {"o": OESTE, "e": ESTE, "n": NORTE, "s": SUR}
_CARD_PALABRA = {
    "oeste": OESTE,
    "este": ESTE,
    "norte": NORTE,
    "sur": SUR,
    "nte": NORTE,  # abreviaturas usuales en el relevamiento (Google) de San Juan
    "sud": SUR,
}

# "(oeste)", "( o )", "(o.)", etc. — cualquier cardinal entre paréntesis.
_RE_CARD_PAREN = re.compile(r"\(\s*(oeste|este|norte|sur|o|e|n|s)\s*\.?\s*\)", re.IGNORECASE)
# Palabra cardinal suelta: "oeste", "este", "norte", "sur" y las abreviaturas "nte"/"sud".
_RE_CARD_PALABRA = re.compile(r"\b(oeste|este|norte|sur|nte|sud)\b", re.IGNORECASE)
# Letra cardinal con punto AL FINAL: "… O.", "… S." — anclada al final para no confundir
# "S. Martín" (abreviatura de San) con Sur. El cardinal suele ir al cierre del domicilio.
_RE_CARD_LETRA_PUNTO = re.compile(r"\b([oens])\.\s*$")
# Letra cardinal suelta (sin punto) justo DESPUÉS del número de puerta: "… 3308 O …" → Oeste.
# El punto se excluye a propósito: "S. Martín" (San) no es Sur. Tras un número, la letra suelta
# es casi siempre el cardinal (así lo escribe el relevamiento).
_RE_CARD_LETRA_POSNUM = re.compile(r"(?<=\d)\s+([oens])\b(?!\s*\.)")
# Letra cardinal suelta AL FINAL del segmento: "hipolito irigoyen S", "lib general san martin N".
_RE_CARD_LETRA_FIN = re.compile(r"\s([oens])\s*$")

_TILDES = str.maketrans("áéíóúü", "aeiouu")


def extraer_cardinal(texto: str) -> tuple[str, str]:
    """Devuelve (cardinal, texto_sin_cardinal). El cardinal viaja aparte del nombre.

    Reconoce ``(Oeste)``, ``(O)``, ``Oeste``, ``Nte``, ``O.``, una letra suelta tras el número
    (``3308 O``) y una letra suelta al final (``… San Martín N``). El punto se excluye para no
    confundir ``S. Martín`` (San) con Sur; una letra suelta al principio tampoco cuenta."""
    t = texto.lower().translate(_TILDES)

    m = _RE_CARD_PAREN.search(t)
    if m:
        token = m.group(1)
        card = _CARD_PALABRA.get(token) or _CARD_LETRA[token]
        return card, (t[: m.start()] + " " + t[m.end() :])

    m = _RE_CARD_PALABRA.search(t)
    if m:
        card = _CARD_PALABRA[m.group(1).lower()]
        return card, (t[: m.start()] + " " + t[m.end() :])

    m = _RE_CARD_LETRA_PUNTO.search(t)
    if m:
        card = _CARD_LETRA[m.group(1)]
        return card, (t[: m.start()] + " " + t[m.end() :])

    m = _RE_CARD_LETRA_POSNUM.search(t)
    if m:
        card = _CARD_LETRA[m.group(1)]
        return card, (t[: m.start(1)] + " " + t[m.end(1) :])

    m = _RE_CARD_LETRA_FIN.search(t)
    if m:
        card = _CARD_LETRA[m.group(1)]
        return card, (t[: m.start(1)] + " " + t[m.end(1) :])

    return SIN, t


# --------------------------------------------------------------------------- número de puerta

_RE_CP = re.compile(r"\bcp\s*:?\s*\d+", re.IGNORECASE)
_RE_CP_J = re.compile(r"\bj5\d{3}\b", re.IGNORECASE)  # J5407; "CP 5407" lo cubre _RE_CP
# Número que es parte del NOMBRE, no altura: "25 de mayo", "9 de julio".
_RE_FECHA = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(_MESES) + r")\b", re.IGNORECASE)
# Número que es parte de una RUTA: "ruta 40", "ruta nacional 20", "rp 12", "rn 40".
_RE_RUTA = re.compile(r"\b(ruta|rp|rn)\b(?:\s+(?:nacional|provincial))?\s+(\d{1,4})", re.IGNORECASE)
# Kilómetro: "km 5", "km. 12" — el número es un mojón, no una altura de puerta.
_RE_KM = re.compile(r"\bkm\.?\s*(\d{1,4})", re.IGNORECASE)
# Marcador de número de puerta: "Nº", "N°", "Nro", "Nro.", "Número". NO es la calle ni el cardinal
# Norte (que es la letra "n" SOLA, sin º/ro/umero detrás). El entero que le sigue es la altura, y
# tiene prioridad: desambigua frente a "CASA-11"/"MZA-6" que a veces vienen después. Sin esto,
# "Meglioli Nº 525" quedaba como calle "meglioli n" y una sola calle se partía en varios grupos.
_RE_NUM_MARCADO = re.compile(r"\bn(?:[º°]|ro|umero)\.?\s*(\d{1,5})\b", re.IGNORECASE)
_RE_NUM_MARCADOR = re.compile(r"\bn(?:[º°]|ro|umero)(?=[\s.\d]|$)", re.IGNORECASE)


def extraer_numero(texto: str) -> tuple[str | None, str]:
    """Devuelve (numero_de_puerta | None, texto_sin_numero).

    Protege números que son parte del nombre ("25 de Mayo", "9 de Julio", "Ruta 40") y códigos
    postales (5xxx / J5xxx). El número de puerta es el último entero suelto que queda."""
    t = texto.lower().translate(_TILDES)

    # Número marcado explícitamente ("Nº 525", "N° 1637", "Nro 806"): tiene prioridad sobre el
    # "último entero suelto" (así "Meglioli Nº 1637 ... CASA-11" toma 1637, no 11) y el marcador
    # se descarta para que no ensucie el nombre de la calle.
    marcado = _RE_NUM_MARCADO.search(t)
    if marcado:
        resto = _RE_NUM_MARCADO.sub(" ", texto, count=1)
        return marcado.group(1), _RE_NUM_MARCADOR.sub(" ", resto)

    protegidos: list[str] = []
    protegidos += [m.group(1) for m in _RE_FECHA.finditer(t)]
    protegidos += [m.group(2) for m in _RE_RUTA.finditer(t)]
    protegidos += [m.group(1) for m in _RE_KM.finditer(t)]

    # Sacar CP para que no compitan como altura, pero SIN borrar los protegidos del texto.
    limpio = _RE_CP.sub(" ", t)
    limpio = _RE_CP_J.sub(" ", limpio)

    numeros = re.findall(r"\b(\d{1,5})\b", limpio)
    # Descontar una aparición por cada número protegido.
    for p in protegidos:
        if p in numeros:
            numeros.remove(p)
    # Aun sin altura, sacar un marcador suelto ("Nº" sin número) para no ensuciar el nombre.
    if not numeros:
        return None, _RE_NUM_MARCADOR.sub(" ", texto)
    numero = numeros[-1]  # la altura suele ir al final
    # Quitar del texto original SOLO la última aparición de ese número, y el marcador si quedó.
    resto = re.sub(r"\b" + re.escape(numero) + r"\b", " ", texto, count=1)
    return numero, _RE_NUM_MARCADOR.sub(" ", resto)


# --------------------------------------------------------------------------- abreviaturas / tipo


def expandir_abreviaturas(texto: str) -> str:
    """Expande abreviaturas token a token, desde la tabla declarada."""
    salida = [ABREVIATURAS.get(tok, tok) for tok in normalizar(texto).split()]
    return " ".join(salida)


def detectar_tipo_via(nombre_normalizado: str) -> tuple[str, str]:
    """Devuelve (tipo_via, nombre_sin_tipo). El tipo se conserva aparte, no se pierde.

    "avenida comandante cabot" → (AVENIDA, "comandante cabot"). Si no hay tipo explícito, CALLE."""
    tokens = nombre_normalizado.split()
    if tokens and tokens[0] in _TIPO_VIA:
        return _TIPO_VIA[tokens[0]], " ".join(tokens[1:]).strip()
    return CALLE, nombre_normalizado


def nombre_para_comparar(nombre_normalizado: str) -> str:
    """Nombre sin stopwords, para emparejar variantes ("libertador general san martin")."""
    return " ".join(t for t in nombre_normalizado.split() if t not in _STOP).strip()


def clave_calle(nombre_normalizado: str, cardinal: str) -> str:
    """Clave natural de una calle: nombre normalizado + cardinal. Base del id idempotente."""
    return f"{nombre_normalizado.strip()}|{cardinal}"


def similitud(a: str, b: str) -> float:
    """Similitud 0..1 por distancia de edición (difflib, stdlib). Umbral alto para auto-aceptar."""
    return SequenceMatcher(None, a, b).ratio()


# --------------------------------------------------------------------------- análisis completo


@dataclass(frozen=True, slots=True)
class DireccionCruda:
    """Piezas de una dirección escrita a mano, antes de buscarla en el callejero canónico."""

    nombre_calle: str  # sin tipo/cardinal/número Y sin stopwords (para tokens/similitud)
    nombre_normalizado: str  # sin tipo/cardinal/número, con stopwords (clave canónica de matching)
    tipo_via: str  # guardado aparte, no se pierde
    cardinal: str
    numero: str | None
    resto: str  # piso, depto, referencias (heurística mínima en Fase A)
    texto_original: str
    tokens: frozenset[str] = field(default_factory=frozenset)


def analizar(texto: str) -> DireccionCruda:
    """Descompone un domicilio en sus piezas. Determinístico, nunca lanza excepción.

    La clave de matching (`nombre_normalizado`) es SIN el tipo de vía: la gente escribe
    "Cabot" y "Avenida Cabot" para la misma calle, así que el tipo se guarda aparte."""
    original = texto or ""
    # La calle es el PRIMER segmento: antes de la primera coma y del primer marcador de
    # localidad/barrio/CP (las direcciones de Google los traen pegados, a veces sin comas).
    trabajo = _segmento_calle(original)
    cardinal, sin_card = extraer_cardinal(trabajo)
    numero, sin_num = extraer_numero(sin_card)
    expandido = _quitar_ruido(expandir_abreviaturas(sin_num))
    tipo_via, sin_tipo = detectar_tipo_via(expandido)
    sin_tipo = _colapsar_repetido(sin_tipo.strip())
    comparable = nombre_para_comparar(sin_tipo)
    return DireccionCruda(
        nombre_calle=comparable,
        nombre_normalizado=sin_tipo.strip(),
        tipo_via=tipo_via,
        cardinal=cardinal,
        numero=numero,
        resto="",
        texto_original=original,
        tokens=frozenset(t for t in comparable.split() if len(t) > 2),
    )
