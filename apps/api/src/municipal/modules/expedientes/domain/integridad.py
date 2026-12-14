"""Huella de integridad de las actuaciones y firma electrónica con clave de firma.

Pedido del 11/12/2026 (puntos 1 y 2 de la revisión de la documentación). No hay firma digital con
certificado en el municipio: se usa firma electrónica simple (Ley 25.506, art. 5).

- Huella: cada actuación guarda un SHA-256 de su contenido (texto, fojas, folios, autor, fecha,
  archivos) encadenado con la huella de la actuación anterior. Si alguien cambia, borra o reordena
  algo directamente en la base, la verificación lo detecta.
- Firma: la persona confirma con su «clave de firma» (propia del 1908, distinta de la del ingreso).
  La clave se guarda con scrypt (biblioteca estándar), nunca en texto plano. Tras 5 intentos
  fallidos se bloquea 15 minutos.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from municipal.modules.expedientes.domain.reglas import ExpedienteInvalido

LARGO_MINIMO_CLAVE = 6
LARGO_MAXIMO_CLAVE = 128
INTENTOS_MAXIMOS = 5
BLOQUEO = timedelta(minutes=15)
# Parámetros de scrypt (n=2^15, r=8, p=1: ~32 MB de memoria por intento).
_N, _R, _P = 2**15, 8, 1


@dataclass(frozen=True, slots=True)
class DatosActuacion:
    """Lo que entra en la huella. Cualquier cambio en un campo cambia la huella."""

    expediente_id: str
    orden: int
    tipo: str
    oficina: str
    texto: str
    fojas: int
    folio_desde: int | None
    folio_hasta: int | None
    autor_id: str
    autor_nombre: str
    creada_en: datetime
    adjuntos: tuple[str, ...]  # SHA-256 de cada archivo, en el orden en que se guardaron
    firmada: bool
    # Texto con formato (HTML). None en las actuaciones sin formato: su huella no cambia.
    formato: str | None = None


def huella_archivo(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


def huella_actuacion(anterior: str | None, d: DatosActuacion) -> str:
    """SHA-256 de la actuación encadenada con la huella anterior (None en la primera)."""
    datos = {
        "anterior": anterior or "",
        "expediente": d.expediente_id,
        "orden": d.orden,
        "tipo": d.tipo,
        "oficina": d.oficina,
        "texto": d.texto,
        "fojas": d.fojas,
        "folios": [d.folio_desde, d.folio_hasta],
        "autor_id": d.autor_id,
        "autor_nombre": d.autor_nombre,
        "creada_en": d.creada_en.astimezone(UTC).isoformat(timespec="microseconds"),
        "adjuntos": list(d.adjuntos),
        "firmada": d.firmada,
    }
    if d.formato is not None:
        datos["formato"] = d.formato
    canonico = json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


# --- Clave de firma -----------------------------------------------------------------------------


def validar_clave_nueva(clave: str, repetida: str) -> str:
    if len(clave) < LARGO_MINIMO_CLAVE:
        raise ExpedienteInvalido(
            f"La clave de firma tiene que tener al menos {LARGO_MINIMO_CLAVE} caracteres."
        )
    if len(clave) > LARGO_MAXIMO_CLAVE:
        raise ExpedienteInvalido("La clave de firma es demasiado larga.")
    if clave != repetida:
        raise ExpedienteInvalido("Las dos claves no coinciden.")
    return clave


def cifrar_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    resultado = hashlib.scrypt(
        clave.encode("utf-8"), salt=sal, n=_N, r=_R, p=_P, maxmem=64 * 1024 * 1024
    )
    b64 = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b64(sal).decode()}${b64(resultado).decode()}"


def clave_correcta(clave: str, guardada: str) -> bool:
    try:
        metodo, n, r, p, sal, esperado = guardada.split("$")
        if metodo != "scrypt":
            return False
        calculado = hashlib.scrypt(
            clave.encode("utf-8"),
            salt=base64.b64decode(sal),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=64 * 1024 * 1024,
        )
    except ValueError:
        return False
    return hmac.compare_digest(calculado, base64.b64decode(esperado))


def bloqueada(bloqueada_hasta: datetime | None, ahora: datetime) -> bool:
    return bloqueada_hasta is not None and bloqueada_hasta > ahora


def tras_fallo(intentos: int, ahora: datetime) -> tuple[int, datetime | None]:
    """Intentos fallidos acumulados y hasta cuándo queda bloqueada (si llegó al máximo)."""
    intentos += 1
    if intentos >= INTENTOS_MAXIMOS:
        return 0, ahora + BLOQUEO
    return intentos, None
