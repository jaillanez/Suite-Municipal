"""Pase de Habilitaciones de comercio: suite-tarjeta → 1908.

Qué se copia (tablas de suite-tarjeta → esquema ``habilitaciones`` de 1908):
- parámetros ``hab_*`` y plantilla del decreto → ``configuracion`` (se guarda lo anterior para
  poder volver atrás);
- ``tipo_documento`` → ``documento_requerido`` (si ya existe uno con el mismo nombre, se usa ese);
- rubros usados (requisitos, solicitudes y habilitaciones) → ``rubro``; ``requisito_rubro`` →
  ``requisito``;
- padrón, callejero con sus variantes, inspectores, rutas, visitas y fotos: ver ``comercio.py``;
- ``solicitud`` + ``solicitud_documento`` (con los archivos) + ``solicitud_evento`` →
  ``solicitud``, ``solicitud_archivo`` y ``solicitud_historial``;
- ``habilitacion`` + ``habilitacion_evento`` → ``habilitacion`` y ``habilitacion_historial``;
  los resultados de inspección que quedaron en el historial → ``inspeccion``;
- ``decreto`` → ``decreto`` (según Comercio no hay; si aparece alguno se copia y se avisa).

El código SOL-… de cada solicitud sigue sirviendo: se guarda su huella (sha256), así que
``/habilitacion/seguimiento/SOL-XXXX-XXXX`` abre el trámite aunque 1908 renueve el enlace.
El código HAB-… de cada habilitación (el del QR del certificado) se conserva igual.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from municipal.modules.habilitaciones.domain import reglas
from municipal.pase import ejemplos
from municipal.pase.comercio import PaseComercio
from municipal.pase.comun import (
    Informe,
    Lote,
    Personas,
    ahora,
    borrable,
    contar,
    sha256,
    sha256_bytes,
    tipo_real,
)

ZONA = ZoneInfo("America/Argentina/San_Juan")
H = "habilitaciones"
MAX_ARCHIVO = 8 * 1024 * 1024

T_DOC = borrable("habilitaciones.documento_requerido", H, "documento_requerido")
T_RUBRO = borrable("habilitaciones.rubro", H, "rubro")
T_REQ = borrable("habilitaciones.requisito", H, "requisito")
T_SOL = borrable("habilitaciones.solicitud", H, "solicitud")
T_ARCH = borrable("habilitaciones.solicitud_archivo", H, "solicitud_archivo")
T_HSOL = borrable("habilitaciones.solicitud_historial", H, "solicitud_historial")
T_HAB = borrable("habilitaciones.habilitacion", H, "habilitacion")
T_HHAB = borrable("habilitaciones.habilitacion_historial", H, "habilitacion_historial")
T_INSP = borrable("habilitaciones.inspeccion", H, "inspeccion")
T_DEC = borrable("habilitaciones.decreto", H, "decreto")

# Parámetro de suite-tarjeta → columna de la configuración de 1908.
PARAMETROS = {
    "hab_provisoria_dias": ("provisoria_dias", int),
    "hab_permite_prorroga": ("permite_prorroga", "bool"),
    "hab_prorroga_dias": ("prorroga_dias", int),
    "hab_max_prorrogas": ("max_prorrogas", int),
    "hab_al_vencer_caduca": ("al_vencer_caduca", "bool"),
    "hab_inspeccion_obligatoria": ("inspeccion_obligatoria", "bool"),
    "hab_dias_subsanar": ("dias_subsanar", int),
    "hab_definitiva_vence": ("definitiva_vence", "bool"),
    "hab_definitiva_vigencia_dias": ("definitiva_vigencia_dias", int),
    "hab_aviso_previo_dias": ("aviso_previo_dias", int),
}
GUARDADOS = ("PROVISORIA", "CON_OBSERVACIONES", "DEFINITIVA", "SIN_EFECTO")


def _bool(valor: str) -> bool:
    return str(valor).strip().lower() in {"true", "1", "si", "sí", "yes", "t"}


def _dia(instante: datetime | None) -> date | None:
    return instante.astimezone(ZONA).date() if instante else None


class PaseHabilitaciones:
    def __init__(
        self,
        origen: psycopg.Connection[Any],
        destino: psycopg.Connection[Any],
        lote: Lote,
        archivos: Path,
        enlace_dias: int,
        *,
        sin_decretos: bool = False,
    ) -> None:
        # Filas con nombre (namedtuple_row): se tratan como Any para leer columnas sin ceremonia.
        self.o: Any = origen
        self.d: Any = destino
        self.lote = lote
        self.archivos = archivos
        self.enlace_dias = enlace_dias
        self.inf = Informe("Habilitaciones")
        self.personas = Personas(origen)
        self.restaurar: list[dict[str, Any]] = []
        self.correlativo_inicial: dict[int, int | None] = {}
        self.comercio = PaseComercio(
            origen, destino, lote, archivos, self.inf, self.personas, self.restaurar
        )
        self.docs: dict[str, uuid.UUID] = {}
        self.sol: dict[str, uuid.UUID] = {}
        self.hab: dict[str, uuid.UUID] = {}
        self.sol_con_habilitacion: set[uuid.UUID] = set()
        self.sin_decretos = sin_decretos
        self.hab_excluidas: set[str] = set()
        self.sol_excluidas: set[str] = set()

    # --- orquestación ---------------------------------------------------------------------------

    def correr(self) -> Informe:
        # Tabla de suite-tarjeta → tabla de 1908 (el informe las muestra lado a lado).
        for tabla_origen, tabla_destino in (
            ("solicitud", "solicitud"),
            ("solicitud_documento", "solicitud_archivo"),
            ("solicitud_evento", "solicitud_historial"),
            ("tipo_documento", "documento_requerido"),
            ("habilitacion", "habilitacion"),
            ("habilitacion_evento", "habilitacion_historial"),
            ("decreto", "decreto"),
            ("requisito_rubro", "requisito"),
        ):
            self.inf.origen[tabla_destino] = contar(self.o, tabla_origen)
        self.inf.origen["inspeccion"] = (
            self.o.execute(
                "SELECT count(*) AS n FROM habilitacion_evento "
                "WHERE motivo LIKE 'Inspección conforme%' OR motivo LIKE 'Inspección no conforme%'"
            )
            .fetchone()
            .n
        )
        self._excluir()
        self._configuracion()
        self._documentos()
        self._rubros_y_requisitos()
        self.comercio.antes()
        self._solicitudes()
        self._habilitaciones()
        self.comercio.despues(self.hab)
        self._cerrar_correlativos()
        self.verificar()
        self.comercio.verificar()
        self._parecen_de_prueba()
        return self.inf

    # --- configuración --------------------------------------------------------------------------

    def _configuracion(self) -> None:
        actual = self.d.execute(f"SELECT * FROM {H}.configuracion WHERE id = 1").fetchone()
        cambios: dict[str, Any] = {}
        for fila in self.o.execute("SELECT clave, valor FROM parametro WHERE clave LIKE 'hab_%'"):
            if fila.clave == "hab_provisoria_antes_de_inspeccion":
                if not _bool(fila.valor):
                    self.inf.aviso(
                        "En suite-tarjeta la provisoria se emitía DESPUÉS de la inspección "
                        "(hab_provisoria_antes_de_inspeccion = no). 1908 no tiene esa opción: "
                        "revisar con Comercio."
                    )
                continue
            if fila.clave not in PARAMETROS:
                self.inf.aviso(f"Parámetro de suite-tarjeta sin lugar en 1908: {fila.clave}")
                continue
            columna, tipo = PARAMETROS[fila.clave]
            cambios[columna] = _bool(fila.valor) if tipo == "bool" else int(fila.valor)
        plantilla = self.o.execute(
            "SELECT valor FROM config_texto WHERE clave = 'decreto_plantilla'"
        ).fetchone()
        version = self.o.execute(
            "SELECT valor FROM config_texto WHERE clave = 'decreto_version'"
        ).fetchone()
        # Solo si Comercio la cambió (la de fábrica es «v1»); si no, queda la de 1908.
        if plantilla and plantilla.valor.strip() and version and version.valor != "v1":
            texto = plantilla.valor.replace(" (inscripción {inscripcion})", "")
            try:
                reglas.validar_plantilla(texto)
            except reglas.HabilitacionInvalida:
                self.inf.aviso(
                    "La plantilla del decreto de suite-tarjeta usa datos que 1908 no tiene; "
                    "quedó la de 1908 (revisar en Habilitaciones → Configuración)."
                )
            else:
                if texto != actual.plantilla_decreto:
                    cambios["plantilla_decreto"] = texto
                    cambios["plantilla_version"] = actual.plantilla_version + 1
        cambios = {k: v for k, v in cambios.items() if getattr(actual, k) != v}
        if not cambios:
            return
        anterior = {k: getattr(actual, k) for k in cambios}
        columnas = ", ".join(f"{k} = %s" for k in cambios)
        self.d.execute(
            f"UPDATE {H}.configuracion SET {columnas}, actualizado_en = %s, "  # noqa: S608
            "actualizado_por = 'pase suite-tarjeta' WHERE id = 1",
            (*cambios.values(), ahora()),
        )
        self.restaurar.append(
            {
                "sql": f"UPDATE {H}.configuracion SET "
                + ", ".join(f"{k} = %s" for k in anterior)
                + " WHERE id = 1",
                "valores": list(anterior.values()),
            }
        )
        self.inf.copiado["configuracion (valores cambiados)"] = len(cambios)

    # --- catálogos ------------------------------------------------------------------------------

    def _existente(self, tabla: str, nombre: str) -> uuid.UUID | None:
        fila = self.d.execute(
            f"SELECT id FROM {H}.{tabla} WHERE lower(nombre) = lower(%s)",  # noqa: S608
            (nombre,),
        ).fetchone()
        return fila.id if fila else None

    def _documentos(self) -> None:
        for t in self.o.execute(
            "SELECT id, nombre, descripcion, orden, obligatorio, activo FROM tipo_documento "
            "ORDER BY orden"
        ).fetchall():
            nombre = t.nombre.strip()[:200]
            existente = self._existente("documento_requerido", nombre)
            if existente:
                self.docs[nombre.lower()] = existente
                self.inf.reutilizado["documento_requerido"] += 1
                continue
            nuevo = uuid.uuid4()
            self.d.execute(
                f"INSERT INTO {H}.documento_requerido (id, nombre, descripcion, obligatorio, "
                "activo, orden) VALUES (%s, %s, %s, %s, %s, %s)",
                (nuevo, nombre, (t.descripcion or "")[:300], t.obligatorio, t.activo, t.orden),
            )
            self.lote.anotar(T_DOC, nuevo, t.id)
            self.docs[nombre.lower()] = nuevo
            self.inf.copiado["documento_requerido"] += 1

    def _rubro(self, nombre: str) -> uuid.UUID | None:
        nombre = (nombre or "").strip()[:120]
        if not nombre:
            return None
        existente = self._existente("rubro", nombre)
        if existente:
            return existente
        nuevo = uuid.uuid4()
        self.d.execute(
            f"INSERT INTO {H}.rubro (id, nombre, activo) VALUES (%s, %s, true)", (nuevo, nombre)
        )
        self.lote.anotar(T_RUBRO, nuevo, f"rubro:{nombre.lower()}")
        self.inf.copiado["rubro"] += 1
        return nuevo

    def _rubros_y_requisitos(self) -> None:
        usados = self.o.execute(
            "SELECT DISTINCT trim(rubro) AS r FROM ("
            "SELECT rubro FROM requisito_rubro UNION ALL SELECT rubro FROM solicitud "
            "UNION ALL SELECT rubro FROM habilitacion) x WHERE trim(coalesce(rubro, '')) <> ''"
        ).fetchall()
        for u in usados:
            self._rubro(u.r)
        for r in self.o.execute(
            "SELECT id, rubro, tipo, texto, activo FROM requisito_rubro ORDER BY creado_en"
        ).fetchall():
            if self.lote.ya_copiado(T_REQ, r.id):
                self.inf.reutilizado["requisito"] += 1
                continue
            rubro_id = self._rubro(r.rubro)
            if rubro_id is None:
                self.inf.aviso("Un requisito de suite-tarjeta no tiene rubro y no se copió.")
                continue
            nuevo = uuid.uuid4()
            self.d.execute(
                f"INSERT INTO {H}.requisito (id, rubro_id, texto, activo) VALUES (%s, %s, %s, %s)",
                (nuevo, rubro_id, r.texto[:300], r.activo),
            )
            self.lote.anotar(T_REQ, nuevo, r.id)
            self.inf.copiado["requisito"] += 1

    # --- solicitudes ----------------------------------------------------------------------------

    def _numero(self, anio: int) -> int:
        if anio not in self.correlativo_inicial:
            fila = self.d.execute(
                f"SELECT ultimo FROM {H}.correlativo WHERE anio = %s FOR UPDATE", (anio,)
            ).fetchone()
            self.correlativo_inicial[anio] = fila.ultimo if fila else None
        return int(
            self.d.execute(
                f"INSERT INTO {H}.correlativo (anio, ultimo) VALUES (%s, 1) "
                "ON CONFLICT (anio) DO UPDATE SET ultimo = correlativo.ultimo + 1 "
                "RETURNING ultimo",
                (anio,),
            )
            .fetchone()
            .ultimo
        )

    def _cerrar_correlativos(self) -> None:
        for anio, inicial in self.correlativo_inicial.items():
            final = (
                self.d.execute(f"SELECT ultimo FROM {H}.correlativo WHERE anio = %s", (anio,))
                .fetchone()
                .ultimo
            )
            if inicial is None:
                sql = f"DELETE FROM {H}.correlativo WHERE anio = %s AND ultimo = %s"
                self.restaurar.append({"sql": sql, "valores": [anio, final]})
            else:
                sql = f"UPDATE {H}.correlativo SET ultimo = %s WHERE anio = %s AND ultimo = %s"
                self.restaurar.append({"sql": sql, "valores": [inicial, anio, final]})

    def _insertar_solicitud(self, datos: dict[str, Any], id_origen: object) -> uuid.UUID:
        nuevo = uuid.uuid4()
        anio = datos["presentada_en"].astimezone(ZONA).year
        datos = {"id": nuevo, "anio": anio, "numero": self._numero(anio)} | datos
        columnas = ", ".join(datos)
        marcas = ", ".join(["%s"] * len(datos))
        self.d.execute(
            f"INSERT INTO {H}.solicitud ({columnas}) VALUES ({marcas})",  # noqa: S608
            tuple(datos.values()),
        )
        self.lote.anotar(T_SOL, nuevo, id_origen)
        return nuevo

    def _historial(
        self, tabla: str, columna: str, id_padre: uuid.UUID, filas: list[Any], id_tabla: str
    ) -> None:
        for e in filas:
            nuevo = uuid.uuid4()
            self.d.execute(
                f"INSERT INTO {H}.{tabla} (id, {columna}, estado_anterior, estado_nuevo, "  # noqa: S608
                "detalle, por, fecha) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    nuevo,
                    id_padre,
                    (e.estado_anterior or "").upper()[:30],
                    (e.estado_nuevo or "").upper()[:30],
                    e.motivo or "",
                    self.personas.nombre(e.actor, e.actor_rol or ""),
                    e.creado_en,
                ),
            )
            self.lote.anotar(id_tabla, nuevo, e.id)
            self.inf.copiado[tabla] += 1

    def _nota_de_pase(
        self,
        tabla: str,
        columna: str,
        id_padre: uuid.UUID,
        estado: str,
        detalle: str,
        id_t: str,
        de: str = "",
    ) -> None:
        nuevo = uuid.uuid4()
        self.d.execute(
            f"INSERT INTO {H}.{tabla} (id, {columna}, estado_anterior, estado_nuevo, detalle, "  # noqa: S608
            "por, fecha) VALUES (%s, %s, %s, %s, %s, 'pase suite-tarjeta', %s)",
            (nuevo, id_padre, estado, estado, detalle, ahora()),
        )
        self.lote.anotar(id_t, nuevo, f"nota-pase:{de or id_padre}")

    def _solicitudes(self) -> None:
        vence = ahora() + timedelta(days=self.enlace_dias)
        for s in self.o.execute("SELECT * FROM solicitud ORDER BY creado_en, id").fetchall():
            if str(s.id) in self.sol_excluidas:
                continue
            ya = self.lote.ya_copiado(T_SOL, s.id)
            if ya:
                self.sol[str(s.id)] = uuid.UUID(ya)
                self.inf.reutilizado["solicitud"] += 1
                self._archivos(s.id, self.sol[str(s.id)], ya_estaba=True)
                continue
            dni = re.sub(r"\D", "", s.dni or "")
            nomenclatura = re.sub(r"\D", "", s.nomenclatura_catastral or "")
            extra = []
            if len(dni) > 10:
                self.inf.aviso("Una solicitud tiene un DNI de más de 10 dígitos: revisar a mano.")
                extra.append(f"DNI original: {s.dni}")
                dni = dni[:10]
            if len(nomenclatura) > 12:
                self.inf.aviso("Una solicitud tiene nomenclatura de más de 12 dígitos: revisar.")
                extra.append(f"Nomenclatura original: {s.nomenclatura_catastral}")
                nomenclatura = nomenclatura[:12]
            calle = (s.calle or "").strip()
            if (s.cardinal or "").strip().upper() not in ("", "SIN"):
                calle = f"{calle} ({s.cardinal.strip()})"
            nuevo = self._insertar_solicitud(
                {
                    "estado": s.estado.upper(),
                    "origen": "WEB" if s.origen == "web" else "MANUAL",
                    "titular_nombre": (s.propietario_nombre or "")[:120],
                    "titular_apellido": (s.propietario_apellido or "")[:120],
                    "dni": dni,
                    "razon_social": s.razon_social or "",
                    "nombre_fantasia": s.nombre_fantasia or "",
                    "calle": calle[:200],
                    "numero_puerta": (s.numero or "")[:20],
                    "nomenclatura_catastral": nomenclatura,
                    "rubro": s.rubro or "",
                    "telefono": s.telefono or "",
                    "email": s.email or "",
                    "motivo": s.falta_detalle or "",
                    "tomada_por": self.personas.nombre(s.tomada_por) if s.tomada_por else "",
                    "tomada_en": s.tomada_en,
                    "enlace_hash": sha256(secrets.token_urlsafe(32)),
                    "enlace_vence_en": vence,
                    "codigo_hash": sha256(s.codigo.strip().upper()),
                    "codigo_vence_en": vence,
                    "presentada_en": s.creado_en,
                    "actualizado_en": s.actualizado_en,
                    "padron_id": self.comercio.padron_de(s.id_comercio),
                },
                s.id,
            )
            self.sol[str(s.id)] = nuevo
            self.inf.copiado["solicitud"] += 1
            eventos = self.o.execute(
                "SELECT * FROM solicitud_evento WHERE id_solicitud = %s ORDER BY creado_en, id",
                (s.id,),
            ).fetchall()
            self._historial("solicitud_historial", "solicitud_id", nuevo, eventos, T_HSOL)
            nota = f"Copiada de suite-tarjeta. Código de seguimiento: {s.codigo}."
            if extra:
                nota += " " + " ".join(extra)
            self._nota_de_pase(
                "solicitud_historial", "solicitud_id", nuevo, s.estado.upper(), nota, T_HSOL
            )
            self._archivos(s.id, nuevo)

    def _excluir(self) -> None:
        """Deja en suite-tarjeta el trámite entero (solicitud, papeles, habilitación y decreto) de
        las habilitaciones de ejemplo y, con ``sin_decretos``, de las que tienen decreto. No queda
        una solicitud aprobada sin habilitación. Lo que ya se copió no se toca."""
        filas = self.o.execute(
            "SELECT id, id_solicitud, observaciones = %s AS ejemplo FROM habilitacion h "
            "WHERE observaciones = %s OR (%s AND EXISTS "
            "(SELECT 1 FROM decreto d WHERE d.id_habilitacion = h.id))",
            (ejemplos.MARCA, ejemplos.MARCA, self.sin_decretos),
        ).fetchall()
        filas = [f for f in filas if self.lote.ya_copiado(T_HAB, f.id) is None]
        self.hab_excluidas = {str(f.id) for f in filas}
        self.comercio.hab_excluidas = self.hab_excluidas
        habs = [f.id for f in filas]
        for sol in {f.id_solicitud for f in filas if f.id_solicitud}:
            otra = self.o.execute(
                "SELECT 1 FROM habilitacion WHERE id_solicitud = %s AND NOT id = ANY(%s)",
                (sol, habs),
            ).fetchone()
            if otra is None and self.lote.ya_copiado(T_SOL, sol) is None:
                self.sol_excluidas.add(str(sol))
        sols = [uuid.UUID(s) for s in self.sol_excluidas]
        for tabla, sql, ids in (
            ("habilitacion", "habilitacion WHERE id = ANY(%s)", habs),
            ("habilitacion_historial", "habilitacion_evento WHERE id_habilitacion = ANY(%s)", habs),
            ("decreto", "decreto WHERE id_habilitacion = ANY(%s)", habs),
            (
                "inspeccion",
                "habilitacion_evento WHERE id_habilitacion = ANY(%s) AND "
                "(motivo LIKE 'Inspección conforme%%' OR motivo LIKE 'Inspección no conforme%%')",
                habs,
            ),
            ("solicitud", "solicitud WHERE id = ANY(%s)", sols),
            ("solicitud_archivo", "solicitud_documento WHERE id_solicitud = ANY(%s)", sols),
            ("solicitud_historial", "solicitud_evento WHERE id_solicitud = ANY(%s)", sols),
        ):
            cuantas = self.o.execute(f"SELECT count(*) AS n FROM {sql}", (ids,)).fetchone().n  # noqa: S608
            if cuantas:
                self.inf.excluido[tabla] = cuantas
        de_ejemplo = sum(f.ejemplo for f in filas)
        if de_ejemplo:
            self.inf.aviso(
                f"{de_ejemplo} habilitación(es) de ejemplo de suite-tarjeta no se copian."
            )
        if len(habs) > de_ejemplo:
            self.inf.aviso(
                f"{len(habs) - de_ejemplo} habilitación(es) con decreto de suite-tarjeta "
                f"y {len(sols)} solicitud(es) suyas quedaron afuera a pedido. "
                "Siguen en Riva+: se traen repitiendo el pase sin --sin-decretos."
            )

    def _ya_estaban(self, tabla: str, marca: str, ids: list[str]) -> list[str]:
        """Cuenta lo que ya trajo un pase anterior y devuelve lo que no está en 1908."""
        faltan = [i for i in ids if self.lote.ya_copiado(marca, i) is None]
        self.inf.reutilizado[tabla] += len(ids) - len(faltan)
        return faltan

    def _leer_papel(self, id_solicitud: uuid.UUID, id_doc: object) -> tuple[bytes, str] | None:
        """El contenido y el tipo de un papel, o None (con su aviso) si no se puede copiar."""
        ruta = self.archivos / "solicitud" / str(id_solicitud) / str(id_doc)
        if not ruta.is_file():
            self.inf.aviso(f"Falta el archivo de un papel en suite-tarjeta (documento {id_doc}).")
            self.inf.copiado["solicitud_archivo (sin archivo en suite-tarjeta)"] += 1
            return None
        datos = ruta.read_bytes()
        tipo = tipo_real(datos)
        if tipo is None or len(datos) > MAX_ARCHIVO:
            self.inf.aviso(f"Papel con formato o tamaño no aceptado (documento {id_doc}).")
            self.inf.copiado["solicitud_archivo (no aceptado)"] += 1
            return None
        return datos, tipo

    def _archivos(
        self, id_origen: uuid.UUID, id_destino: uuid.UUID, ya_estaba: bool = False
    ) -> None:
        """Los papeles de una solicitud. Si la solicitud ``ya_estaba`` en 1908, solo los que el
        titular sumó después: el estado que le puso Comercio no cambia."""
        docs = self.o.execute(
            "SELECT id, tipo, nombre_archivo, subido_en FROM solicitud_documento "
            "WHERE id_solicitud = %s ORDER BY subido_en, id",
            (id_origen,),
        ).fetchall()
        ultimo_por_tipo = {d.tipo.strip().lower(): d.id for d in docs}
        faltan = {str(d.id) for d in docs}
        if ya_estaba:
            faltan = set(self._ya_estaban("solicitud_archivo", T_ARCH, sorted(faltan)))
        sumados: list[str] = []
        primero = ""
        for d in docs:
            if str(d.id) not in faltan:
                continue
            # El que no se pudo copiar la primera vez vuelve a avisarse.
            leido = self._leer_papel(id_origen, d.id)
            if leido is None:
                continue
            datos, tipo = leido
            nuevo = uuid.uuid4()
            vigente = ultimo_por_tipo[d.tipo.strip().lower()] == d.id
            if ya_estaba:
                vigente = vigente and self._reemplaza(id_destino, d.tipo, d.subido_en)
                sumados.append(d.tipo.strip()[:200])
                primero = primero or str(d.id)
            self.d.execute(
                f"INSERT INTO {H}.solicitud_archivo (id, solicitud_id, documento_id, "
                "nombre_documento, nombre_archivo, tipo, tamano, contenido, vigente, subido_en, "
                "subido_por) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'suite-tarjeta')",
                (
                    nuevo,
                    id_destino,
                    self.docs.get(d.tipo.strip().lower()),
                    d.tipo.strip()[:200],
                    (d.nombre_archivo or "archivo")[:160],
                    tipo,
                    len(datos),
                    datos,
                    vigente,
                    d.subido_en,
                ),
            )
            self.lote.anotar(T_ARCH, nuevo, d.id)
            self.inf.copiado["solicitud_archivo"] += 1
            self.inf.archivos_bytes += len(datos)
        if sumados:
            estado = self.d.execute(
                f"SELECT estado FROM {H}.solicitud WHERE id = %s", (id_destino,)
            ).fetchone()
            self._nota_de_pase(
                "solicitud_historial",
                "solicitud_id",
                id_destino,
                estado.estado,
                f"El titular sumó papeles en suite-tarjeta: {', '.join(sumados)}.",
                T_HSOL,
                de=primero,  # un papel se copia una sola vez: no se repite
            )
            self.inf.aviso(
                f"Una solicitud que ya estaba en 1908 sumó {len(sumados)} papel(es): revisarla."
            )

    def _reemplaza(self, id_solicitud: uuid.UUID, papel: str, subido_en: datetime) -> bool:
        """Si el papel que llega pasa a ser el que vale. No, cuando en 1908 ya hay uno posterior;
        si lo es, el anterior queda como historial, igual que al subirlo en 1908."""
        filas = self.d.execute(
            f"SELECT id, subido_en FROM {H}.solicitud_archivo WHERE solicitud_id = %s AND vigente "
            "AND (documento_id = %s OR lower(trim(nombre_documento)) = %s)",
            (id_solicitud, self.docs.get(papel.strip().lower()), papel.strip()[:200].lower()),
        ).fetchall()
        if any(f.subido_en > subido_en for f in filas):
            return False
        for f in filas:
            sql = f"UPDATE {H}.solicitud_archivo SET vigente = %s WHERE id = %s"  # noqa: S608
            self.d.execute(sql, (False, f.id))
            self.restaurar.append({"sql": sql, "valores": [True, str(f.id)]})
        return True

    # --- habilitaciones -------------------------------------------------------------------------

    def _solicitud_de_reemplazo(self, h: Any) -> uuid.UUID:
        """1908 exige una solicitud por habilitación; si en suite-tarjeta no había, se crea una
        aprobada que lo dice, con lo que se sabe de la habilitación."""
        return self._insertar_solicitud(
            {
                "estado": "APROBADA",
                "origen": "MANUAL",
                "titular_nombre": "",
                "titular_apellido": "",
                "dni": "",
                "razon_social": "",
                "nombre_fantasia": (h.nombre or "")[:200],
                "calle": (h.domicilio or "")[:200],
                "numero_puerta": "",
                "nomenclatura_catastral": "",
                "rubro": h.rubro or "",
                "telefono": "",
                "email": "",
                "motivo": "Habilitación cargada en suite-tarjeta sin solicitud web.",
                "tomada_por": "",
                "tomada_en": None,
                "enlace_hash": sha256(secrets.token_urlsafe(32)),
                "enlace_vence_en": ahora(),
                "presentada_en": h.creado_en,
                "actualizado_en": h.creado_en,
            },
            f"reemplazo:{h.id}",
        )

    def _estado_guardable(self, h: Any, eventos: list[Any]) -> str:
        estado = str(h.estado).upper()
        if estado in GUARDADOS:
            return estado
        # vencida / caducada: 1908 las calcula sola por fecha; se guarda el último estado real.
        for e in reversed(eventos):
            anterior = (e.estado_anterior or "").upper()
            if anterior in GUARDADOS:
                return anterior
        return "PROVISORIA"

    def _habilitaciones(self) -> None:
        cambiadas = 0
        for h in self.o.execute("SELECT * FROM habilitacion ORDER BY creado_en, id").fetchall():
            if str(h.id) in self.hab_excluidas:
                continue
            ya = self.lote.ya_copiado(T_HAB, h.id)
            if ya:
                self.hab[str(h.id)] = uuid.UUID(ya)
                self.inf.reutilizado["habilitacion"] += 1
                self._actos_ya_copiados(h.id)
                continue
            eventos = self.o.execute(
                "SELECT * FROM habilitacion_evento WHERE id_habilitacion = %s "
                "ORDER BY creado_en, id",
                (h.id,),
            ).fetchall()
            sol = self.sol.get(str(h.id_solicitud)) if h.id_solicitud else None
            if sol is None or sol in self.sol_con_habilitacion:
                if sol is not None:
                    self.inf.aviso(
                        "Una solicitud tenía dos habilitaciones; la segunda queda aparte."
                    )
                sol = self._solicitud_de_reemplazo(h)
                self.inf.copiado["solicitud (de reemplazo)"] += 1
            self.sol_con_habilitacion.add(sol)
            estado = self._estado_guardable(h, eventos)
            if estado != h.estado.upper():
                cambiadas += 1
            if not reglas.codigo_valido(h.codigo_verificacion):
                self.inf.aviso("Un código de verificación no tiene el formato HAB-XXXX-XXXX.")
            definitiva = next(
                (_dia(e.creado_en) for e in eventos if e.estado_nuevo == "definitiva"), None
            )
            if estado == "DEFINITIVA" and definitiva is None:
                definitiva = _dia(h.actualizado_en)
            nuevo = uuid.uuid4()
            self.d.execute(
                f"INSERT INTO {H}.habilitacion (id, codigo, estado, solicitud_id, nombre, rubro, "
                "domicilio, provisoria_en, definitiva_en, vence_el, prorrogas_usadas, "
                "observaciones, subsanar_hasta, inspeccion_conforme, creada_en, actualizado_en, "
                "padron_id, inspeccion_pedida_en) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, "
                "%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    nuevo,
                    h.codigo_verificacion.strip().upper(),
                    estado,
                    sol,
                    (h.nombre or "")[:200],
                    (h.rubro or "")[:120],
                    (h.domicilio or "")[:240],
                    h.emitida_en,
                    definitiva if estado == "DEFINITIVA" else None,
                    h.vence_el,
                    h.prorrogas_usadas,
                    h.observaciones or "",
                    h.subsanar_hasta,
                    h.inspeccion_conforme,
                    h.creado_en,
                    h.actualizado_en,
                    self.comercio.padron_de(h.id_comercio_padron)
                    or self.comercio.padron_de(h.id_comercio),
                    self._inspeccion_pedida(h, estado),
                ),
            )
            self.hab[str(h.id)] = nuevo
            self.lote.anotar(T_HAB, nuevo, h.id)
            self.inf.copiado["habilitacion"] += 1
            self._historial("habilitacion_historial", "habilitacion_id", nuevo, eventos, T_HHAB)
            nota = "Copiada de suite-tarjeta."
            if estado != h.estado.upper():
                nota += f" Allá figuraba «{h.estado}»; 1908 lo calcula por la fecha."
            self._nota_de_pase(
                "habilitacion_historial", "habilitacion_id", nuevo, estado, nota, T_HHAB
            )
            self._inspecciones(h, nuevo, eventos)
            self._decretos(h, nuevo)
        if cambiadas:
            self.inf.aviso(
                f"{cambiadas} habilitación(es) figuraban vencidas o caducadas: 1908 lo vuelve a "
                "calcular con la fecha de vencimiento (no se pierde)."
            )

    def _actos_ya_copiados(self, id_origen: uuid.UUID) -> None:
        """Los decretos y las inspecciones de una habilitación que ya estaba en 1908."""
        decretos = self.o.execute(
            "SELECT id FROM decreto WHERE id_habilitacion = %s", (id_origen,)
        ).fetchall()
        self._ya_estaban("decreto", T_DEC, [str(d.id) for d in decretos])
        inspecciones = self.o.execute(
            "SELECT id FROM habilitacion_evento WHERE id_habilitacion = %s AND "
            "(motivo LIKE 'Inspección conforme%%' OR motivo LIKE 'Inspección no conforme%%')",
            (id_origen,),
        ).fetchall()
        self._ya_estaban("inspeccion", T_INSP, [f"inspeccion:{e.id}" for e in inspecciones])

    def _inspeccion_pedida(self, h: Any, estado: str) -> datetime | None:
        """Sigue pendiente si se pidió y nadie fue todavía. Si ya fueron y no dio conforme, en 1908
        se vuelve a pedir."""
        if not h.inspeccion_solicitada or h.inspeccion_conforme:
            return None
        if estado not in ("PROVISORIA", "CON_OBSERVACIONES"):
            return None
        hecha = self.o.execute(
            "SELECT 1 FROM parada_ruta WHERE id_habilitacion = %s AND resultado IS NOT NULL",
            (h.id,),
        ).fetchone()
        instante: datetime = h.actualizado_en
        return None if hecha else instante

    def _inspector(self, id_hab: uuid.UUID) -> str:
        fila = self.o.execute(
            "SELECT r.id_inspector FROM parada_ruta p JOIN relevamiento r "
            "ON r.id = p.id_relevamiento WHERE p.id_habilitacion = %s "
            "ORDER BY p.marcada_en DESC NULLS LAST LIMIT 1",
            (id_hab,),
        ).fetchone()
        if fila is None:
            return "Inspector (suite-tarjeta)"
        return self.personas.nombre(fila.id_inspector)

    def _inspecciones(self, h: Any, id_hab: uuid.UUID, eventos: list[Any]) -> None:
        for e in eventos:
            motivo = e.motivo or ""
            if motivo.startswith("Inspección conforme"):
                conforme = True
            elif motivo.startswith("Inspección no conforme"):
                conforme = False
            else:
                continue
            nuevo = uuid.uuid4()
            self.d.execute(
                f"INSERT INTO {H}.inspeccion (id, habilitacion_id, fecha, inspector, conforme, "
                "observaciones, acta_nombre, acta_tipo, acta, registrada_por, registrada_en) "
                "VALUES (%s, %s, %s, %s, %s, %s, '', '', NULL, %s, %s)",
                (
                    nuevo,
                    id_hab,
                    _dia(e.creado_en),
                    self._inspector(h.id)[:120],
                    conforme,
                    motivo,
                    self.personas.nombre(e.actor, e.actor_rol or ""),
                    e.creado_en,
                ),
            )
            self.lote.anotar(T_INSP, nuevo, f"inspeccion:{e.id}")
            self.inf.copiado["inspeccion"] += 1

    def _decretos(self, h: Any, id_hab: uuid.UUID) -> None:
        decretos = self.o.execute(
            "SELECT * FROM decreto WHERE id_habilitacion = %s ORDER BY creado_en", (h.id,)
        ).fetchall()
        mapa: dict[str, uuid.UUID] = {}
        for dec in decretos:
            nuevo = uuid.uuid4()
            version = int(re.sub(r"\D", "", dec.texto_version or "") or 1)
            self.d.execute(
                f"INSERT INTO {H}.decreto (id, habilitacion_id, tipo, anio, numero, fecha, "
                "firmante, texto, plantilla_version, deja_sin_efecto_id, registrado_por, "
                "registrado_en) VALUES (%s, %s, 'OTORGA', %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    nuevo,
                    id_hab,
                    dec.anio,
                    dec.numero,
                    dec.fecha,
                    dec.firmante[:200],
                    dec.texto,
                    version,
                    mapa.get(str(dec.deja_sin_efecto_a)) if dec.deja_sin_efecto_a else None,
                    self.personas.nombre(dec.emitido_por) if dec.emitido_por else "",
                    dec.creado_en,
                ),
            )
            mapa[str(dec.id)] = nuevo
            self.lote.anotar(T_DEC, nuevo, dec.id)
            self.inf.copiado["decreto"] += 1
        if decretos:
            self.inf.aviso(
                f"Se copiaron {len(decretos)} decreto(s) de habilitación: Comercio dijo que no "
                "había. Revisarlos a mano."
            )

    def _parecen_de_prueba(self) -> None:
        """Se copian igual (nadie borra historia por suposición), pero se avisa cuáles son."""
        filas = self.d.execute(
            f"SELECT s.numero, s.anio FROM {H}.solicitud s JOIN pase.registro r "
            "ON r.id_destino = s.id::text AND r.tabla = %s WHERE r.lote_id = %s AND "
            "concat_ws(' ', s.razon_social, s.nombre_fantasia, s.titular_nombre, "
            "s.titular_apellido) ~* '\\m(prueba|demo|test|ejemplo)\\M' "
            "ORDER BY s.anio, s.numero",
            (T_SOL, self.lote.id),
        ).fetchall()
        if filas:
            numeros = ", ".join(f"{f.numero}/{f.anio}" for f in filas)
            self.inf.aviso(f"Solicitudes que parecen de prueba (se copiaron igual): {numeros}.")

    # --- verificación ---------------------------------------------------------------------------

    def verificar(self) -> None:
        """Controles que tienen que dar bien para encender 1908."""
        esperado = {
            "solicitud": self.inf.origen["solicitud"],
            "habilitacion": self.inf.origen["habilitacion"],
            "solicitud_historial": self.inf.origen["solicitud_historial"],
            "habilitacion_historial": self.inf.origen["habilitacion_historial"],
            "decreto": self.inf.origen["decreto"],
            "inspeccion": self.inf.origen["inspeccion"],
            "solicitud_archivo": self.inf.origen["solicitud_archivo"],
        }
        for tabla, cantidad in esperado.items():
            tiene = self.inf.copiado.get(tabla, 0) + self.inf.reutilizado.get(tabla, 0)
            if tabla == "solicitud_archivo":  # los que no se pudieron copiar ya tienen su aviso
                tiene += sum(
                    n for k, n in self.inf.copiado.items() if k.startswith("solicitud_archivo (")
                )
            if tabla.endswith("historial"):
                tiene = (
                    self.d.execute(
                        "SELECT count(*) AS n FROM pase.registro WHERE tabla = %s "
                        "AND id_origen NOT LIKE 'nota-pase:%%'",
                        (f"habilitaciones.{tabla}",),
                    )
                    .fetchone()
                    .n
                )
            tiene += self.inf.excluido.get(tabla, 0)
            if tiene != cantidad:
                self.inf.error(f"{tabla}: en suite-tarjeta hay {cantidad} y en 1908 {tiene}.")
        # Cada código HAB y SOL de suite-tarjeta abre lo mismo en 1908.
        for h in self.o.execute("SELECT id, codigo_verificacion FROM habilitacion").fetchall():
            if str(h.id) in self.hab_excluidas:
                continue
            ok = self.d.execute(
                f"SELECT 1 FROM {H}.habilitacion WHERE codigo = %s",
                (h.codigo_verificacion.strip().upper(),),
            ).fetchone()
            if not ok:
                self.inf.error("Un código de verificación de suite-tarjeta no está en 1908.")
        for s in self.o.execute("SELECT id, codigo FROM solicitud").fetchall():
            if str(s.id) in self.sol_excluidas:
                continue
            ok = self.d.execute(
                f"SELECT 1 FROM {H}.solicitud WHERE codigo_hash = %s",
                (sha256(s.codigo.strip().upper()),),
            ).fetchone()
            if not ok:
                self.inf.error("Un código de seguimiento SOL de suite-tarjeta no abre en 1908.")
        # Cada archivo quedó igual, byte por byte (huella sha256 calculada por la base).
        for f in self.d.execute(
            "SELECT r.id_origen, a.solicitud_id, encode(sha256(a.contenido), 'hex') AS huella "
            f"FROM pase.registro r JOIN {H}.solicitud_archivo a ON a.id::text = r.id_destino "
            "WHERE r.lote_id = %s AND r.tabla = %s",
            (self.lote.id, T_ARCH),
        ).fetchall():
            doc = self.o.execute(
                "SELECT id_solicitud FROM solicitud_documento WHERE id = %s", (f.id_origen,)
            ).fetchone()
            ruta = self.archivos / "solicitud" / str(doc.id_solicitud) / f.id_origen
            if sha256_bytes(ruta.read_bytes()) != f.huella:
                self.inf.error(f"El archivo del documento {f.id_origen} no quedó igual.")
