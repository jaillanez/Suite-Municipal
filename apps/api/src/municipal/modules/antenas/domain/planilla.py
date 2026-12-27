"""La planilla de torres que baja el sistema de la empresa que inspecciona.

Trae una fila por estructura: el titular, dónde está y, cuando lo saben, el tipo y la altura. Lo que
viene vacío queda vacío, para completarlo en 1908. No importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from municipal.modules.antenas.domain.reglas import AntenaInvalida, Tipo, validar_cuit

MAXIMO_FILAS = 2000
_FECHA = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_CEROS = re.compile(r"(?<=\d)\.0+$")
_NECESARIAS = ("cuit", "titular", "calle", "enb")
_TIPOS = (
    ("monoposte", Tipo.MONOPOSTE),
    ("mastil", Tipo.MASTIL),
    ("torre", Tipo.TORRE),
    ("pedestal", Tipo.VINCULO),
    ("vinculo", Tipo.VINCULO),
)


@dataclass(slots=True)
class Fila:
    renglon: int
    cuit: str
    titular: str
    codigo: str
    domicilio: str
    tipo: Tipo | None
    altura: Decimal | None
    latitud: Decimal | None
    longitud: Decimal | None
    alta: date | None
    problemas: list[str] = field(default_factory=list)


def _clave(titulo: str) -> str:
    plano = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    return " ".join(plano.split())


def _numero(texto: str) -> Decimal | None:
    try:
        n = Decimal(texto.strip().replace(",", "."))
    except InvalidOperation:
        return None
    return n if n.is_finite() else None


def _fecha(texto: str) -> date | None:
    m = _FECHA.match(texto.strip())
    if m is None:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def leer_torres(filas: Sequence[Sequence[str]]) -> list[Fila]:
    if not filas:
        raise AntenaInvalida("La planilla está vacía.")
    titulos = [_clave(t) for t in filas[0]]
    if any(t not in titulos for t in _NECESARIAS):
        raise AntenaInvalida(
            "No es la planilla de torres: faltan las columnas CUIT, Titular, Calle o eNB."
        )
    if len(filas) - 1 > MAXIMO_FILAS:
        raise AntenaInvalida(f"La planilla tiene más de {MAXIMO_FILAS} renglones.")
    donde = {t: i for i, t in enumerate(titulos) if t}
    leidas = []
    for renglon, celdas in enumerate(filas[1:], start=2):

        def v(nombre: str, celdas: Sequence[str] = celdas) -> str:
            i = donde.get(nombre)
            valor = "" if i is None or i >= len(celdas) else " ".join(celdas[i].split())
            return _CEROS.sub("", valor)  # un número entero llega como «5557.00»

        if not any(c.strip() for c in celdas):
            continue
        problemas = []
        cuit = v("cuit")
        try:
            cuit = validar_cuit(cuit)
        except AntenaInvalida as exc:
            problemas.append(str(exc))
        if not v("titular"):
            problemas.append("Falta el titular.")
        if not v("enb"):
            problemas.append("Falta el código eNB.")
        barrio = v("barrio")
        partes = [" ".join(x for x in (v("calle"), v("n"), v("resto")) if x), barrio]
        domicilio = ", ".join(x for x in partes if x)
        if not domicilio:
            problemas.append("Falta el domicilio.")
        servicio = _clave(v("descripcion servicio"))
        tipo = next((t for palabra, t in _TIPOS if palabra in servicio), None)
        altura = _numero(v("altura"))
        lat, lng = _numero(v("latitud")), _numero(v("longitud"))
        if lat is None or lng is None or not (-90 <= lat <= 90 and -180 <= lng <= 180):
            lat = lng = None
        leidas.append(
            Fila(
                renglon,
                cuit,
                v("titular")[:200],
                v("enb")[:60],
                domicilio[:300],
                tipo,
                altura if altura is not None and 0 < altura < 1000 else None,
                None if lat is None else round(lat, 6),
                None if lng is None else round(lng, 6),
                _fecha(v("fecha de alta")),
                problemas,
            )
        )
    if not leidas:
        raise AntenaInvalida("La planilla no tiene torres.")
    return leidas
