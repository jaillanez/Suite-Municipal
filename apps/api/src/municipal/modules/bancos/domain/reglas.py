"""Reglas del libro banco y de la conciliación bancaria (etapa 12).

Cada cuenta del municipio (las que Tesorería carga en su configuración) tiene su **libro banco**:
un saldo inicial a una fecha y, desde ahí, los movimientos. El saldo inicial es el que informa el
banco ese día; los cheques emitidos antes y todavía no debitados se cargan como movimientos
(«cheque emitido antes del sistema») y los depósitos en tránsito como depósitos, para que el libro
arranque con su saldo real y la primera conciliación cierre. Los pagos de Tesorería (cheque o
transferencia) entran solos como egreso, por el neto pagado; los depósitos de caja entran solos
como ingreso. El resto lo carga Tesorería a mano: transferencias recibidas (por ejemplo, el cobro
de tasas por transferencia), créditos y débitos del banco y transferencias entre cuentas.

La **conciliación** compara el libro con el extracto del banco de un período. Los extractos hoy
llegan por correo: Tesorería copia sus renglones (o pega/sube el archivo en columnas) y el sistema
propone qué renglón corresponde a qué movimiento (mismo importe, mismo número de comprobante o
fecha cercana). Lo que está en el extracto y no en el libro (comisiones, impuestos, intereses) se
registra en el libro desde el mismo renglón. Lo que está en el libro y no en el extracto queda
como partida pendiente (cheques no debitados, depósitos en tránsito). Se cierra cuando todos los
renglones están conciliados y saldo del libro − ingresos pendientes + egresos pendientes = saldo
del extracto.

Este módulo no importa SQLAlchemy ni FastAPI.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from itertools import combinations

from municipal.shared.domain.dinero import IMPORTE_MAXIMO, formatear_pesos, importe


class BancoInvalido(ValueError):
    """Dato o paso no válido. El mensaje es para el usuario."""


class Sentido(StrEnum):
    INGRESO = "ingreso"
    EGRESO = "egreso"


class Tipo(StrEnum):
    TRANSFERENCIA_RECIBIDA = "transferencia_recibida"
    DEPOSITO = "deposito"
    CREDITO_BANCARIO = "credito_bancario"
    PAGO = "pago"
    DEBITO_BANCARIO = "debito_bancario"
    TRANSFERENCIA_SALIDA = "transferencia_salida"
    TRANSFERENCIA_ENTRADA = "transferencia_entrada"
    CHEQUE_ANTERIOR = "cheque_anterior"
    # Importados del libro banco del sistema anterior (su tipo original queda en el concepto).
    INGRESO_ANTERIOR = "ingreso_anterior"
    EGRESO_ANTERIOR = "egreso_anterior"
    # Cobros que entran por un canal de recaudación (Plus Pago, Red Link…) y sus comisiones.
    RECAUDACION = "recaudacion"
    COMISION_RECAUDACION = "comision_recaudacion"
    # Rendición de un colector depositada o transferida a la cuenta (ver `colectores.py`).
    COLECTOR = "colector"
    # Diferencia de unos centavos o pesos entre el banco y el libro (por ejemplo, un error de
    # tipeo), que se registra al conciliar una pareja «casi igual».
    AJUSTE_INGRESO = "ajuste_ingreso"
    AJUSTE_EGRESO = "ajuste_egreso"


SENTIDO: dict[Tipo, Sentido] = {
    Tipo.TRANSFERENCIA_RECIBIDA: Sentido.INGRESO,
    Tipo.DEPOSITO: Sentido.INGRESO,
    Tipo.CREDITO_BANCARIO: Sentido.INGRESO,
    Tipo.PAGO: Sentido.EGRESO,
    Tipo.DEBITO_BANCARIO: Sentido.EGRESO,
    Tipo.TRANSFERENCIA_SALIDA: Sentido.EGRESO,
    Tipo.TRANSFERENCIA_ENTRADA: Sentido.INGRESO,
    Tipo.CHEQUE_ANTERIOR: Sentido.EGRESO,
    Tipo.INGRESO_ANTERIOR: Sentido.INGRESO,
    Tipo.EGRESO_ANTERIOR: Sentido.EGRESO,
    Tipo.RECAUDACION: Sentido.INGRESO,
    Tipo.COMISION_RECAUDACION: Sentido.EGRESO,
    Tipo.COLECTOR: Sentido.INGRESO,
    Tipo.AJUSTE_INGRESO: Sentido.INGRESO,
    Tipo.AJUSTE_EGRESO: Sentido.EGRESO,
}

ETIQUETA_TIPO: dict[Tipo, str] = {
    Tipo.TRANSFERENCIA_RECIBIDA: "Transferencia recibida",
    Tipo.DEPOSITO: "Depósito",
    Tipo.CREDITO_BANCARIO: "Crédito del banco",
    Tipo.PAGO: "Pago a proveedor",
    Tipo.DEBITO_BANCARIO: "Débito del banco",
    Tipo.TRANSFERENCIA_SALIDA: "Transferencia a otra cuenta del municipio",
    Tipo.TRANSFERENCIA_ENTRADA: "Transferencia desde otra cuenta del municipio",
    Tipo.CHEQUE_ANTERIOR: "Cheque emitido antes del sistema, sin debitar",
    Tipo.INGRESO_ANTERIOR: "Ingreso del libro banco anterior",
    Tipo.EGRESO_ANTERIOR: "Egreso del libro banco anterior",
    Tipo.RECAUDACION: "Recaudación por canal",
    Tipo.COMISION_RECAUDACION: "Comisión de recaudación",
    Tipo.COLECTOR: "Recaudación de colector",
    Tipo.AJUSTE_INGRESO: "Ajuste de conciliación (suma)",
    Tipo.AJUSTE_EGRESO: "Ajuste de conciliación (resta)",
}

# Los que Tesorería carga a mano en el libro (los pagos y los depósitos de caja entran solos; la
# transferencia entre cuentas se carga con su propio formulario y genera los dos movimientos).
TIPOS_MANUALES = (
    Tipo.TRANSFERENCIA_RECIBIDA,
    Tipo.DEPOSITO,
    Tipo.CREDITO_BANCARIO,
    Tipo.DEBITO_BANCARIO,
    Tipo.CHEQUE_ANTERIOR,
)


class Origen(StrEnum):
    MANUAL = "manual"
    PAGO = "pago"
    CAJA = "caja"
    EXTRACTO = "extracto"
    TRANSFERENCIA = "transferencia"
    IMPORTADO = "importado"  # del Excel del libro banco del sistema anterior
    COLECTOR = "colector"  # rendición de un colector depositada en la cuenta


LARGO_CONCEPTO = 200
LARGO_COMPROBANTE = 40
MAXIMO_RENGLONES = 3000
TOLERANCIA_MAXIMA = 60
_COMPROBANTE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z .\-/#]*$")
_MILES = re.compile(r"^-?\d{1,3}(\.\d{3})+$")


def leer_tipo_manual(valor: str | None) -> Tipo:
    try:
        tipo = Tipo((valor or "").strip())
    except ValueError as exc:
        raise BancoInvalido("Elegí el tipo de movimiento.") from exc
    if tipo not in TIPOS_MANUALES:
        raise BancoInvalido("Ese movimiento no se carga a mano.")
    return tipo


def validar_concepto(valor: str | None) -> str:
    limpio = " ".join((valor or "").split())
    if len(limpio) < 3:
        raise BancoInvalido(
            "Escribí el concepto (por ejemplo, «Comisión mantenimiento de cuenta»)."
        )
    if len(limpio) > LARGO_CONCEPTO:
        raise BancoInvalido(f"El concepto no puede superar {LARGO_CONCEPTO} caracteres.")
    return limpio


def validar_comprobante(valor: str | None) -> str:
    """Número de la boleta, transferencia u operación. Opcional."""
    limpio = " ".join((valor or "").split())
    if not limpio:
        return ""
    if len(limpio) > LARGO_COMPROBANTE:
        raise BancoInvalido(f"El comprobante no puede superar {LARGO_COMPROBANTE} caracteres.")
    if not _COMPROBANTE.match(limpio):
        raise BancoInvalido("El comprobante va con números, letras y guiones.")
    return limpio


def _numero(valor: str | Decimal | int, que: str) -> Decimal:
    if isinstance(valor, (bool, float)):
        raise BancoInvalido(f"{que.capitalize()} no es un número válido.")
    if isinstance(valor, str):
        limpio = valor.strip().replace(" ", "").replace("$", "").replace(" ", "")
        negativo = False
        if limpio.startswith("(") and limpio.endswith(")"):
            limpio, negativo = limpio[1:-1], True
        if "," in limpio and "." in limpio:
            # Con los dos separadores, el último es el decimal: «1.234,56» o «1,234.56».
            if limpio.rfind(",") > limpio.rfind("."):
                limpio = limpio.replace(".", "").replace(",", ".")
            else:
                limpio = limpio.replace(",", "")
        elif "," in limpio:
            limpio = limpio.replace(".", "").replace(",", ".")
        elif _MILES.match(limpio):
            limpio = limpio.replace(".", "")
        valor = f"-{limpio}" if negativo else limpio
    try:
        numero = Decimal(valor)
    except (InvalidOperation, ValueError) as exc:
        raise BancoInvalido(f"{que.capitalize()} no es un número válido.") from exc
    if not numero.is_finite():
        raise BancoInvalido(f"{que.capitalize()} no es un número válido.")
    if numero != numero.quantize(Decimal("0.01")):
        raise BancoInvalido(f"{que.capitalize()} va con hasta 2 decimales.")
    if abs(numero) > IMPORTE_MAXIMO:
        raise BancoInvalido(f"{que.capitalize()} es demasiado grande.")
    return importe(numero)


def leer_importe(valor: str | Decimal | int, que: str = "el importe") -> Decimal:
    """Mayor que cero. Acepta «1.234,56», «1234,56» o «1234.56»."""
    numero = _numero(valor, que)
    if numero <= 0:
        raise BancoInvalido(f"{que.capitalize()} tiene que ser mayor que cero.")
    return numero


def leer_saldo(valor: str | Decimal | int, que: str = "el saldo") -> Decimal:
    """Puede ser negativo (cuenta en descubierto) o cero."""
    return _numero(valor, que)


def leer_importe_firmado(valor: str | Decimal | int, que: str = "el importe") -> Decimal:
    """Renglón del extracto: positivo = crédito (entra plata), negativo = débito. Nunca cero."""
    numero = _numero(valor, que)
    if numero == 0:
        raise BancoInvalido(f"{que.capitalize()} no puede ser cero.")
    return numero


def con_signo(sentido: Sentido | str, monto: Decimal) -> Decimal:
    return monto if Sentido(sentido) == Sentido.INGRESO else -monto


def leer_tolerancia(valor: int) -> int:
    if isinstance(valor, bool) or not 0 <= valor <= TOLERANCIA_MAXIMA:
        raise BancoInvalido(f"Los días de tolerancia van de 0 a {TOLERANCIA_MAXIMA}.")
    return valor


def validar_periodo(desde: date, hasta: date, hoy: date) -> None:
    if hasta < desde:
        raise BancoInvalido("La fecha «hasta» no puede ser anterior a «desde».")
    if hasta > hoy:
        raise BancoInvalido("El extracto no puede terminar después de hoy.")
    if (hasta - desde).days > 366:
        raise BancoInvalido("El período del extracto no puede superar un año.")


# --- Lectura del extracto en columnas ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RenglonLeido:
    fecha: date
    concepto: str
    comprobante: str
    importe: Decimal  # con signo
    fila: int = 0  # fila del archivo o de lo pegado, para los mensajes


_COLUMNAS = {
    "fecha": ("fecha", "fecha mov", "fecha movimiento", "fecha operacion", "fecha valor"),
    "concepto": ("concepto", "descripcion", "detalle", "movimiento", "leyenda"),
    "comprobante": (
        "comprobante",
        "referencia",
        "numero",
        "nro",
        "n",
        "nro comprobante",
        "numero de comprobante",
        "cheque",
    ),
    "importe": ("importe", "monto"),
    "debito": ("debito", "debitos", "debe"),
    "credito": ("credito", "creditos", "haber"),
    "saldo": ("saldo", "saldo parcial"),
}

# Los extractos suelen traer arriba el título, el titular, la cuenta y el período: los títulos de
# las columnas se buscan en las primeras filas.
FILAS_ENCABEZADO = 40
_SERIE_EXCEL = re.compile(r"^\d{5}(\.\d+)?$")
_SALDO_SUELTO = re.compile(r"^(saldo|total|subtotal)( |$)")
_ENTERO = re.compile(r"^(\d+)\.0+$")
_CUENTA_EN_TITULO = re.compile(r"\b(?:nro|n[º°o]|numero|cuenta)\.?\s*:?\s*(\d[\d\-/]{3,}\d)", re.I)


def _normalizar(encabezado: str) -> str:
    sin_tildes = "".join(
        c
        for c in unicodedata.normalize("NFD", encabezado.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", sin_tildes).split())


def leer_fecha_celda(valor: str) -> date:
    limpio = valor.strip()
    if _SERIE_EXCEL.match(limpio):
        # Fecha guardada como número de serie de Excel (días desde el 30/12/1899).
        dias = int(Decimal(limpio))
        if 30000 <= dias <= 80000:
            return date.fromordinal(date(1899, 12, 30).toordinal() + dias)
    for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(limpio, formato).date()
        except ValueError:
            continue
    raise BancoInvalido(f"La fecha «{limpio[:20]}» no es válida (usá dd/mm/aaaa).")


def _indice_columnas(celdas: list[str]) -> dict[str, int] | None:
    """Columnas reconocidas si la fila es la de los títulos; si no, None."""
    titulos = [_normalizar(t) for t in celdas]
    indice: dict[str, int] = {}
    for clave, nombres in _COLUMNAS.items():
        for i, t in enumerate(titulos):
            if t in nombres and clave not in indice:
                indice[clave] = i
                break
    if "fecha" not in indice:
        return None
    if "importe" in indice or ("debito" in indice and "credito" in indice):
        return indice
    return None


def leer_extracto(texto: str) -> list[RenglonLeido]:
    """Lee renglones de un extracto en columnas (copiado de una planilla o un archivo CSV).

    La fila de títulos puede estar debajo del encabezado del banco (titular, cuenta, período):
    tiene «Fecha», «Concepto» (o «Descripción»), «Comprobante» (opcional), «Importe» (con signo)
    o «Débito» y «Crédito», y opcionalmente «Saldo». Separador: punto y coma, tabulación o coma.
    Si una fila está mal, se informa cuál y no se carga nada.
    """
    contenido = (texto or "").strip().lstrip("\ufeff")
    if not contenido:
        raise BancoInvalido("Pegá o subí los renglones del extracto.")
    lineas = contenido.splitlines()
    for n, linea in enumerate(lineas[:FILAS_ENCABEZADO]):
        separador = max(("\t", ";", ","), key=linea.count)
        if linea.count(separador) == 0:
            continue
        celdas = next(csv.reader([linea], delimiter=separador))
        if es_libro_anterior(celdas):
            raise BancoInvalido(_NO_ES_EXTRACTO)
        if _indice_columnas(celdas) is not None:
            filas = list(csv.reader(io.StringIO("\n".join(lineas[n:])), delimiter=separador))
            return leer_filas(filas, primera=n + 1)
    raise BancoInvalido(
        "No se encuentra la fila de títulos de las columnas (Fecha; Concepto; Comprobante; "
        "Importe, o Débito y Crédito)."
    )


_NO_ES_EXTRACTO = (
    "Este archivo es el libro banco del sistema anterior, no el extracto del banco: se importa "
    "en Bancos, en el libro de la cuenta, con «Importar libro banco»."
)


def es_libro_anterior(celdas: list[str]) -> bool:
    """La fila de títulos del libro banco que exporta el sistema anterior (Debe y Haber)."""
    titulos = {_normalizar(t) for t in celdas}
    return {"fecha pago", "debe", "haber"} <= titulos


def cuenta_del_encabezado(filas: list[list[str]]) -> str:
    """El número de cuenta que algunos bancos ponen arriba de la planilla, antes de los títulos
    (por ejemplo «Cuenta corriente en Pesos Nro. 999-000000/1»). Vacío si no lo trae."""
    for fila in filas[:FILAS_ENCABEZADO]:
        if _indice_columnas(fila) is not None:
            break
        for celda in fila:
            if (m := _CUENTA_EN_TITULO.search(celda)) is not None:
                return m.group(1)
    return ""


def leer_filas(filas: list[list[str]], *, primera: int = 1) -> list[RenglonLeido]:
    """Lee renglones de filas ya separadas en celdas (texto). Busca la fila de títulos.

    `primera` es el número de la primera fila recibida, para que los mensajes nombren la fila
    como la ve el usuario en su planilla.
    """
    for k, fila in enumerate(filas[:FILAS_ENCABEZADO]):
        if es_libro_anterior(fila):
            raise BancoInvalido(_NO_ES_EXTRACTO)
        indice = _indice_columnas(fila)
        if indice is not None:
            return _renglones(filas[k + 1 :], indice, primera + k + 1)
    raise BancoInvalido(
        "No se encuentra la fila de títulos de las columnas (Fecha; Concepto; Comprobante; "
        "Importe, o Débito y Crédito)."
    )


def _renglones(filas: list[list[str]], indice: dict[str, int], primera: int) -> list[RenglonLeido]:
    con_importe = "importe" in indice
    salida: list[RenglonLeido] = []
    saldos: list[Decimal | None] = []
    for n, fila in enumerate(filas, start=primera):
        if not any(c.strip() for c in fila):
            continue

        def celda(clave: str, fila: list[str] = fila) -> str:
            i = indice.get(clave)
            return fila[i].strip() if i is not None and i < len(fila) else ""

        sin_importe = not (celda("importe") or celda("debito") or celda("credito"))
        if sin_importe and not celda("concepto") and not celda("saldo"):
            continue  # solo una fecha y hora: el momento en que se bajó el archivo (Santander)
        if _SALDO_SUELTO.match(_normalizar(celda("fecha"))) or (
            sin_importe
            and (not celda("fecha") or _SALDO_SUELTO.match(_normalizar(celda("concepto"))))
        ):
            continue  # «Saldo anterior», «SALDO_FINAL», totales: no son movimientos
        try:
            fecha = leer_fecha_celda(celda("fecha"))
            if con_importe:
                monto = leer_importe_firmado(celda("importe"))
            else:
                debito = celda("debito")
                credito = celda("credito")
                d = abs(_numero(debito, "el débito")) if debito else Decimal("0.00")
                c = abs(_numero(credito, "el crédito")) if credito else Decimal("0.00")
                if (d == 0) == (c == 0):
                    raise BancoInvalido("Cada fila lleva un débito o un crédito (uno solo).")
                monto = c if c else -d
            saldo = celda("saldo")
            saldos.append(_numero(saldo, "el saldo") if saldo else None)
            concepto = " ".join(celda("concepto").split())[:LARGO_CONCEPTO] or "Sin concepto"
            comp = " ".join(celda("comprobante").split())[:LARGO_COMPROBANTE]
            if (entero := _ENTERO.match(comp)) is not None:
                comp = entero.group(1)  # en Excel el número llega como «17494315.00»
            if comp and not _COMPROBANTE.match(comp):
                comp = re.sub(r"[^0-9A-Za-z .\-/#]", "", comp).strip()
        except BancoInvalido as exc:
            raise BancoInvalido(f"Fila {n}: {exc}") from exc
        salida.append(RenglonLeido(fecha, concepto, comp, monto, n))
        if len(salida) > MAXIMO_RENGLONES:
            raise BancoInvalido(f"Se pueden cargar hasta {MAXIMO_RENGLONES} renglones por vez.")
    if not salida:
        raise BancoInvalido("No hay renglones debajo de los títulos.")
    _controlar_saldos(salida, saldos)
    return salida


def _controlar_saldos(renglones: list[RenglonLeido], saldos: list[Decimal | None]) -> None:
    """Si el extracto trae la columna «Saldo», cada saldo tiene que ser el anterior más el
    importe del renglón. Si no cierra, la lectura está mal (o falta un renglón) y no se carga.

    Acepta el orden del más viejo al más nuevo y también el inverso. Y acepta que el saldo de
    cada fila sea el de antes del movimiento: así lo muestra el Excel del Banco Nación (del más
    nuevo al más viejo, el saldo de una fila es el de la siguiente más el importe de la
    siguiente).
    """
    if len(renglones) < 2 or any(s is None for s in saldos):
        return
    v = [s for s in saldos if s is not None]
    imp = [r.importe for r in renglones]
    rango = range(1, len(v))
    adelante = next((i for i in rango if v[i] != v[i - 1] + imp[i]), None)
    if adelante is None:
        return
    formas: tuple[Callable[[int], bool], ...] = (
        lambda i: v[i - 1] == v[i] + imp[i - 1],  # del más nuevo al más viejo
        lambda i: v[i] == v[i - 1] + imp[i - 1],  # del más viejo al más nuevo, saldo de antes
        lambda i: v[i - 1] == v[i] + imp[i],  # del más nuevo al más viejo, saldo de antes
    )
    if any(all(cierra(i) for i in rango) for cierra in formas):
        return
    r = renglones[adelante]
    raise BancoInvalido(
        f"Fila {r.fila}: el saldo no cierra con el anterior más el importe "
        f"({formatear_pesos(v[adelante - 1])} + {formatear_pesos(r.importe)} no da "
        f"{formatear_pesos(v[adelante])}). Revisá si falta un renglón o si se leyó mal un "
        "importe; no se cargó nada."
    )


# --- Conciliación ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Candidato:
    """Movimiento del libro o renglón del extracto, para emparejar."""

    id: object
    fecha: date
    importe: Decimal  # con signo
    comprobante: str
    texto: str = ""  # concepto: para desempatar por el nombre de quién cobra o paga


# Palabras del banco o del libro que no identifican a nadie.
_GENERICAS = frozenset(
    """
    var db cr tr bee propio propia hon fact transferencia transf trans cta ctas cuenta debin
    pago pagos por de del la las los el sa srl sas sociedad anonima hnos varios debitos
    creditos inm home banking interbanking proveedor municipalidad municipal exp nro con para
    bsjemp subtotal caja transferen tranfs tarj debi cred
    """.split()  # noqa: SIM905
)


def _nombres(texto: str) -> frozenset[str]:
    return frozenset(
        p for p in _normalizar(texto).split() if len(p) >= 3 and p.isalpha() and p not in _GENERICAS
    )


def _mismo_nombre(a: str, b: str) -> bool:
    """«ahumad» y «ahumada» son el mismo: el banco corta los nombres largos."""
    if a == b:
        return True
    corto, largo = sorted((a, b), key=len)
    return len(corto) >= 4 and largo.startswith(corto)


def _coinciden(a: frozenset[str], b: frozenset[str]) -> int:
    """Cuántas palabras de `a` aparecen (enteras o cortadas) en `b`."""
    return sum(1 for x in a if any(_mismo_nombre(x, y) for y in b))


# Cómo pone el Banco San Juan a quién le pagó: «DB TRANS INM BSJEMP · VAR-PAREDES JUAN R 20…».
_BENEFICIARIO = re.compile(r"·\s*[A-Z]{2,4}-(.+?)(?:\s+\d{11})?\s*$")


def _otra_persona(r: Candidato, m: Candidato) -> bool:
    """El banco dice a quién le pagó, el libro también, y son personas distintas (ninguna palabra
    en común, con al menos dos de cada lado para no confundir un concepto con un nombre)."""
    hallado = _BENEFICIARIO.search(r.texto)
    if hallado is None:
        return False
    del_banco, propios = _nombres(hallado.group(1)), _nombres(m.texto)
    return len(del_banco) >= 2 and len(propios) >= 2 and _coinciden(propios, del_banco) == 0


def _nombra_al_mismo(r: Candidato, m: Candidato) -> bool | None:
    """Si el renglón y el movimiento nombran a la misma persona o empresa: True, False (los dos
    nombran a alguien y no coincide nada) o None (alguno no nombra a nadie)."""
    del_banco, propios = _nombres(r.texto), _nombres(m.texto)
    if not del_banco or not propios:
        return None
    iguales = _coinciden(propios, del_banco)
    if iguales >= min(2, len(propios), len(del_banco)):
        return True
    return False if iguales == 0 else None


def _por_nombre(r: Candidato, candidatos: list[Candidato]) -> list[Candidato]:
    """Los candidatos cuyo concepto nombra a la misma persona o empresa que el renglón."""
    return [m for m in candidatos if _nombra_al_mismo(r, m) is True]


def _intercambiables(candidatos: list[Candidato]) -> bool:
    """Misma fecha y mismo concepto: elegir uno u otro da lo mismo."""
    primero = candidatos[0]
    return all(
        m.fecha == primero.fecha and _normalizar(m.texto) == _normalizar(primero.texto)
        for m in candidatos
    )


def _solo_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto).lstrip("0")


def mismo_comprobante(a: str, b: str) -> bool:
    """«Cheque 00012345» y «12345» son el mismo número."""
    da, db = _solo_digitos(a), _solo_digitos(b)
    return bool(da) and da == db


def _elegir(r: Candidato, candidatos: list[Candidato]) -> Candidato | None:
    """El movimiento que corresponde al renglón, si no hay dudas (ver `proponer_pares`)."""
    por_numero = [m for m in candidatos if mismo_comprobante(m.comprobante, r.comprobante)]
    if len(por_numero) == 1:
        return por_numero[0]
    if por_numero:
        return None  # el mismo número en más de uno: que elija Tesorería
    if len(candidatos) == 1:
        # Uno solo con ese importe, salvo que los dos nombren a personas distintas (por ejemplo,
        # el banco pagó a «PAREDES JUAN» y el libro dice «VIDELA RODOLFO»).
        return None if _otra_persona(r, candidatos[0]) else candidatos[0]
    # Varios con el mismo importe: desempata el nombre de quién cobra (el banco lo pone en el
    # detalle y el libro en «Proveedor»), si señala uno solo o varios iguales.
    nombrados = _por_nombre(r, candidatos)
    if not nombrados:
        return None
    if len(nombrados) == 1 or _intercambiables(nombrados):
        return nombrados[0]
    # Varios pagos iguales a la misma persona en distintos días: el más cercano, si es uno solo.
    distancia = [abs((m.fecha - r.fecha).days) for m in nombrados]
    if distancia.count(min(distancia)) == 1:
        return nombrados[distancia.index(min(distancia))]
    return None


def proponer_pares(
    renglones: list[Candidato], movimientos: list[Candidato], tolerancia_dias: int
) -> list[tuple[object, object]]:
    """Pares (renglón, movimiento) sin ambigüedad.

    Para cada renglón, los movimientos libres con el mismo importe (con signo) y fecha a no más de
    `tolerancia_dias`. Si uno solo tiene el mismo número de comprobante, va ese; si no, si hay un
    único candidato (y no nombra a otra persona), o uno solo que nombra a la misma persona o
    empresa que el detalle del banco (aunque el banco corte el nombre), o el más cercano en fecha
    entre varios pagos iguales a la misma persona. Se repite mientras aparezcan pares nuevos:
    al emparejar uno se aclaran otros. Si dos renglones eligen el mismo movimiento, ninguno va.
    Lo ambiguo queda para que Tesorería elija.
    """
    usados_m: set[object] = set()
    usados_r: set[object] = set()
    pares: list[tuple[object, object]] = []
    orden = sorted(renglones, key=lambda x: (x.fecha, str(x.id)))
    while True:
        elegidos: dict[object, list[object]] = {}  # movimiento → renglones que lo eligen
        for r in orden:
            if r.id in usados_r:
                continue
            candidatos = [
                m
                for m in movimientos
                if m.id not in usados_m
                and m.importe == r.importe
                and abs((m.fecha - r.fecha).days) <= tolerancia_dias
            ]
            if not candidatos:
                continue
            elegido = _elegir(r, candidatos)
            if elegido is not None:
                elegidos.setdefault(elegido.id, []).append(r.id)
        nuevos = [(rs[0], m) for m, rs in elegidos.items() if len(rs) == 1]
        if not nuevos:
            break
        for id_r, id_m in nuevos:
            usados_r.add(id_r)
            usados_m.add(id_m)
            pares.append((id_r, id_m))
    return pares


TOLERANCIA_IMPORTE_MAXIMA = Decimal("100")


def leer_tolerancia_importe(valor: str | Decimal | None) -> Decimal:
    """Hasta cuánto pueden diferir una pareja «casi igual» (por ejemplo, $ 1)."""
    t = leer_importe(valor, "la diferencia máxima") if valor not in (None, "") else None
    if t is None or t <= 0 or t > TOLERANCIA_IMPORTE_MAXIMA:
        raise BancoInvalido(
            "La diferencia máxima para las parejas casi iguales va de $ 0,01 a $ 100. Ejemplo: 1."
        )
    return t


def proponer_casi_iguales(
    renglones: list[Candidato], movimientos: list[Candidato], tolerancia: Decimal
) -> list[tuple[object, object, Decimal]]:
    """Parejas (renglón, movimiento, diferencia) del mismo día y mismo signo cuyo importe difiere
    en no más de `tolerancia` (por ejemplo, el banco $ 22.868,94 y el libro $ 22.868,04).

    Solo las que no dejan dudas: el renglón tiene un único movimiento así y el movimiento un
    único renglón, y ninguno de los dos tiene a alguien del otro lado con el importe exacto. La
    diferencia es banco − libro (con signo). Va después de los pares exactos.
    """

    exactos_r = {m.importe for m in movimientos}
    exactos_m = {r.importe for r in renglones}
    renglones = [r for r in renglones if r.importe not in exactos_r]
    movimientos = [m for m in movimientos if m.importe not in exactos_m]

    def cerca(r: Candidato, m: Candidato) -> bool:
        return (
            r.fecha == m.fecha
            and (r.importe > 0) == (m.importe > 0)
            and r.importe != m.importe
            and abs(r.importe - m.importe) <= tolerancia
        )

    por_renglon = {r.id: [m for m in movimientos if cerca(r, m)] for r in renglones}
    por_movimiento: dict[object, int] = {}
    for candidatos in por_renglon.values():
        for m in candidatos:
            por_movimiento[m.id] = por_movimiento.get(m.id, 0) + 1
    salida = []
    for r in sorted(renglones, key=lambda x: (x.fecha, str(x.id))):
        candidatos = por_renglon[r.id]
        if len(candidatos) == 1 and por_movimiento[candidatos[0].id] == 1:
            m = candidatos[0]
            salida.append((r.id, m.id, importe(r.importe - m.importe)))
    return salida


# --- Sugerencias según el concepto del banco ----------------------------------------------------

_PROPIA = re.compile(r"\b(cta|cuenta|ctas|cuentas) propias?\b|\bentre cuentas\b|\bmismo titular\b")
_TRANSF = r"\b(transf|transferencia|trf|tef)\b"
_SUGERENCIAS: tuple[tuple[re.Pattern[str], Tipo], ...] = (
    (re.compile(_TRANSF + r".*\b(recib|cred|entrante)"), Tipo.TRANSFERENCIA_RECIBIDA),
    (
        re.compile(r"\b(interes|intereses|acreditacion|bonificacion|reintegro)\b"),
        Tipo.CREDITO_BANCARIO,
    ),
    (re.compile(r"\b(deposito|dep|boleta)\b"), Tipo.DEPOSITO),
    (re.compile(_TRANSF), Tipo.TRANSFERENCIA_RECIBIDA),
    # Como los escribe el Banco San Juan en su resumen (octubre de 2026): cobros que entran por
    # DEBIN, Interbanking, botón de pago, Red Link o recaudadoras.
    (
        re.compile(r"\b(debin|interbanking|interba|boton pago|red link|pagos link|recaud)\b"),
        Tipo.TRANSFERENCIA_RECIBIDA,
    ),
)
# Con el CUIT del municipio en el detalle, son movimientos entre sus propias cuentas solo si el
# banco los describe como transferencia (un pago a un proveedor también puede nombrar al municipio).
_ENTRE_CUENTAS = re.compile(r"\b(transf|trans|tr|transferencia|debin|interba|interbanking)\b")


def transferencia_propia(concepto: str, cuit_municipio: str = "") -> bool:
    """El banco la describe como transferencia entre cuentas del mismo titular, o el detalle trae
    el CUIT del propio municipio. No es un ingreso ni un gasto: se carga con «Transferir entre
    cuentas», para que entre en las dos cuentas."""
    texto = _normalizar(concepto)
    if _PROPIA.search(texto):
        return True
    cuit = re.sub(r"\D", "", cuit_municipio)
    return (
        len(cuit) == 11
        and cuit in re.sub(r"\D", "", concepto)
        and bool(_ENTRE_CUENTAS.search(texto))
    )


def sugerir_tipo(
    concepto: str, importe_con_signo: Decimal, cuit_municipio: str = ""
) -> Tipo | None:
    """Tipo de movimiento probable para registrar en el libro un renglón del banco.

    Es solo una sugerencia para el formulario: Tesorería elige. Los débitos solo pueden ser
    «débito del banco»; una transferencia entre cuentas propias no se sugiere (va por otro lado).
    """
    if transferencia_propia(concepto, cuit_municipio):
        return None
    if importe_con_signo < 0:
        return Tipo.DEBITO_BANCARIO
    texto = _normalizar(concepto)
    return next((t for patron, t in _SUGERENCIAS if patron.search(texto)), None)


# Para buscar agrupamientos se prueban combinaciones de hasta este tamaño, entre no más de esta
# cantidad de candidatos (para que la búsqueda sea rápida). Lo que no entra se agrupa a mano.
GRUPO_MAXIMO = 4
CANDIDATOS_MAXIMOS = 25


# Con el mismo nombre (proveedor) los candidatos son pocos: se prueban grupos más grandes.
NOMBRADOS_MAXIMOS = 12


def _unica_combinacion(
    objetivo: Decimal, candidatos: list[Candidato], tamano_maximo: int = GRUPO_MAXIMO
) -> list[Candidato] | None:
    """La única combinación de 2 a `tamano_maximo` candidatos que suma exactamente `objetivo`.

    Si hay más de una (o ninguna), None: un agrupamiento dudoso no se propone.
    """
    if len(candidatos) < 2 or len(candidatos) > CANDIDATOS_MAXIMOS:
        return None
    encontrada: list[Candidato] | None = None
    for tamano in range(2, min(tamano_maximo, len(candidatos)) + 1):
        for combo in combinations(candidatos, tamano):
            if sum((c.importe for c in combo), Decimal("0")) == objetivo:
                if encontrada is not None:
                    return None
                encontrada = list(combo)
    return encontrada


def proponer_grupos(
    renglones: list[Candidato], movimientos: list[Candidato], tolerancia_dias: int
) -> list[tuple[list[object], list[object]]]:
    """Agrupamientos sin ambigüedad, para lo que quedó suelto después de los pares.

    Primero un renglón del banco con varios movimientos del libro del mismo proveedor (el banco
    debita en uno solo varios pagos), después cualquier renglón con varios movimientos y por
    último varios renglones con un movimiento (por ejemplo, un depósito que el banco acredita en
    partes). Mismo signo, fechas a no más de `tolerancia_dias` y suma exacta,
    con una sola combinación posible.
    """
    grupos: list[tuple[list[object], list[object]]] = []
    usados_r: set[object] = set()
    usados_m: set[object] = set()

    def cerca(a: Candidato, b: Candidato) -> bool:
        return abs((a.fecha - b.fecha).days) <= tolerancia_dias

    def parte(a: Candidato, total: Candidato) -> bool:
        return (a.importe > 0) == (total.importe > 0) and abs(a.importe) < abs(total.importe)

    # Un débito del banco por varios pagos al mismo proveedor: el nombre del detalle del banco
    # acota los candidatos a los movimientos del libro de ese proveedor.
    for r in sorted(renglones, key=lambda x: (x.fecha, str(x.id))):
        libres = [m for m in movimientos if m.id not in usados_m and parte(m, r) and cerca(m, r)]
        nombrados = _por_nombre(r, libres)
        if not 2 <= len(nombrados) <= NOMBRADOS_MAXIMOS:
            continue
        combo = _unica_combinacion(r.importe, nombrados, len(nombrados))
        if combo:
            usados_r.add(r.id)
            usados_m.update(m.id for m in combo)
            grupos.append(([r.id], [m.id for m in combo]))
    for r in sorted(renglones, key=lambda x: (x.fecha, str(x.id))):
        if r.id in usados_r:
            continue
        libres = [m for m in movimientos if m.id not in usados_m and parte(m, r) and cerca(m, r)]
        combo = _unica_combinacion(r.importe, libres)
        if combo:
            usados_r.add(r.id)
            usados_m.update(m.id for m in combo)
            grupos.append(([r.id], [m.id for m in combo]))
    for m in sorted(movimientos, key=lambda x: (x.fecha, str(x.id))):
        if m.id in usados_m:
            continue
        sueltos = [r for r in renglones if r.id not in usados_r and parte(r, m) and cerca(r, m)]
        combo = _unica_combinacion(m.importe, sueltos)
        if combo:
            usados_m.add(m.id)
            usados_r.update(r.id for r in combo)
            grupos.append(([r.id for r in combo], [m.id]))
    return grupos


def validar_grupo(importes_renglones: list[Decimal], importes_movimientos: list[Decimal]) -> None:
    """Un grupo: al menos uno de cada lado, nunca varios con varios, y suman lo mismo."""
    if not importes_renglones or not importes_movimientos:
        raise BancoInvalido("Elegí al menos un renglón del extracto y un movimiento del libro.")
    if len(importes_renglones) > 1 and len(importes_movimientos) > 1:
        raise BancoInvalido(
            "Se concilia un renglón con varios movimientos, o varios renglones con un "
            "movimiento; no varios con varios. Separalos en grupos."
        )
    banco = sum(importes_renglones, Decimal("0"))
    libro = sum(importes_movimientos, Decimal("0"))
    if banco != libro:
        raise BancoInvalido(
            f"No suman lo mismo: el banco dice {formatear_pesos(banco)} y el libro "
            f"{formatear_pesos(libro)}. Si es otro importe, registrá la diferencia."
        )


@dataclass(frozen=True, slots=True)
class Resumen:
    """Saldo del libro − ingresos pendientes + egresos pendientes − diferencias de los canales
    = saldo del extracto."""

    saldo_libro: Decimal
    ingresos_pendientes: Decimal  # en el libro, todavía no en el banco (depósitos en tránsito)
    egresos_pendientes: Decimal  # en el libro, todavía no en el banco (cheques no debitados)
    saldo_ajustado: Decimal
    saldo_extracto: Decimal
    diferencia: Decimal
    renglones_extracto: Decimal  # saldo inicial + renglones del extracto
    extracto_cuadra: bool  # saldo inicial del extracto + renglones = saldo final
    # Cobros por canal conciliados por total del mes: lo que el libro tiene de más que el banco
    # (cobrado y todavía no acreditado, o comisión descontada), acumulado de este mes y los
    # anteriores.
    diferencias_canal: Decimal = Decimal("0.00")

    @property
    def concilia(self) -> bool:
        return self.diferencia == 0 and self.extracto_cuadra


def resumir(
    *,
    saldo_libro: Decimal,
    ingresos_pendientes: Decimal,
    egresos_pendientes: Decimal,
    saldo_inicial_extracto: Decimal,
    suma_renglones: Decimal,
    saldo_final_extracto: Decimal,
    diferencias_canal: Decimal = Decimal("0"),
) -> Resumen:
    ajustado = importe(saldo_libro - ingresos_pendientes + egresos_pendientes - diferencias_canal)
    calculado = importe(saldo_inicial_extracto + suma_renglones)
    return Resumen(
        saldo_libro=importe(saldo_libro),
        ingresos_pendientes=importe(ingresos_pendientes),
        egresos_pendientes=importe(egresos_pendientes),
        saldo_ajustado=ajustado,
        saldo_extracto=importe(saldo_final_extracto),
        diferencia=importe(saldo_final_extracto - ajustado),
        renglones_extracto=calculado,
        extracto_cuadra=calculado == importe(saldo_final_extracto),
        diferencias_canal=importe(diferencias_canal),
    )
