"""Piezas comunes del pase: conexiones, lote, registro de lo copiado y personas de suite-tarjeta.

Reglas que valen para todos los módulos:
- suite-tarjeta se abre en modo **solo lectura** (además de usar un usuario que solo puede leer).
- Todo lo que se escribe en 1908 va en UNA transacción: si algo falla, no queda nada a medias.
- Sin ``--aplicar`` la transacción se deshace al final (ensayo): se ve el informe sin guardar.
- Cada fila nueva queda en ``pase.registro`` para poder contarla y, si hace falta, borrarla.
- En el informe y en los logs no van DNI, CUIT, correos ni teléfonos: solo cantidades y avisos.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.rows import namedtuple_row

log = logging.getLogger("municipal.pase")


def dsn_psycopg(url: str) -> str:
    """Acepta la URL de SQLAlchemy (``postgresql+psycopg://``) o una de libpq."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def abrir_origen(url: str) -> psycopg.Connection[Any]:
    con = psycopg.connect(dsn_psycopg(url), row_factory=namedtuple_row)
    # Defensa extra además del usuario de solo lectura: ninguna sentencia puede escribir.
    con.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    con.execute("SET TIME ZONE 'UTC'")
    con.commit()
    return con


def abrir_destino(url: str) -> psycopg.Connection[Any]:
    con = psycopg.connect(dsn_psycopg(url), row_factory=namedtuple_row)
    con.execute("SET TIME ZONE 'UTC'")
    return con


def sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


def sha256_bytes(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def tipo_real(datos: bytes) -> str | None:
    if datos[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    if datos[:5] == b"%PDF-":
        return "application/pdf"
    return None


def ahora() -> datetime:
    return datetime.now(UTC)


@dataclass
class Informe:
    """Lo que se muestra al terminar. Solo cantidades y avisos sin datos personales."""

    modulo: str
    origen: dict[str, int] = field(default_factory=dict)
    copiado: Counter[str] = field(default_factory=Counter)
    reutilizado: Counter[str] = field(default_factory=Counter)
    excluido: Counter[str] = field(default_factory=Counter)  # dejado en Riva+ a pedido
    avisos: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
    archivos_bytes: int = 0

    def aviso(self, texto: str) -> None:
        log.warning(texto)
        self.avisos.append(texto)

    def error(self, texto: str) -> None:
        log.error(texto)
        self.errores.append(texto)

    def como_dict(self) -> dict[str, Any]:
        return {
            "modulo": self.modulo,
            "origen": self.origen,
            "copiado": dict(self.copiado),
            "reutilizado": dict(self.reutilizado),
            "excluido": dict(self.excluido),
            "archivos_bytes": self.archivos_bytes,
            "avisos": self.avisos,
            "errores": self.errores,
        }

    def como_texto(self) -> str:
        filas = [f"Pase de {self.modulo}", ""]
        filas.append(
            "Tabla de 1908 | En suite-tarjeta | Copiadas | Ya existían en 1908 | Excluidas"
        )
        tablas = sorted(set(self.origen) | set(self.copiado) | set(self.reutilizado))
        for t in tablas:
            filas.append(
                f"{t} | {self.origen.get(t, '-')} | {self.copiado.get(t, 0)} | "
                f"{self.reutilizado.get(t, 0)} | {self.excluido.get(t, 0)}"
            )
        filas.append("")
        filas.append(f"Archivos copiados: {self.archivos_bytes:,} bytes".replace(",", "."))
        if self.avisos:
            filas += ["", "Avisos (revisar a mano):"] + [
                f"- {a}" + (f" ({n} veces)" if n > 1 else "")
                for a, n in Counter(self.avisos).items()
            ]
        if self.errores:
            filas += ["", "ERRORES (el pase no debe seguir):"] + [f"- {e}" for e in self.errores]
        return "\n".join(filas)


class Lote:
    """Una corrida del pase dentro de la transacción del destino."""

    def __init__(self, destino: psycopg.Connection[Any], modulo: str, origen: str) -> None:
        self.destino: Any = destino
        self.id = uuid.uuid7()
        self.modulo = modulo
        self._orden = 0
        destino.execute(
            "INSERT INTO pase.lote (id, modulo, estado, origen, iniciado_en) "
            "VALUES (%s, %s, 'COPIADO', %s, %s)",
            (self.id, modulo, origen[:240], ahora()),
        )

    def ya_copiado(self, tabla: str, id_origen: object) -> str | None:
        fila = self.destino.execute(
            "SELECT id_destino FROM pase.registro WHERE tabla = %s AND id_origen = %s",
            (tabla, str(id_origen)),
        ).fetchone()
        return str(fila.id_destino) if fila else None

    def anotar(self, tabla: str, id_destino: object, id_origen: object) -> None:
        self._orden += 1
        self.destino.execute(
            "INSERT INTO pase.registro (lote_id, orden, tabla, id_destino, id_origen) "
            "VALUES (%s, %s, %s, %s, %s)",
            (self.id, self._orden, tabla, str(id_destino), str(id_origen)),
        )

    def cerrar(self, informe: Informe, extra: dict[str, Any] | None = None) -> None:
        resumen = informe.como_dict() | (extra or {})
        self.destino.execute(
            "UPDATE pase.lote SET terminado_en = %s, resumen = %s WHERE id = %s",
            (ahora(), json.dumps(resumen, default=str), self.id),
        )
        self.destino.execute(
            "INSERT INTO auditoria.evento (id, ocurrido_en, actor_id, accion, entidad, "
            "entidad_id, datos) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                uuid.uuid7(),
                ahora(),
                "pase-suite-tarjeta",
                "pase.copiado",
                f"pase.{self.modulo}",
                str(self.id),
                json.dumps({"copiado": dict(informe.copiado)}),
            ),
        )


class Personas:
    """Nombre visible de quien hizo cada cosa en suite-tarjeta (para el historial)."""

    def __init__(self, origen: psycopg.Connection[Any]) -> None:
        self._origen = origen
        self._cache: dict[str, str] = {}

    def nombre(self, id_persona: object, rol: str = "") -> str:
        if id_persona is None:
            return f"suite-tarjeta ({rol})" if rol else "suite-tarjeta"
        clave = str(id_persona)
        if clave not in self._cache:
            fila = self._origen.execute(
                "SELECT nombre, apellido FROM persona WHERE id = %s", (id_persona,)
            ).fetchone()
            texto = f"{fila.nombre} {fila.apellido}".strip() if fila else ""
            self._cache[clave] = texto or "Persona de suite-tarjeta"
        return self._cache[clave][:120]

    def correo(self, id_persona: object) -> str:
        fila = self._origen.execute(
            "SELECT email FROM persona WHERE id = %s", (id_persona,)
        ).fetchone()
        return (fila.email or "").strip().lower() if fila else ""


def contar(origen: Any, tabla: str) -> int:
    return int(origen.execute(f"SELECT count(*) AS n FROM {tabla}").fetchone().n)  # noqa: S608


def deshacer(destino: Any, id_lote: uuid.UUID) -> dict[str, int]:
    """Borra lo que trajo un lote, en orden inverso, y restaura lo que se había cambiado."""
    lote = destino.execute(
        "SELECT id, estado, resumen FROM pase.lote WHERE id = %s FOR UPDATE", (id_lote,)
    ).fetchone()
    if lote is None:
        raise SystemExit("No existe ese lote.")
    if lote.estado == "DESHECHO":
        raise SystemExit("Ese lote ya se deshizo.")
    resumen = lote.resumen or {}
    for soltar in resumen.get("soltar_al_deshacer", []):
        destino.execute(soltar["sql"], soltar["valores"])
    borradas: Counter[str] = Counter()
    filas = destino.execute(
        "SELECT tabla, id_destino FROM pase.registro WHERE lote_id = %s ORDER BY orden DESC",
        (id_lote,),
    ).fetchall()
    for f in filas:
        esquema, tabla, columna = _tabla_y_clave(f.tabla)
        destino.execute(
            f"DELETE FROM {esquema}.{tabla} WHERE {columna}::text = %s",  # noqa: S608
            (f.id_destino,),
        )
        borradas[f.tabla] += 1
    for restaurar in resumen.get("restaurar_al_deshacer", []):
        destino.execute(restaurar["sql"], restaurar["valores"])
    destino.execute("DELETE FROM pase.registro WHERE lote_id = %s", (id_lote,))
    destino.execute(
        "UPDATE pase.lote SET estado = 'DESHECHO', deshecho_en = %s WHERE id = %s",
        (ahora(), id_lote),
    )
    destino.execute(
        "INSERT INTO auditoria.evento (id, ocurrido_en, actor_id, accion, entidad, entidad_id, "
        "datos) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (
            uuid.uuid7(),
            ahora(),
            "pase-suite-tarjeta",
            "pase.deshecho",
            "pase.lote",
            str(id_lote),
            json.dumps({"borradas": dict(borradas)}),
        ),
    )
    return dict(borradas)


# Tabla registrada → (esquema, tabla, columna clave). Solo se borran tablas de esta lista.
TABLAS_BORRABLES: dict[str, tuple[str, str, str]] = {}


def borrable(nombre: str, esquema: str, tabla: str, columna: str = "id") -> str:
    TABLAS_BORRABLES[nombre] = (esquema, tabla, columna)
    return nombre


def _tabla_y_clave(nombre: str) -> tuple[str, str, str]:
    if nombre not in TABLAS_BORRABLES:
        raise SystemExit(f"Tabla no prevista en el registro del pase: {nombre}")
    return TABLAS_BORRABLES[nombre]
