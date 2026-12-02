"""Plan de cuentas contable: cuentas en árbol, con cuentas imputables (reciben asientos) y cuentas
que solo agrupan.

El plan real lo define el municipio. Esta etapa no trae cuentas cargadas: se crean desde la
pantalla o se importan de una planilla CSV.

Reglas:
- El código es único; admite números separados por puntos o guiones (``1.1.01.001``).
- Una cuenta imputable no puede tener cuentas hijas.
- No se desactiva una cuenta que tiene hijas activas.
- El código y la cuenta superior no se cambian después de crear la cuenta (los movimientos futuros
  la van a referenciar).
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field


class CuentaInvalida(ValueError):
    """Un dato de la cuenta no cumple las reglas. El mensaje es para el usuario."""


LARGO_CODIGO_CUENTA = 30
LARGO_NOMBRE_CUENTA = 200
MAXIMO_FILAS_IMPORTACION = 5000

_PATRON_CODIGO = re.compile(r"\d+(?:[.\-]\d+)*")


def normalizar_codigo_cuenta(valor: str) -> str:
    codigo = valor.strip()
    if not codigo:
        raise CuentaInvalida("El código de la cuenta es obligatorio.")
    if len(codigo) > LARGO_CODIGO_CUENTA:
        raise CuentaInvalida(
            f"El código de la cuenta no puede superar {LARGO_CODIGO_CUENTA} caracteres."
        )
    if not _PATRON_CODIGO.fullmatch(codigo):
        raise CuentaInvalida(
            "El código de la cuenta solo puede tener números separados por puntos o guiones "
            "(por ejemplo 1.1.01)."
        )
    return codigo


def validar_nombre_cuenta(valor: str) -> str:
    limpio = " ".join(valor.split())
    if len(limpio) < 2:
        raise CuentaInvalida("El nombre de la cuenta debe tener al menos 2 caracteres.")
    if len(limpio) > LARGO_NOMBRE_CUENTA:
        raise CuentaInvalida(
            f"El nombre de la cuenta no puede superar {LARGO_NOMBRE_CUENTA} caracteres."
        )
    return limpio


def clave_orden(codigo: str) -> tuple[int, ...]:
    """Orden natural: 1.2 antes que 1.10."""
    return tuple(int(p) for p in re.split(r"[.\-]", codigo))


# --- Importación desde CSV -------------------------------------------------------------------

_VERDADERO = {"si", "s", "1", "true", "verdadero", "x"}
_FALSO = {"no", "n", "0", "false", "falso", ""}


def _sin_acentos(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    ).lower()


_COLUMNAS = {
    "codigo": "codigo",
    "nombre": "nombre",
    "denominacion": "nombre",
    "codigo padre": "codigo_padre",
    "cuenta superior": "codigo_padre",
    "padre": "codigo_padre",
    "imputable": "imputable",
}


@dataclass(frozen=True, slots=True)
class FilaCuenta:
    linea: int
    codigo: str
    nombre: str
    codigo_padre: str | None
    imputable: bool


@dataclass(slots=True)
class ResultadoImportacion:
    """Filas listas para crear, en un orden en que cada superior va antes que sus hijas."""

    filas: list[FilaCuenta] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)


def leer_csv(contenido: str) -> ResultadoImportacion:
    """Lee la planilla. Columnas: código, nombre, código padre (opcional), imputable (sí/no).

    Acepta separador ``;`` (Excel en castellano) o ``,``. No consulta la base: valida formato.
    """
    resultado = ResultadoImportacion()
    texto = contenido.lstrip("﻿")
    if not texto.strip():
        resultado.errores.append("El archivo está vacío.")
        return resultado
    primera = texto.splitlines()[0]
    separador = ";" if primera.count(";") >= primera.count(",") else ","
    lector = csv.reader(io.StringIO(texto), delimiter=separador)
    encabezado = next(lector)
    indices: dict[str, int] = {}
    for i, nombre in enumerate(encabezado):
        clave = _COLUMNAS.get(" ".join(_sin_acentos(nombre).replace("_", " ").split()))
        if clave and clave not in indices:
            indices[clave] = i
    faltan = [c for c in ("codigo", "nombre", "imputable") if c not in indices]
    if faltan:
        resultado.errores.append(
            "La primera fila tiene que tener los títulos de columna: código, nombre, "
            "código padre (opcional) e imputable. Faltan: " + ", ".join(faltan) + "."
        )
        return resultado

    def celda(fila: list[str], clave: str) -> str:
        i = indices.get(clave)
        return fila[i].strip() if i is not None and i < len(fila) else ""

    for numero, fila in enumerate(lector, start=2):
        if not any(c.strip() for c in fila):
            continue
        if len(resultado.filas) + len(resultado.errores) >= MAXIMO_FILAS_IMPORTACION:
            resultado.errores.append(
                f"El archivo supera {MAXIMO_FILAS_IMPORTACION} filas. Dividilo en partes."
            )
            break
        try:
            codigo = normalizar_codigo_cuenta(celda(fila, "codigo"))
            nombre = validar_nombre_cuenta(celda(fila, "nombre"))
            padre_txt = celda(fila, "codigo_padre")
            padre = normalizar_codigo_cuenta(padre_txt) if padre_txt else None
            imputable_txt = _sin_acentos(celda(fila, "imputable"))
            if imputable_txt in _VERDADERO:
                imputable = True
            elif imputable_txt in _FALSO:
                imputable = False
            else:
                raise CuentaInvalida("En «imputable» escribí sí o no.")
        except CuentaInvalida as exc:
            resultado.errores.append(f"Fila {numero}: {exc}")
            continue
        resultado.filas.append(FilaCuenta(numero, codigo, nombre, padre, imputable))
    if not resultado.filas and not resultado.errores:
        resultado.errores.append("El archivo no tiene cuentas debajo de los títulos.")
    return resultado


def planificar_importacion(
    leidas: ResultadoImportacion, existentes: dict[str, bool]
) -> ResultadoImportacion:
    """Valida contra las cuentas que ya existen (código → imputable) y ordena padres primero.

    Si hay un solo error no se importa nada: el resultado trae los errores y ninguna fila.
    """
    errores = list(leidas.errores)
    por_codigo: dict[str, FilaCuenta] = {}
    for f in leidas.filas:
        if f.codigo in existentes:
            errores.append(f"Fila {f.linea}: la cuenta {f.codigo} ya existe en el plan.")
        elif f.codigo in por_codigo:
            errores.append(
                f"Fila {f.linea}: la cuenta {f.codigo} está repetida "
                f"(ya aparece en la fila {por_codigo[f.codigo].linea})."
            )
        else:
            por_codigo[f.codigo] = f
    for f in por_codigo.values():
        if f.codigo_padre is None:
            continue
        if f.codigo_padre == f.codigo:
            errores.append(f"Fila {f.linea}: una cuenta no puede ser superior de sí misma.")
        elif f.codigo_padre in por_codigo:
            if por_codigo[f.codigo_padre].imputable:
                errores.append(
                    f"Fila {f.linea}: la cuenta superior {f.codigo_padre} es imputable; "
                    "una cuenta imputable no puede tener cuentas debajo."
                )
        elif f.codigo_padre in existentes:
            if existentes[f.codigo_padre]:
                errores.append(
                    f"Fila {f.linea}: la cuenta superior {f.codigo_padre} es imputable; "
                    "una cuenta imputable no puede tener cuentas debajo."
                )
        else:
            errores.append(
                f"Fila {f.linea}: la cuenta superior {f.codigo_padre} no existe "
                "ni está en el archivo."
            )

    # Orden: cada cuenta después de su superior. Detecta ciclos dentro del archivo.
    orden: list[FilaCuenta] = []
    estado: dict[str, int] = {}  # 1 = visitando, 2 = listo

    def visitar(codigo: str, cadena: list[str]) -> None:
        if estado.get(codigo) == 2:
            return
        if estado.get(codigo) == 1:
            errores.append(
                "Las cuentas " + " → ".join([*cadena, codigo]) + " forman un círculo de superiores."
            )
            return
        estado[codigo] = 1
        fila = por_codigo[codigo]
        if fila.codigo_padre in por_codigo and fila.codigo_padre != codigo:
            visitar(fila.codigo_padre, [*cadena, codigo])
        estado[codigo] = 2
        orden.append(fila)

    for codigo in sorted(por_codigo, key=clave_orden):
        visitar(codigo, [])

    if errores:
        return ResultadoImportacion(filas=[], errores=errores)
    return ResultadoImportacion(filas=orden, errores=[])
