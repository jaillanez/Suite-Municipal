"""Segunda mitad del pase de Comercio: callejero, padrón, inspectores, visitas y rutas.

Corre dentro del mismo lote y la misma transacción que ``habilitaciones``. Los identificadores de
suite-tarjeta se conservan (calle, comercio del padrón, ruta, parada, visita), así lo que ya está
en un celular o en un enlace sigue apuntando a lo mismo.

Qué NO se copia, y se avisa con la cantidad:
- rutas para sumar comercios a la tarjeta (``tipo = 'adhesion'``) y las visitas hechas en ellas;
- comercios a captar (prospectos): si una parada apunta a uno, quedan su nombre y su domicilio;
- las credenciales con QR: están firmadas por Riva+ y en 1908 se emiten de nuevo. La foto sí pasa;
- de los reclamos, solo los que ya están en una ruta de inspección, sin los datos de quien reclamó.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg

from municipal.modules.habilitaciones.domain import padron as reglas
from municipal.modules.habilitaciones.domain.callejero import nombre_normalizado
from municipal.pase import ejemplos
from municipal.pase.comun import (
    Informe,
    Lote,
    Personas,
    ahora,
    borrable,
    sha256_bytes,
    tipo_real,
)

H = "habilitaciones"
ZONA = ZoneInfo("America/Argentina/San_Juan")
OBJETO = "/api/v1/contenido/objeto/"
FOTO_MAX = 8 * 1024 * 1024
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
POSIBLE = "comercio a investigar"  # va en padron con posible_nuevo; se cuenta aparte
# Con el que suite-tarjeta arma los ids de su buscador de comercios (construir_busqueda.py).
NS_BUSCADOR = uuid.UUID("a7f3c2d1-9b8e-4a5f-6c7d-8e9f0a1b2c3d")

T_CALLE = borrable("habilitaciones.calle", H, "calle")
T_VAR = borrable("habilitaciones.calle_variante", H, "calle_variante")
T_PAD = borrable("habilitaciones.padron", H, "padron")
T_NOTA = borrable("habilitaciones.padron_nota", H, "padron_nota")
T_CAMBIO = borrable("habilitaciones.padron_cambio", H, "padron_cambio")
T_FPAD = borrable("habilitaciones.padron_foto", H, "padron_foto")
T_ITEM = borrable("habilitaciones.item_control", H, "item_control")
T_INSPECTOR = borrable("habilitaciones.inspector", H, "inspector")
T_VIS = borrable("habilitaciones.relevamiento", H, "relevamiento")
T_FVIS = borrable("habilitaciones.relevamiento_foto", H, "relevamiento_foto")
T_DER = borrable("habilitaciones.derivacion", H, "derivacion")
T_RUTA = borrable("habilitaciones.ruta", H, "ruta")
T_PARADA = borrable("habilitaciones.parada", H, "parada")

RESULTADOS = {"visitada", "no_estaba", "cerrado", "no_corresponde", "no_ubicada"}
DE_INSPECCION = (
    "SELECT id FROM ruta WHERE tipo = 'habilitacion' "
    f"AND creado_por IS DISTINCT FROM '{ejemplos.ACTOR}'"
)
# Visitas de inspección: todas, menos las que solo figuran en una ruta de adhesión a la tarjeta.
VISITAS = (
    "SELECT * FROM relevamiento v WHERE NOT EXISTS (SELECT 1 FROM parada_ruta p JOIN ruta r "
    "ON r.id = p.id_ruta WHERE p.id_relevamiento = v.id AND r.tipo <> 'habilitacion') "
    "OR EXISTS (SELECT 1 FROM parada_ruta p JOIN ruta r ON r.id = p.id_ruta "
    "WHERE p.id_relevamiento = v.id AND r.tipo = 'habilitacion')"
)


def _uuid(valor: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(valor))
    except ValueError:
        return None


def _instante(valor: object, si_falta: datetime) -> datetime:
    try:
        leido = datetime.fromisoformat(str(valor))
    except ValueError:
        return si_falta
    return leido if leido.tzinfo else leido.replace(tzinfo=UTC)


class PaseComercio:
    def __init__(
        self,
        origen: psycopg.Connection[Any],
        destino: psycopg.Connection[Any],
        lote: Lote,
        archivos: Path,
        informe: Informe,
        personas: Personas,
        restaurar: list[dict[str, Any]],
    ) -> None:
        self.o: Any = origen
        self.d: Any = destino
        self.lote = lote
        self.archivos = archivos
        self.inf = informe
        self.personas = personas
        self.restaurar = restaurar
        self.calle: dict[str, uuid.UUID] = {}
        self.padron: dict[str, uuid.UUID] = {}
        self.inspector: dict[str, uuid.UUID] = {}
        self.visita: dict[str, uuid.UUID] = {}
        self.hab_excluidas: set[str] = set()  # se quedan en suite-tarjeta a pedido
        # Lo que hay que desvincular antes de borrar, si se deshace este lote.
        self.soltar: list[dict[str, Any]] = []
        self.huellas: list[tuple[str, uuid.UUID, str]] = []  # tabla, id, sha256 del archivo

    def antes(self) -> None:
        self._callejero()
        self._padron()
        self._posibles()
        self._configuracion()
        self._control()
        self._inspectores()

    def despues(self, hab: dict[str, uuid.UUID]) -> None:
        self._visitas()
        self._rutas(hab)

    # --- ayudas ---------------------------------------------------------------------------------

    def _total(self, sql: str) -> int:
        return int(self.o.execute(f"SELECT count(*) AS n FROM ({sql}) x").fetchone().n)  # noqa: S608

    def _insertar(
        self,
        tabla: str,
        marca: str,
        id_origen: object,
        datos: dict[str, Any],
        contar_como: str = "",
    ) -> None:
        columnas = ", ".join(datos)
        marcas = ", ".join(["%s"] * len(datos))
        self.d.execute(
            f"INSERT INTO {H}.{tabla} ({columnas}) VALUES ({marcas})",  # noqa: S608
            tuple(datos.values()),
        )
        self.lote.anotar(marca, datos["id"], id_origen)
        self.inf.copiado[contar_como or tabla] += 1

    def _ya(self, tabla: str, marca: str, id_origen: object) -> uuid.UUID | None:
        ya = self.lote.ya_copiado(marca, id_origen)
        if ya is None:
            return None
        self.inf.reutilizado[tabla] += 1
        return uuid.UUID(ya)

    def _foto(self, tabla: str, clave: str) -> tuple[bytes, str] | None:
        """Los bytes de un archivo de suite-tarjeta, si está y es una imagen."""
        carpeta = self.archivos.resolve()
        ruta = (carpeta / clave).resolve()
        if not ruta.is_relative_to(carpeta) or not ruta.is_file():
            self.inf.aviso(f"Falta en suite-tarjeta el archivo de una foto ({tabla}).")
            self.inf.copiado[f"{tabla} (sin archivo en suite-tarjeta)"] += 1
            return None
        datos = ruta.read_bytes()
        tipo = tipo_real(datos)
        if tipo not in ("image/jpeg", "image/png", "image/webp") or len(datos) > FOTO_MAX:
            self.inf.aviso(f"Una foto tiene un formato o tamaño no aceptado ({tabla}).")
            self.inf.copiado[f"{tabla} (no aceptada)"] += 1
            return None
        self.inf.archivos_bytes += len(datos)
        return datos, tipo

    def padron_de(self, id_origen: object) -> uuid.UUID | None:
        """Del id del padrón o del id del buscador de suite-tarjeta al comercio copiado."""
        return self.padron.get(str(id_origen)) if id_origen else None

    # --- callejero ------------------------------------------------------------------------------

    def _normalizada(self, texto: str, guardada: str) -> str:
        # suite-tarjeta parte los nombres con ñ («muñoz» queda «mu oz»): se rehacen.
        return nombre_normalizado(texto) if "ñ" in texto.lower() else guardada

    def _callejero(self) -> None:
        self.inf.origen["calle"] = self._total("SELECT 1 FROM calle")
        self.inf.origen["calle_variante"] = self._total("SELECT 1 FROM calle_variante")
        for c in self.o.execute("SELECT * FROM calle ORDER BY nombre_canonico, id").fetchall():
            ya = self._ya("calle", T_CALLE, c.id)
            if ya:
                self.calle[str(c.id)] = ya
                continue
            nombre = c.nombre_canonico.strip()[:200]
            existente = self.d.execute(
                f"SELECT id FROM {H}.calle WHERE lower(nombre) = lower(%s) AND cardinal = %s",
                (nombre, c.cardinal),
            ).fetchone()
            if existente:
                self.calle[str(c.id)] = existente.id
                self.inf.reutilizado["calle"] += 1
                continue
            self._insertar(
                "calle",
                T_CALLE,
                c.id,
                {
                    "id": c.id,
                    "nombre": nombre,
                    "activa": True,
                    "nombre_normalizado": self._normalizada(nombre, c.nombre_normalizado),
                    "tipo_via": c.tipo_via,
                    "cardinal": c.cardinal,
                    "numero_min": c.numero_min,
                    "numero_max": c.numero_max,
                    "rango_aproximado": c.rango_aproximado,
                    "lat": c.lat,
                    "lon": c.lon,
                    "origen": c.origen,
                },
            )
            self.calle[str(c.id)] = c.id
        for v in self.o.execute("SELECT * FROM calle_variante ORDER BY id").fetchall():
            if self._ya("calle_variante", T_VAR, v.id):
                continue
            normalizada = self._normalizada(v.variante_original, v.variante_normalizada)
            if self.d.execute(
                f"SELECT 1 FROM {H}.calle_variante WHERE normalizada = %s", (normalizada,)
            ).fetchone():
                self.inf.reutilizado["calle_variante"] += 1
                continue
            quien = _uuid(v.confirmada_por)
            confirmada = self.personas.nombre(quien) if quien else v.confirmada_por
            self._insertar(
                "calle_variante",
                T_VAR,
                v.id,
                {
                    "id": v.id,
                    "calle_id": self.calle[str(v.id_calle)],
                    "normalizada": normalizada,
                    "original": v.variante_original or v.variante_normalizada,
                    "origen": v.origen,
                    "confirmada_por": confirmada,
                    "confirmada_en": v.confirmada_en,
                    "justificacion": v.justificacion,
                    "impacto": v.impacto,
                    "creada_en": v.creado_en,
                },
            )

    # --- padrón ---------------------------------------------------------------------------------

    def _padron(self) -> None:
        self.inf.origen["padron"] = self._total("SELECT 1 FROM padron_comercio")
        for tabla, columna in (
            ("padron_nota", "notas"),
            ("padron_cambio", "historial"),
            ("padron_foto", "fotos"),
        ):
            self.inf.origen[tabla] = self._total(
                f"SELECT jsonb_array_elements({columna}) FROM padron_comercio"  # noqa: S608
            )
        for c in self.o.execute("SELECT * FROM padron_comercio ORDER BY inscripcion").fetchall():
            destino = self._ya("padron", T_PAD, c.id)
            if destino is None:
                existente = self.d.execute(
                    f"SELECT id FROM {H}.padron WHERE inscripcion = %s", (c.inscripcion,)
                ).fetchone()
                if existente:
                    destino = existente.id
                    self.inf.reutilizado["padron"] += 1
                    self.inf.aviso(
                        "Una inscripción ya estaba en el padrón de 1908: quedan los datos de 1908."
                    )
                else:
                    self._comercio(c)
                    destino = c.id
                self._ficha(c, destino)
            else:
                for tabla, filas in (
                    ("padron_nota", c.notas),
                    ("padron_cambio", c.historial),
                    ("padron_foto", c.fotos),
                ):
                    if filas:
                        self.inf.reutilizado[tabla] += len(filas)
            self.padron[str(c.id)] = destino
            self.padron[str(uuid.uuid5(NS_BUSCADOR, f"padron:{c.id}"))] = destino

    def _comercio(self, c: Any) -> None:
        domicilio = c.domicilio_encontrado or c.domicilio_declarado
        cuit = "".join(x for x in (c.cuit or "") if x.isdigit())
        procedencia = {
            k: v if isinstance(v, dict) else {"fuente": str(v), "url": ""}
            for k, v in (c.origen_por_campo or {}).items()
        }
        self._insertar(
            "padron",
            T_PAD,
            c.id,
            {
                "id": c.id,
                "inscripcion": c.inscripcion,
                "cuit": cuit,
                "razon_social": c.razon_social,
                "nombre_titular": c.nombre_titular,
                "nombre_fantasia": c.nombre_fantasia,
                "rubro": c.rubro,
                "localidad": c.localidad,
                "domicilio_declarado": c.domicilio_declarado,
                "domicilio_encontrado": c.domicilio_encontrado,
                "revisar_domicilio": c.revisar_domicilio,
                "nomenclatura": c.nomenclatura_catastral or "",
                "nomenclatura_registrada_en": c.nomenclatura_catastral_registrada_en,
                "telefono": c.telefono,
                "lat": c.lat,
                "lon": c.lon,
                "instagram": c.instagram,
                "facebook": c.facebook,
                "web": c.web,
                "whatsapp": c.whatsapp,
                "investigado": c.estado_cruce == "ENRIQUECIDO",
                "posible_nuevo": c.posible_nuevo,
                "origen": c.origen,
                "procedencia": json.dumps(procedencia),
                "busqueda": reglas.texto_busqueda(
                    [
                        c.razon_social,
                        c.nombre_fantasia,
                        c.nombre_titular,
                        c.inscripcion,
                        cuit,
                        c.rubro,
                    ],
                    domicilio,
                ),
                "version": 1,
                "creado_en": c.creado_en,
                "actualizado_en": c.actualizado_en,
            },
        )

    # --- comercios a investigar (relevados en la calle o por internet, sin inscripción) -----------

    def _posibles(self) -> None:
        """Los relevados que no están unidos a un comercio del padrón. De captación no viene más:
        ni el embudo, ni las promociones, ni el CUIT (en suite-tarjeta era provisorio)."""
        relevados = self._total("SELECT 1 FROM prospecto")
        sueltos = self.o.execute(
            "SELECT p.* FROM prospecto p WHERE NOT EXISTS (SELECT 1 FROM padron_comercio c "
            "WHERE c.id_prospecto = p.id::text) ORDER BY p.id"
        ).fetchall()
        inscriptos = {
            str(c.inscripcion): c.id
            for c in self.o.execute("SELECT id, inscripcion FROM padron_comercio").fetchall()
        }
        filas = []
        repetidos = 0
        for p in sueltos:
            # suite-tarjeta guarda un solo relevado por inscripción. Si dos dieron con la misma, el
            # otro también es un comercio inscripto: queda anotado en esa ficha, no «a investigar».
            candidatos = p.candidatos_padron or [""]
            inscripto = inscriptos.get(str(candidatos[0]))
            if p.estado_padron == "INSCRIPTO" and inscripto is not None:
                repetidos += 1
                self._relevado_repetido(p, self.padron[str(inscripto)])
            else:
                filas.append(p)
        self.inf.origen[POSIBLE] = len(filas)
        if relevados > len(filas):
            self.inf.aviso(
                f"De {relevados} relevado(s), {relevados - len(sueltos)} ya están unidos a un "
                f"comercio del padrón y {repetidos} coinciden con uno que ya tenía otro relevado "
                "(quedan como nota en su ficha). No se repiten."
            )
        dudosos = 0
        for p in filas:
            dudosos += p.estado_padron != "NO_INSCRIPTO"
            ya = self.lote.ya_copiado(T_PAD, f"prospecto:{p.id}")
            if ya is None:
                self._posible(p)
            else:
                self.inf.reutilizado[POSIBLE] += 1
            destino = uuid.UUID(ya) if ya else p.id
            self.padron[str(uuid.uuid5(NS_BUSCADOR, f"prospecto:{p.id}"))] = destino
        if dudosos:
            self.inf.aviso(
                f"{dudosos} comercio(s) a investigar podrían ser uno ya inscripto: quedan marcados "
                "con una nota en su ficha."
            )

    def _relevado_repetido(self, p: Any, padron: uuid.UUID) -> None:
        marca = f"prospecto:{p.id}"
        self.padron[str(uuid.uuid5(NS_BUSCADOR, marca))] = padron
        if self.lote.ya_copiado(T_NOTA, marca):
            return
        datos = [p.nombre, p.rubro, p.direccion, p.telefono, p.web, p.instagram, p.facebook]
        texto = "También relevado en esta inscripción: " + ", ".join(d for d in datos if d) + "."
        self._insertar(
            "padron_nota",
            T_NOTA,
            marca,
            {
                "id": uuid.uuid4(),
                "padron_id": padron,
                "texto": texto,
                "por": "suite-tarjeta",
                "fecha": p.fecha_relevamiento,
            },
            contar_como="nota de otro relevado del mismo comercio",
        )

    def _posible(self, p: Any) -> None:
        campos = {"nombre": "nombre_fantasia", "direccion": "domicilio_encontrado"}
        procedencia = {
            campos.get(k, k): v if isinstance(v, dict) else {"fuente": str(v), "url": ""}
            for k, v in (p.origen_por_campo or {}).items()
        }
        self._insertar(
            "padron",
            T_PAD,
            f"prospecto:{p.id}",
            {
                "id": p.id,
                "inscripcion": f"CAP-{p.id}",  # la misma clave que usa suite-tarjeta
                "cuit": "",
                "razon_social": "",
                "nombre_titular": "",
                "nombre_fantasia": p.nombre,
                "rubro": p.rubro,
                "localidad": p.localidad[:80],
                "domicilio_declarado": "",
                "domicilio_encontrado": p.direccion,
                "revisar_domicilio": False,
                "nomenclatura": "",
                "telefono": p.telefono[:40],
                "lat": p.lat,
                "lon": p.lon,
                "instagram": p.instagram,
                "facebook": p.facebook,
                "web": p.web,
                "whatsapp": p.whatsapp[:40],
                "investigado": True,
                "posible_nuevo": True,
                "origen": "CAPTACION",
                "procedencia": json.dumps(procedencia),
                "busqueda": reglas.texto_busqueda([p.nombre, p.rubro], p.direccion),
                "version": 1,
                "creado_en": p.fecha_relevamiento,
                "actualizado_en": p.fecha_relevamiento,
            },
            contar_como=POSIBLE,
        )
        notas = []
        if p.estado_padron != "NO_INSCRIPTO":
            parecidos = ", ".join(str(c) for c in (p.candidatos_padron or [])[:5])
            notas.append(
                "Puede que ya esté inscripto: revisarlo antes de pedirle que se habilite."
                + (f" Inscripciones parecidas: {parecidos}." if parecidos else "")
            )
        if horarios := _horarios(p.horarios):
            notas.append(f"Horarios relevados: {horarios}.")
        for n, texto in enumerate(notas):
            self._insertar(
                "padron_nota",
                T_NOTA,
                f"prospecto:{p.id}:{n}",
                {
                    "id": uuid.uuid4(),
                    "padron_id": p.id,
                    "texto": texto,
                    "por": "suite-tarjeta",
                    "fecha": p.fecha_relevamiento,
                },
                contar_como="nota de comercio a investigar",
            )

    def _quien(self, valor: object) -> str:
        quien = _uuid(valor)
        return self.personas.nombre(quien) if quien else str(valor or "suite-tarjeta")[:120]

    def _ficha(self, c: Any, destino: uuid.UUID) -> None:
        for n, x in enumerate(c.notas or []):
            self._insertar(
                "padron_nota",
                T_NOTA,
                f"{c.id}:{n}",
                {
                    "id": uuid.uuid4(),
                    "padron_id": destino,
                    "texto": str(x.get("texto", "")),
                    "por": self._quien(x.get("por")),
                    "fecha": _instante(x.get("fecha"), c.actualizado_en),
                },
            )
        for n, x in enumerate(c.historial or []):
            self._insertar(
                "padron_cambio",
                T_CAMBIO,
                f"{c.id}:{n}",
                {
                    "id": uuid.uuid4(),
                    "padron_id": destino,
                    "accion": str(x.get("accion", ""))[:40],
                    "detalle": str(x.get("detalle", "")),
                    "por": self._quien(x.get("por")),
                    "fecha": _instante(x.get("fecha"), c.actualizado_en),
                },
            )
        for n, x in enumerate(c.fotos or []):
            url = str(x.get("url", ""))
            foto = self._foto("padron_foto", url.partition(OBJETO)[2] or url.lstrip("/"))
            if foto is None:
                continue
            nuevo = uuid.uuid4()
            self._insertar(
                "padron_foto",
                T_FPAD,
                f"{c.id}:{n}",
                {
                    "id": nuevo,
                    "padron_id": destino,
                    "tipo": foto[1],
                    "contenido": foto[0],
                    "quitada_por": "",
                    "por": self._quien(x.get("por")),
                    "fecha": _instante(x.get("fecha"), c.actualizado_en),
                },
            )
            self.huellas.append(("padron_foto", nuevo, sha256_bytes(foto[0])))

    # --- lista de control, descargo e inspectores -----------------------------------------------

    def _configuracion(self) -> None:
        actual = self.d.execute(f"SELECT * FROM {H}.configuracion WHERE id = 1").fetchone()
        cambios: dict[str, Any] = {
            f.clave: f.valor.strip()[:200]
            for f in self.o.execute(
                "SELECT clave, valor FROM config_texto WHERE clave IN "
                "('descargo_oficina', 'descargo_horario', 'descargo_contacto')"
            )
            if f.valor.strip()
        }
        horas = self.o.execute(
            "SELECT valor FROM parametro WHERE clave = 'sesion_inspector_offline_horas'"
        ).fetchone()
        if horas:
            cambios["inspector_sin_senal_horas"] = int(horas.valor)
        cambios = {k: v for k, v in cambios.items() if getattr(actual, k) != v}
        if not cambios:
            return
        columnas = ", ".join(f"{k} = %s" for k in cambios)
        sql = f"UPDATE {H}.configuracion SET {columnas} WHERE id = 1"  # noqa: S608
        self.d.execute(sql, tuple(cambios.values()))
        self.restaurar.append({"sql": sql, "valores": [getattr(actual, k) for k in cambios]})
        self.inf.copiado["configuracion (descargo e inspector)"] = len(cambios)

    def _control(self) -> None:
        self.inf.origen["item_control"] = self._total("SELECT 1 FROM item_checklist")
        for i in self.o.execute("SELECT * FROM item_checklist ORDER BY orden, id").fetchall():
            if self._ya("item_control", T_ITEM, i.id):
                continue
            self._insertar(
                "item_control",
                T_ITEM,
                i.id,
                {
                    "id": i.id,
                    "texto": i.texto,
                    "orden": i.orden,
                    "activo": i.activo,
                    "creado_en": i.creado_en,
                },
            )

    def _inspectores(self) -> None:
        """Quienes hoy son inspectores y quienes ya hicieron una visita o tuvieron una ruta."""
        filas = self.o.execute(
            "SELECT p.id, p.nombre, p.apellido, p.email, p.email_verificado, "
            "coalesce(a.activo AND a.rol = 'INSPECTOR', false) AS activo, a.credencial_foto_ref "
            "FROM persona p LEFT JOIN agente_municipal a ON a.id_persona = p.id "
            "WHERE a.rol = 'INSPECTOR' "
            f"OR p.id IN (SELECT id_inspector FROM ({VISITAS}) v) "
            "OR p.id IN (SELECT id_inspector FROM ruta WHERE tipo = 'habilitacion') ORDER BY p.id"
        ).fetchall()
        self.inf.origen["inspector"] = len(filas)
        for p in filas:
            ya = self._ya("inspector", T_INSPECTOR, p.id)
            if ya:
                self.inspector[str(p.id)] = ya
                continue
            correo = (p.email or "").strip().lower() if p.email_verificado else ""
            existente = (
                self.d.execute(
                    f"SELECT id FROM {H}.inspector WHERE email = %s", (correo,)
                ).fetchone()
                if correo
                else None
            )
            if existente:
                self.inspector[str(p.id)] = existente.id
                self.inf.reutilizado["inspector"] += 1
                continue
            if not correo:
                self.inf.aviso(
                    "Un inspector no tiene correo verificado: pasa sin usuario y hay que "
                    "cargárselo en Comercio → Inspectores."
                )
            foto = self._foto("inspector", p.credencial_foto_ref) if p.credencial_foto_ref else None
            self._insertar(
                "inspector",
                T_INSPECTOR,
                p.id,
                {
                    "id": p.id,
                    "nombre": f"{p.nombre} {p.apellido}".strip()[:120],
                    "email": correo,
                    "activo": p.activo,
                    "foto_tipo": foto[1] if foto else "",
                    "foto": foto[0] if foto else None,
                    "actualizado_en": ahora(),
                    "actualizado_por": "pase suite-tarjeta",
                },
            )
            if foto:
                self.huellas.append(("inspector", p.id, sha256_bytes(foto[0])))
            self.inspector[str(p.id)] = p.id

    # --- visitas --------------------------------------------------------------------------------

    def _visitas(self) -> None:
        textos = {
            str(i.id): i.texto for i in self.o.execute("SELECT id, texto FROM item_checklist")
        }
        filas = self.o.execute(f"{VISITAS} ORDER BY fecha_visita, id").fetchall()
        self.inf.origen["relevamiento"] = len(filas)
        otras = self._total("SELECT 1 FROM relevamiento") - len(filas)
        if otras:
            self.inf.aviso(f"{otras} visita(s) de adhesión a la tarjeta quedan en Riva+.")
        sin_comercio = 0
        for v in filas:
            ya = self._ya("relevamiento", T_VIS, v.id)
            if ya:
                self.visita[str(v.id)] = ya
                continue
            datos = dict(v.datos or {})
            datos["control"] = [
                {
                    "item_id": str(x.get("id_item", "")),
                    "texto": textos.get(str(x.get("id_item", "")), ""),
                    "respuesta": x.get("respuesta", ""),
                    "nota": x.get("nota", ""),
                }
                for x in datos.pop("checklist", None) or []
            ]
            padron_id = self.padron_de(v.id_comercio_padron)
            if padron_id is None and (v.id_comercio_padron or v.inscripcion):
                sin_comercio += 1
            firmada = v.firma_estado == "firmada"
            self._insertar(
                "relevamiento",
                T_VIS,
                v.id,
                {
                    "id": v.id,
                    "clave": v.clave_idempotencia,
                    "padron_id": padron_id,
                    "inscripcion": v.inscripcion or "",
                    "inspector_id": self.inspector[str(v.id_inspector)],
                    "fecha_visita": v.fecha_visita,
                    "lat": v.lat,
                    "lon": v.lon,
                    "datos": json.dumps(datos),
                    "firma_estado": v.firma_estado
                    if firmada or v.firma_estado == "se_nego"
                    else "sin_autorizado",
                    "firma_texto": v.firma_texto,
                    "firma_version": v.firma_texto_version,
                    "firmante_nombre": v.firmante_nombre,
                    "firmante_dni": v.firmante_dni,
                    "firma_motivo": v.firma_motivo,
                    "firmado_en": v.firmado_en,
                    "recibido_en": v.creado_en,
                },
            )
            self.visita[str(v.id)] = v.id
        if sin_comercio:
            self.inf.aviso(
                f"{sin_comercio} visita(s) nombran un comercio que no está en el padrón."
            )
        self._fotos_de_visitas({v.clave_idempotencia: self.visita[str(v.id)] for v in filas})

    def _fotos_de_visitas(self, por_clave: dict[str, uuid.UUID]) -> None:
        fotos = [
            f
            for f in self.o.execute("SELECT * FROM relevamiento_foto ORDER BY id").fetchall()
            if f.clave_relevamiento in por_clave
        ]
        self.inf.origen["relevamiento_foto"] = len(fotos)
        for f in fotos:
            if self._ya("relevamiento_foto", T_FVIS, f.id):
                continue
            leida = self._foto("relevamiento_foto", f"relevamiento/{f.clave_relevamiento}/{f.tipo}")
            if leida is None:
                continue
            self._insertar(
                "relevamiento_foto",
                T_FVIS,
                f.id,
                {
                    "id": f.id,
                    "relevamiento_id": por_clave[f.clave_relevamiento],
                    "tipo_foto": f.tipo,
                    "tipo": leida[1],
                    "contenido": leida[0],
                    "recibida_en": f.creado_en,
                },
            )
            self.huellas.append(("relevamiento_foto", f.id, sha256_bytes(leida[0])))

    # --- rutas ----------------------------------------------------------------------------------

    def _rutas(self, hab: dict[str, uuid.UUID]) -> None:
        paradas_sql = f"SELECT * FROM parada_ruta WHERE id_ruta IN ({DE_INSPECCION})"
        self.inf.origen["ruta"] = self._total(DE_INSPECCION)
        self.inf.origen["parada"] = self._total(paradas_sql)
        otras = self._total("SELECT 1 FROM ruta WHERE tipo <> 'habilitacion'")
        if otras:
            self.inf.aviso(f"{otras} ruta(s) de adhesión a la tarjeta quedan en Riva+.")
        de_ejemplo = self._total(f"SELECT 1 FROM ruta WHERE creado_por = '{ejemplos.ACTOR}'")
        if de_ejemplo:
            self.inf.aviso(f"{de_ejemplo} ruta(s) de ejemplo de suite-tarjeta no se copian.")
        abiertas: set[tuple[uuid.UUID, date]] = set()
        cerradas: set[str] = set()
        for r in self.o.execute(
            f"SELECT * FROM ruta WHERE id IN ({DE_INSPECCION}) "
            "ORDER BY fecha DESC, creado_en DESC, id"
        ).fetchall():
            inspector = self.inspector[str(r.id_inspector)] if r.id_inspector else None
            estado = "planificada" if r.estado == "entregada" else r.estado
            if estado != "cerrada" and inspector is not None:
                if (inspector, r.fecha) in abiertas:
                    if r.fecha >= ahora().astimezone(ZONA).date():
                        self.inf.error(
                            f"Un inspector tiene dos rutas abiertas para el {r.fecha:%d/%m/%Y}: "
                            "cerrar una en suite-tarjeta antes del pase."
                        )
                    else:
                        self.inf.aviso(
                            f"Quedó cerrada una segunda ruta abierta del {r.fecha:%d/%m/%Y}: 1908 "
                            "admite una sola por inspector y día."
                        )
                    estado = "cerrada"
                abiertas.add((inspector, r.fecha))
            if estado == "cerrada":
                cerradas.add(str(r.id))
            if self._ya("ruta", T_RUTA, r.id):
                continue
            self._insertar(
                "ruta",
                T_RUTA,
                r.id,
                {
                    "id": r.id,
                    "nombre": r.nombre,
                    "fecha": r.fecha,
                    "inspector_id": inspector,
                    "estado": estado,
                    "creada_por": self.personas.nombre(r.creado_por),
                    "creada_en": r.creado_en,
                    "cerrada_en": r.cerrada_en,
                    "resumen": json.dumps(_resumen(r.resumen)) if r.resumen else None,
                },
            )
        for p in self.o.execute(f"{paradas_sql} ORDER BY id_ruta, orden, id").fetchall():
            if self._ya("parada", T_PARADA, p.id):
                self._unir_habilitacion(p, hab)
                continue
            self._parada(p, hab, str(p.id_ruta) in cerradas)

    def _unir_habilitacion(self, p: Any, hab: dict[str, uuid.UUID]) -> None:
        """Una parada que se copió sin su habilitación (excluida) la recupera al traerla."""
        id_hab = hab.get(str(p.id_habilitacion)) if p.id_habilitacion else None
        if id_hab is None:
            return
        unidas = self.d.execute(
            f"UPDATE {H}.parada SET habilitacion_id = %s "  # noqa: S608
            "WHERE id = %s AND habilitacion_id IS NULL",
            (id_hab, p.id),
        ).rowcount
        if unidas:
            sql = f"UPDATE {H}.parada SET habilitacion_id = NULL WHERE id = %s"  # noqa: S608
            self.soltar.append({"sql": sql, "valores": [str(p.id)]})

    def _parada(self, p: Any, hab: dict[str, uuid.UUID], cerrada: bool) -> None:
        resultado, observaciones = p.resultado, ""
        if resultado is not None and resultado not in RESULTADOS:
            observaciones = f"En suite-tarjeta figuraba «{resultado}»."
            resultado = "visitada"
            self.inf.aviso("Una parada tenía un resultado de adhesión: quedó como visitada.")
        self._insertar(
            "parada",
            T_PARADA,
            p.id,
            {
                "id": p.id,
                "ruta_id": p.id_ruta,
                "orden": p.orden,
                "padron_id": self.padron_de(p.id_comercio_padron) or self.padron_de(p.id_comercio),
                "habilitacion_id": hab.get(str(p.id_habilitacion)) if p.id_habilitacion else None,
                "derivacion_id": self._derivacion(p, cerrada) if p.id_reclamo else None,
                "inscripcion": p.inscripcion or "",
                "nombre": p.nombre,
                "domicilio": p.domicilio,
                "calle": p.calle,
                "numero": p.numero,
                "cardinal": p.cardinal,
                "lat": p.lat,
                "lon": p.lon,
                "precision": p.precision,
                "motivo": p.motivo,
                "resultado": resultado,
                "conforme": self._veredicto(p) if resultado == "visitada" else None,
                "observaciones": observaciones,
                "relevamiento_id": self.visita.get(str(p.id_relevamiento)),
                "marcada_en": p.marcada_en,
            },
        )

    def _veredicto(self, p: Any) -> bool | None:
        """suite-tarjeta no lo guarda en la parada: está en el historial, escrito a la vez."""
        if not p.id_habilitacion or p.marcada_en is None:
            return None
        e = self.o.execute(
            "SELECT motivo FROM habilitacion_evento WHERE id_habilitacion = %s "
            "AND motivo LIKE 'Inspección %%conforme%%' AND creado_en BETWEEN %s AND %s "
            "ORDER BY creado_en LIMIT 1",
            (
                p.id_habilitacion,
                p.marcada_en - timedelta(minutes=5),
                p.marcada_en + timedelta(minutes=5),
            ),
        ).fetchone()
        return None if e is None else e.motivo.startswith("Inspección conforme")

    def _derivacion(self, p: Any, cerrada: bool) -> uuid.UUID | None:
        r = self.o.execute(
            "SELECT id, codigo, estado, detalle, calle, cardinal, numero, referencia, lat, lon, "
            "creado_en FROM reclamo WHERE id = %s",
            (p.id_reclamo,),
        ).fetchone()
        if r is None:
            self.inf.aviso("Una parada apunta a un reclamo que ya no está en Riva+.")
            return None
        if p.resultado == "visitada":
            estado = "INSPECCIONADA"
        elif r.estado in ("atendido", "rechazado"):
            estado = "ANULADA"
        else:
            estado = "PENDIENTE" if cerrada else "EN_RUTA"
        ya = self.lote.ya_copiado(T_DER, r.id)
        if ya:
            if estado == "INSPECCIONADA":  # el mismo reclamo, en más de una ruta
                self.d.execute(
                    f"UPDATE {H}.derivacion SET estado = %s, inspeccionada_en = %s WHERE id = %s",
                    (estado, p.marcada_en, ya),
                )
            return uuid.UUID(ya)
        cardinal = "" if r.cardinal in ("", "SIN") else f" ({r.cardinal.capitalize()})"
        self._insertar(
            "derivacion",
            T_DER,
            r.id,
            {
                "id": r.id,
                "externo_id": str(r.id),
                "codigo": r.codigo,
                "detalle": r.detalle,
                "referencia": r.referencia[:200],
                "domicilio": f"{r.calle} {r.numero}".strip()[:280] + cardinal,
                "lat": r.lat,
                "lon": r.lon,
                "estado": estado,
                "recibida_en": r.creado_en,
                "inspeccionada_en": p.marcada_en if estado == "INSPECCIONADA" else None,
            },
        )
        return uuid.UUID(str(r.id))

    # --- verificación ---------------------------------------------------------------------------

    def verificar(self) -> None:
        for tabla in (
            "calle",
            "calle_variante",
            "padron",
            POSIBLE,
            "padron_nota",
            "padron_cambio",
            "padron_foto",
            "item_control",
            "inspector",
            "relevamiento",
            "relevamiento_foto",
            "ruta",
            "parada",
        ):
            faltan = sum(n for k, n in self.inf.copiado.items() if k.startswith(f"{tabla} ("))
            tiene = (
                self.inf.copiado[tabla]
                + self.inf.reutilizado[tabla]
                + (faltan if tabla != "inspector" else 0)
            )
            esperado = self.inf.origen.get(tabla, 0)
            if tiene != esperado:
                self.inf.error(f"{tabla}: en suite-tarjeta hay {esperado} y en 1908 {tiene}.")
        for tabla, id_fila, huella in self.huellas:
            columna = "foto" if tabla == "inspector" else "contenido"
            f = self.d.execute(
                f"SELECT encode(sha256({columna}), 'hex') AS h FROM {H}.{tabla} WHERE id = %s",  # noqa: S608
                (id_fila,),
            ).fetchone()
            if f is None or f.h != huella:
                self.inf.error(f"Una foto no quedó igual que en suite-tarjeta ({tabla}).")
        self._investigacion()
        self._relaciones()

    def _investigacion(self) -> None:
        """Los comercios investigados, uno por uno: el nombre original, el encontrado y el resto."""
        campos = (
            "inscripcion, nombre_titular, razon_social, nombre_fantasia, rubro, localidad, "
            "domicilio_declarado, domicilio_encontrado, telefono, lat, lon, instagram, facebook, "
            "web, whatsapp"
        )
        antes = self.o.execute(
            f"SELECT id, {campos} FROM padron_comercio WHERE estado_cruce = 'ENRIQUECIDO'"  # noqa: S608
        ).fetchall()
        # Lo que ya se editó en 1908 (versión 2 en adelante) puede ser distinto.
        ahora = {
            str(f.id): f
            for f in self.d.execute(
                f"SELECT id, version, investigado, {campos} FROM {H}.padron"  # noqa: S608
            ).fetchall()
        }
        iguales = 0
        for f in antes:
            d = ahora.get(str(self.padron[str(f.id)]))
            iguales += d is not None and (
                d.version > 1 or (d.investigado and tuple(d)[3:] == tuple(f)[1:])
            )
        clave = "padrón con datos de investigación"
        self.inf.origen[clave] = len(antes)
        self.inf.copiado[clave] = iguales
        if iguales != len(antes):
            self.inf.error(f"{len(antes) - iguales} comercio(s) perdieron datos de investigación.")

    def _relaciones(self) -> None:
        """Cada parada, visita y trámite sigue unido a lo mismo que en suite-tarjeta."""
        en_1908 = {
            str(f.id): f
            for f in self.d.execute(
                "SELECT id, ruta_id, habilitacion_id, derivacion_id, relevamiento_id "
                f"FROM {H}.parada"
            ).fetchall()
        }
        for p in self.o.execute(
            "SELECT id, id_ruta, id_habilitacion, id_reclamo, id_relevamiento FROM parada_ruta "
            f"WHERE id_ruta IN ({DE_INSPECCION})"
        ).fetchall():
            d = en_1908.get(str(p.id))
            if d is None or d.ruta_id != p.id_ruta:
                self.inf.error("Una parada no quedó en su ruta.")
                continue
            for antes, despues, que in (
                (p.id_habilitacion, d.habilitacion_id, "su habilitación"),
                (p.id_reclamo, d.derivacion_id, "su reclamo"),
                (p.id_relevamiento, d.relevamiento_id, "su visita"),
            ):
                if str(antes) in self.hab_excluidas:
                    continue
                if antes is not None and despues is None:
                    self.inf.error(f"Una parada perdió {que}.")
        sueltos = 0
        for tabla in ("solicitud", "habilitacion"):
            for f in self.o.execute(
                f"SELECT id_comercio FROM {tabla} WHERE id_comercio IS NOT NULL"  # noqa: S608
            ).fetchall():
                sueltos += self.padron_de(f.id_comercio) is None
        if sueltos:
            self.inf.aviso(
                f"{sueltos} trámite(s) nombran un comercio que no está en el padrón (se vinculan a "
                "mano desde la solicitud)."
            )


def _horarios(crudo: str) -> str:
    """Los horarios de suite-tarjeta (día 0 = lunes) en una línea. Si no se entiende, igual."""
    try:
        return "; ".join(
            f"{DIAS[int(d['dia'])]} "
            + " y ".join(f"{f['desde']} a {f['hasta']}" for f in d["franjas"])
            for d in json.loads(crudo or "[]")
            if d["franjas"]
        )
    except ValueError, TypeError, KeyError, IndexError:
        return crudo.strip()


def _resumen(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "paradas": r.get("paradas", 0),
        "hechas": r.get("hechas", 0),
        "por_resultado": r.get("por_resultado") or {},
        "visitas_en_ruta": r.get("relevamientos_en_ruta", 0),
        "visitas_fuera_de_ruta": r.get("relevamientos_fuera_de_ruta", 0),
    }
