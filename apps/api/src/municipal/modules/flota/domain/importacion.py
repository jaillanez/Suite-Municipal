"""Importación desde planillas (padrón patrimonial y listado de la póliza del seguro), traída de
suite-tarjeta: sugerir qué columna corresponde a qué campo y convertir valores de planilla.

Leer el archivo (.xlsx, .xls o CSV) es infraestructura. Este módulo no importa SQLAlchemy ni
FastAPI.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

# campo -> palabras que suelen aparecer en el encabezado
CAMPOS_PATRIMONIAL: dict[str, tuple[str, ...]] = {
    "dominio": ("dominio", "patente", "placa", "matricula"),
    "tipo": ("tipo", "clase", "familia", "categoria"),
    "marca": ("marca",),
    "modelo": ("modelo",),
    "anio": ("ano", "anio", "modelo ano", "año"),
    "color": ("color",),
    "nro_motor": ("motor", "nro motor", "n motor"),
    "nro_chasis": ("chasis", "chasis nro", "serie", "vin"),
    "sede": ("sede", "corralon", "base", "deposito"),
    "area_asignada": ("area", "direccion", "secretaria", "dependencia"),
    "criticidad": ("criticidad", "prioridad"),
    "codigo_patrimonial": ("patrimonio", "inventario", "nro patrimonial", "legajo"),
}

CAMPOS_POLIZA: dict[str, tuple[str, ...]] = {
    "dominio": ("dominio", "patente", "placa"),
    "aseguradora": ("aseguradora", "compania", "compañia", "cia"),
    "poliza": ("poliza", "póliza", "nro poliza", "certificado"),
    "vigencia_hasta": ("vigencia hasta", "hasta", "vencimiento", "vto", "fin vigencia"),
    "marca": ("marca",),
    "modelo": ("modelo",),
    "anio": ("ano", "anio", "año"),
}

ETIQUETA_CAMPO: dict[str, str] = {
    "dominio": "Dominio (patente)",
    "tipo": "Tipo",
    "marca": "Marca",
    "modelo": "Modelo",
    "anio": "Año",
    "color": "Color",
    "nro_motor": "N.º de motor",
    "nro_chasis": "N.º de chasis",
    "sede": "Sede",
    "area_asignada": "Área asignada",
    "criticidad": "Criticidad",
    "codigo_patrimonial": "N.º patrimonial",
    "aseguradora": "Aseguradora",
    "poliza": "Póliza",
    "vigencia_hasta": "Vigencia hasta",
}


def clave(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", base.lower()).strip()


# Cómo suele escribirse el tipo en las planillas → código del tipo de fábrica.
_TIPOS: dict[str, str] = {
    "liviano": "LIVIANO",
    "auto": "LIVIANO",
    "automovil": "LIVIANO",
    "sedan": "LIVIANO",
    "camioneta": "LIVIANO",
    "pick up": "LIVIANO",
    "pickup": "LIVIANO",
    "utilitario": "LIVIANO",
    "furgon": "LIVIANO",
    "camion": "CAMION",
    "volcador": "CAMION",
    "regador": "CAMION",
    "compactador": "CAMION",
    "moto": "MOTO",
    "motocicleta": "MOTO",
    "ciclomotor": "MOTO",
    "bus": "BUS",
    "colectivo": "BUS",
    "minibus": "BUS",
    "omnibus": "BUS",
    "maquinaria": "MAQUINARIA",
    "maquina": "MAQUINARIA",
    "retroexcavadora": "MAQUINARIA",
    "motoniveladora": "MAQUINARIA",
    "pala cargadora": "MAQUINARIA",
    "tractor": "MAQUINARIA",
    "acoplado": "ACOPLADO",
    "semirremolque": "ACOPLADO",
    "batea": "ACOPLADO",
    "trailer": "ACOPLADO",
    "otro": "OTRO",
}


def tipo_unidad(texto: str) -> str | None:
    """Tipo de unidad desde el texto libre de una planilla («Camión», «Pick-up»…), o None."""
    k = clave(texto)
    if k in _TIPOS:
        return _TIPOS[k]
    primera = k.split(" ")[0] if k else ""
    return _TIPOS.get(primera)


def sugerir_mapeo(encabezados: list[str], campos: dict[str, tuple[str, ...]]) -> dict[str, str]:
    """{campo: encabezado} con la mejor coincidencia por nombre (la persona lo puede corregir).
    Una columna se asigna a un solo campo; gana la coincidencia exacta sobre la parcial."""
    usados: set[str] = set()
    mapeo: dict[str, str] = {}
    claves = {h: clave(h) for h in encabezados}
    for exacta in (True, False):
        for campo, alias in campos.items():
            if campo in mapeo:
                continue
            aliases = [clave(a) for a in (campo, *alias)]
            for h, k in claves.items():
                if h in usados or not k:
                    continue
                ok = k in aliases if exacta else any(a and a in k for a in aliases)
                if ok:
                    mapeo[campo] = h
                    usados.add(h)
                    break
    return mapeo


def fecha(valor: object) -> date | None:
    """Fecha de planilla: date/datetime, número de serie de Excel, «dd/mm/aaaa» o «aaaa-mm-dd»."""
    if valor is None or valor == "":
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    if re.fullmatch(r"\d{4,5}(\.\d+)?", texto):  # número de serie de Excel
        return date(1899, 12, 30) + timedelta(days=int(float(texto)))
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(texto, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Fecha ilegible: «{texto}».")


def fila_mapeada(fila: dict[str, str], mapeo: dict[str, str]) -> dict[str, str]:
    """{campo: valor} a partir de {encabezado: valor} y el mapeo {campo: encabezado}."""
    return {campo: fila.get(enc, "") for campo, enc in mapeo.items() if enc}
