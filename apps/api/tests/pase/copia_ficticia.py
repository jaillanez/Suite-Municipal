"""Arma una «copia de suite-tarjeta» con datos FICTICIOS para ensayar el pase.

Sirve para dos cosas:
- la prueba automática (tests/integration/test_pase_habilitaciones.py) crea las tablas con
  ``tarjeta_minima.sql`` y después carga estos datos;
- el ensayo sobre una base armada con TODAS las migraciones de suite-tarjeta (ver
  docs/pase-suite-tarjeta.md): ``python tests/pase/copia_ficticia.py <url> <carpeta>``.

Todos los nombres dicen PRUEBA. No hay datos reales.
"""

from __future__ import annotations

import json
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import psycopg

PDF = b"%PDF-1.4\n% documento de PRUEBA\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def U(n: int) -> uuid.UUID:  # noqa: N802 — ids fijos y legibles
    return uuid.UUID(f"00000000-0000-4000-8000-{n:012d}")


AGENTE, INSPECTOR, SIN_CORREO = U(1), U(2), U(3)
PADRON, PADRON_OTRO = U(601), U(602)
BUSCADOR = uuid.UUID("a7f3c2d1-9b8e-4a5f-6c7d-8e9f0a1b2c3d")
CLAVE = "prueba-visita-1"
T0 = datetime(2026, 11, 2, 13, 0, tzinfo=UTC)

# (id, código, estado, origen, cardinal, rubro)
SOLICITUDES = [
    (U(101), "SOL-AAAA-2222", "recibida", "web", "Oeste", "Gastronomía PRUEBA"),
    (U(102), "SOL-BBBB-3333", "falta_documentacion", "web", "SIN", "Kiosco PRUEBA"),
    (U(103), "SOL-CCCC-4444", "aprobada", "manual", "SIN", "Kiosco PRUEBA"),
    (U(104), "SOL-DDDD-5555", "aprobada", "web", "Este", "Gastronomía PRUEBA"),
    (U(105), "SOL-EEEE-6666", "rechazada", "web", "SIN", "Mercería PRUEBA"),
    (U(106), "SOL-FFFF-7777", "aprobada", "web", "SIN", "Mercería PRUEBA"),
    (U(107), "SOL-GGGG-8888", "aprobada", "web", "SIN", "Kiosco PRUEBA"),
]
# (id, código HAB, estado, solicitud, vence_el, inspeccion_conforme)
HABILITACIONES = [
    (U(201), "HAB-HHHH-2222", "provisoria", U(103), date(2026, 12, 30), False),
    (U(202), "HAB-JJJJ-3333", "definitiva", U(104), None, True),
    (U(203), "HAB-KKKK-4444", "vencida", U(106), date(2026, 11, 20), False),
    (U(204), "HAB-LLLL-5555", "definitiva", None, None, True),
    (U(205), "HAB-MMMM-6666", "con_observaciones", U(107), date(2027, 1, 15), False),
]


def cargar(url: str, archivos: Path) -> None:
    with psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://")) as con:
        _personas(con)
        con.execute(
            "INSERT INTO parametro (clave, valor) VALUES ('hab_provisoria_dias', '20'), "
            "('hab_dias_subsanar', '45'), ('hab_provisoria_antes_de_inspeccion', '1') "
            "ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor"
        )
        con.execute(
            "INSERT INTO tipo_documento (id, nombre, descripcion, orden, obligatorio, activo, "
            "creado_en) VALUES (%s, 'Carnet de manipulación PRUEBA', 'Solo gastronomía', 9, "
            "false, true, %s)",
            (U(302), T0),
        )
        con.execute(
            "INSERT INTO requisito_rubro (id, rubro, tipo, texto, activo, creado_en) VALUES "
            "(%s, 'Gastronomía PRUEBA', 'documento', 'Carnet de manipulación PRUEBA', true, %s),"
            "(%s, 'Gastronomía PRUEBA', 'checklist', 'Matafuegos vigente PRUEBA', true, %s)",
            (U(311), T0, U(312), T0),
        )
        con.execute(
            "INSERT INTO calle (id, nombre_canonico, nombre_normalizado, tipo_via, cardinal, "
            "rango_aproximado, origen, creado_en, actualizado_en) VALUES "
            "(%s, 'Calle Prueba Uno', 'calle prueba uno', 'CALLE', 'SIN', false, 'OSM', %s, %s),"
            "(%s, 'Avenida Prueba Dos', 'avenida prueba dos', 'AVENIDA', 'SIN', false, 'OSM', "
            "%s, %s)",
            (U(321), T0, T0, U(322), T0, T0),
        )
        for i, (sid, codigo, estado, origen, cardinal, rubro) in enumerate(SOLICITUDES):
            creado = T0 + timedelta(days=i)
            con.execute(
                "INSERT INTO solicitud (id, codigo, estado, origen, propietario_nombre, "
                "propietario_apellido, dni, nombre_fantasia, razon_social, calle, cardinal, "
                "numero, nomenclatura_catastral, rubro, telefono, email, tomada_por, tomada_en, "
                "falta_detalle, creado_en, actualizado_en) VALUES (%s, %s, %s, %s, 'Titular', "
                "%s, %s, %s, '', 'Calle Prueba Uno', %s, %s, '', %s, '2640000000', "
                "%s, %s, %s, %s, %s, %s)",
                (
                    sid,
                    codigo,
                    estado,
                    origen,
                    f"Prueba {i + 1}",
                    f"9000000{i}",
                    f"Comercio PRUEBA {i + 1}",
                    cardinal,
                    str(100 + i),
                    rubro,
                    f"titular{i + 1}@prueba.invalid",
                    AGENTE if estado != "recibida" else None,
                    creado + timedelta(hours=2) if estado != "recibida" else None,
                    "Falta la constancia PRUEBA" if estado == "falta_documentacion" else "",
                    creado,
                    creado + timedelta(hours=3),
                ),
            )
            con.execute(
                "INSERT INTO solicitud_evento (id, id_solicitud, estado_anterior, estado_nuevo, "
                "actor, actor_rol, motivo, creado_en) VALUES (%s, %s, NULL, 'recibida', NULL, "
                "'publico', '', %s)",
                (U(1000 + i), sid, creado),
            )
            if estado != "recibida":
                con.execute(
                    "INSERT INTO solicitud_evento (id, id_solicitud, estado_anterior, "
                    "estado_nuevo, actor, actor_rol, motivo, creado_en) VALUES (%s, %s, "
                    "'recibida', %s, %s, 'COMERCIO', 'Revisada PRUEBA', %s)",
                    (U(1100 + i), sid, estado, AGENTE, creado + timedelta(hours=3)),
                )
        _documentos(con, archivos)
        _comercio(con, archivos)
        _habilitaciones(con)
        _rutas(con, archivos)


def _personas(con: psycopg.Connection[object]) -> None:
    for pid, nombre, apellido in (
        (AGENTE, "Agente", "Comercio PRUEBA"),
        (INSPECTOR, "Inés", "Inspectora PRUEBA"),
        (SIN_CORREO, "Saúl", "Suplente PRUEBA"),
    ):
        con.execute(
            "INSERT INTO persona (id, dni_hash, dni_cifrado, apellido, nombre, email, "
            "celular_verificado, email_verificado, estado_identidad, fecha_alta, perfiles, "
            "fecha_nacimiento) VALUES (%s, %s, 'x', %s, %s, %s, false, true, 'VERIFICADA', %s, "
            "'[]'::jsonb, '1990-01-01') ON CONFLICT DO NOTHING",
            (pid, f"hash-{pid}", apellido, nombre, f"{nombre.lower()}@prueba.invalid", T0),
        )


def _documentos(con: psycopg.Connection[object], archivos: Path) -> None:
    # S1: DNI dos veces (el segundo reemplaza al primero) y una foto; S2: uno sin archivo.
    docs = [
        (U(401), U(101), "Fotocopia de DNI del titular", "dni-viejo.pdf", PDF),
        (U(402), U(101), "Fotocopia de DNI del titular", "dni.pdf", PDF + b"v2"),
        (U(403), U(101), "Plano o croquis del local", "plano.png", PNG),
        (U(404), U(102), "Constancia de CUIT", "cuit.pdf", None),
        (U(405), U(104), "Carnet de manipulación PRUEBA", "carnet.pdf", PDF + b"carnet"),
    ]
    for n, (did, sid, tipo, nombre, datos) in enumerate(docs):
        con.execute(
            "INSERT INTO solicitud_documento (id, id_solicitud, tipo, nombre_archivo, url, "
            "subido_en) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                did,
                sid,
                tipo,
                nombre,
                f"/api/v1/portal/solicitudes/{sid}/documento/{did}",
                T0 + timedelta(minutes=n),
            ),
        )
        if datos is not None:
            ruta = archivos / "solicitud" / str(sid) / str(did)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_bytes(datos)


def _habilitaciones(con: psycopg.Connection[object]) -> None:
    for i, (hid, codigo, estado, sid, vence, conforme) in enumerate(HABILITACIONES):
        creado = T0 + timedelta(days=10 + i)
        con.execute(
            "INSERT INTO habilitacion (id, codigo_verificacion, estado, id_solicitud, nombre, "
            "rubro, domicilio, emitida_en, vence_el, prorrogas_usadas, observaciones, "
            "subsanar_hasta, inspeccion_conforme, creado_en, actualizado_en) VALUES "
            "(%s, %s, %s, %s, %s, 'Kiosco PRUEBA', 'Calle Prueba Uno 100', %s, %s, 0, %s, %s, "
            "%s, %s, %s)",
            (
                hid,
                codigo,
                estado,
                sid,
                f"Comercio PRUEBA H{i + 1}",
                creado.date(),
                vence,
                "Inspección no conforme" if estado == "con_observaciones" else "",
                date(2027, 1, 15) if estado == "con_observaciones" else None,
                conforme,
                creado,
                creado + timedelta(days=5),
            ),
        )
        eventos = [(None, "provisoria", None, "Emitida PRUEBA")]
        if estado == "definitiva":
            eventos += [
                (
                    "provisoria",
                    "provisoria",
                    INSPECTOR,
                    "Inspección conforme: habilita la definitiva.",
                ),
                ("provisoria", "definitiva", AGENTE, "Definitiva PRUEBA"),
            ]
        if estado == "vencida":
            eventos.append(("provisoria", "vencida", None, "Venció el plazo"))
        if estado == "con_observaciones":
            eventos.append(
                (
                    "provisoria",
                    "con_observaciones",
                    INSPECTOR,
                    "Inspección no conforme: observaciones (subsanar hasta 2027-01-15).",
                )
            )
        if estado == "definitiva":
            con.execute(
                "INSERT INTO decreto (id, id_habilitacion, numero, anio, fecha, firmante, texto, "
                "texto_version, emitido_por, creado_en) VALUES "
                "(%s, %s, %s, 2099, %s, 'Firmante PRUEBA', 'Texto PRUEBA', 'v1', %s, %s)",
                (U(4000 + i), hid, 9000 + i, creado.date(), AGENTE, creado + timedelta(days=2)),
            )
        for j, (ant, nuevo, actor, motivo) in enumerate(eventos):
            con.execute(
                "INSERT INTO habilitacion_evento (id, id_habilitacion, estado_anterior, "
                "estado_nuevo, actor, actor_rol, motivo, creado_en) VALUES "
                "(%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    U(2000 + 10 * i + j),
                    hid,
                    ant,
                    nuevo,
                    actor,
                    "COMERCIO" if actor else "sistema",
                    motivo,
                    creado + timedelta(days=j),
                ),
            )


def _archivo(archivos: Path, clave: str, datos: bytes) -> None:
    ruta = archivos / clave
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(datos)


def _comercio(con: psycopg.Connection[object], archivos: Path) -> None:
    """Padrón, callejero, inspectores y lista de control. Va antes de las habilitaciones."""
    cuando = T0.isoformat()
    foto = f"comercio/{PADRON}/abc.png"
    _archivo(archivos, foto, PNG + b"local")
    for pid, inscripcion, nombre, cruce, fotos, notas, historial in (
        (
            PADRON,
            "PRUEBA-0001",
            "Kiosco Ñandú PRUEBA",
            "ENRIQUECIDO",
            [
                {"url": f"/api/v1/contenido/objeto/{foto}", "por": str(AGENTE), "fecha": cuando},
                {"url": "/api/v1/contenido/objeto/comercio/x/perdida.png", "por": "", "fecha": ""},
            ],
            [{"texto": "Nota PRUEBA", "por": str(AGENTE), "fecha": cuando}],
            [{"accion": "nota", "por": str(AGENTE), "fecha": cuando, "detalle": "Nota PRUEBA"}],
        ),
        (PADRON_OTRO, "PRUEBA-0002", "Almacén PRUEBA", "SIN_CRUZAR", [], [], []),
    ):
        con.execute(
            "INSERT INTO padron_comercio (id, inscripcion, cuit, razon_social, rubro, "
            "domicilio_declarado, telefono, estado_cruce, origen_por_campo, fotos, notas, "
            "historial, creado_en, actualizado_en) VALUES (%s, %s, '30-99999999-1', %s, "
            "'Kiosco PRUEBA', 'Calle Muñoz Prueba 100', '2640000000', %s, %s, %s, %s, %s, %s, %s)",
            (
                pid,
                inscripcion,
                nombre,
                cruce,
                json.dumps({"telefono": {"fuente": "PRUEBA", "url": ""}}),
                json.dumps(fotos),
                json.dumps(notas),
                json.dumps(historial),
                T0,
                T0,
            ),
        )
    for n, nombre, estado, candidatos in (
        (401, "Posible PRUEBA", "NO_INSCRIPTO", []),
        (402, "Dudoso PRUEBA", "AMBIGUO", ["PRUEBA-0001", "PRUEBA-0002"]),
        (403, "Ya inscripto PRUEBA", "INSCRIPTO", ["PRUEBA-0001"]),
        (404, "Otro cartel PRUEBA", "INSCRIPTO", ["PRUEBA-0001"]),  # misma inscripción que el 403
    ):
        columnas = {
            "id": U(n),
            "clave": f"prueba-{n}",
            "nombre": nombre,
            "rubro": "Kiosco PRUEBA",
            "direccion": f"Calle Muñoz Prueba {n}",
            "localidad": "Rivadavia",
            "telefono": "2640000001",
            "whatsapp": "",
            "horarios": json.dumps(
                [{"dia": 0, "franjas": [{"desde": "09:00", "hasta": "13:00"}]}] if n == 401 else []
            ),
            "instagram": "",
            "facebook": "",
            "web": "",
            "promociones_bancarias": "PRUEBA promo que no pasa",
            "origen_por_campo": json.dumps({"direccion": {"fuente": "PRUEBA", "url": ""}}),
            "fecha_relevamiento": T0,
            "nivel_completitud": "MEDIA",
            "resenas": 0,
            "cuit": "30-88888888-1",
            "estado_padron": estado,
            "candidatos_padron": json.dumps(candidatos),
            "puntaje_cruce": 0,
            "estado_embudo": "PRIORIZADO",
            "prioridad": "MEDIA",
            "proxima_accion": "",
            "historial": "[]",
            "requiere_revision": False,
        }
        con.execute(
            f"INSERT INTO prospecto ({', '.join(columnas)}) "  # noqa: S608
            f"VALUES ({', '.join(['%s'] * len(columnas))})",
            tuple(columnas.values()),
        )
    con.execute("UPDATE padron_comercio SET id_prospecto = %s WHERE id = %s", (str(U(403)), PADRON))
    con.execute(
        "INSERT INTO calle (id, nombre_canonico, nombre_normalizado, tipo_via, cardinal, "
        "creado_en, actualizado_en) VALUES "
        "(%s, 'Muñoz Prueba', 'mu oz prueba', 'CALLE', 'ESTE', %s, %s), "
        "(%s, 'Muñoz Prueba', 'mu oz prueba', 'CALLE', 'OESTE', %s, %s)",
        (U(323), T0, T0, U(324), T0, T0),
    )
    con.execute(
        "INSERT INTO calle_variante (id, id_calle, variante_normalizada, variante_original, "
        "origen, confirmada_por, confirmada_en, impacto, creado_en) VALUES "
        "(%s, %s, 'prueva uno', 'Calle Prueva Uno', 'MANUAL', %s, %s, 3, %s), "
        "(%s, %s, 'prueba dos', 'Av. Prueba Dos', 'MODELO', NULL, NULL, 7, %s)",
        (U(331), U(321), str(AGENTE), T0, T0, U(332), U(322), T0),
    )
    con.execute(
        "INSERT INTO item_checklist (id, texto, orden, creado_en) VALUES "
        "(%s, 'Matafuegos PRUEBA', 1, %s)",
        (U(341), T0),
    )
    con.execute(
        "INSERT INTO config_texto (clave, valor) VALUES ('descargo_oficina', 'Comercio PRUEBA') "
        "ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor"
    )
    con.execute("UPDATE persona SET email_verificado = false WHERE id = %s", (SIN_CORREO,))
    con.execute(
        "INSERT INTO agente_municipal (id_persona, rol, activo, credencial_foto_ref) VALUES "
        "(%s, 'INSPECTOR', true, %s), (%s, 'INSPECTOR', false, NULL)",
        (INSPECTOR, f"credenciales-inspector/{INSPECTOR}.png", SIN_CORREO),
    )
    _archivo(archivos, f"credenciales-inspector/{INSPECTOR}.png", PNG + b"cara")
    # El trámite apunta al buscador de suite-tarjeta, no al padrón.
    con.execute(
        "UPDATE solicitud SET id_comercio = %s WHERE id = %s",
        (uuid.uuid5(BUSCADOR, f"padron:{PADRON}"), U(101)),
    )


def _rutas(con: psycopg.Connection[object], archivos: Path) -> None:
    con.execute(
        "UPDATE habilitacion SET inspeccion_solicitada = true, id_comercio_padron = %s "
        "WHERE id = %s",
        (PADRON_OTRO, U(201)),
    )
    con.execute(
        "INSERT INTO reclamo (id, codigo, tipo, estado, reclamante_nombre, reclamante_telefono, "
        "detalle, calle, cardinal, numero) VALUES (%s, 'REC-PRUEBA-1', 'reclamo', "
        "'derivado_a_inspeccion', 'Vecina Reservada', '2641111111', 'Ruidos PRUEBA', "
        "'Prueba Uno', 'ESTE', '50')",
        (U(511),),
    )
    resumen = {
        "paradas": 2,
        "hechas": 1,
        "pendientes": 1,
        "por_resultado": {"visitada": 1},
        "relevamientos_en_ruta": 1,
        "relevamientos_fuera_de_ruta": 0,
    }
    for rid, fecha, estado, tipo, res in (
        (U(503), date(2026, 11, 14), "cerrada", "habilitacion", json.dumps(resumen)),
        (U(504), date(2026, 11, 16), "entregada", "habilitacion", None),
        (U(505), date(2026, 11, 17), "planificada", "adhesion", None),
    ):
        con.execute(
            "INSERT INTO ruta (id, nombre, fecha, id_inspector, estado, creado_por, creado_en, "
            "cerrada_en, resumen, tipo) VALUES (%s, 'Ruta PRUEBA', %s, %s, %s, %s, %s, %s, %s, %s)",
            (rid, fecha, INSPECTOR, estado, AGENTE, T0, T0 if res else None, res, tipo),
        )
    for vid, clave, padron, datos, estado in (
        (
            U(501),
            CLAVE,
            PADRON,
            {
                "identidad": {"nombre_fantasia": "Kiosco PRUEBA"},
                "checklist": [{"id_item": str(U(341)), "respuesta": "cumple", "nota": ""}],
            },
            "firmada",
        ),
        (U(506), "prueba-adhesion", None, {}, "se_nego"),
    ):
        con.execute(
            "INSERT INTO relevamiento (id, clave_idempotencia, id_comercio_padron, id_inspector, "
            "fecha_visita, datos, firma_estado, firma_texto, firmante_nombre, creado_en) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, 'Acta PRUEBA', 'Firmante PRUEBA', %s)",
            (vid, clave, padron, INSPECTOR, T0, json.dumps(datos), estado, T0),
        )
    for n, tipo in enumerate(("fachada", "firma")):
        clave = f"relevamiento/{CLAVE}/{tipo}"
        _archivo(archivos, clave, PNG + tipo.encode())
        con.execute(
            "INSERT INTO relevamiento_foto (id, clave_relevamiento, tipo, url) VALUES "
            "(%s, %s, %s, %s)",
            (U(521 + n), CLAVE, tipo, f"/api/v1/contenido/objeto/{clave}"),
        )
    # La conforme de la definitiva U(202) se registró a la vez que se marcó su parada.
    conforme = T0 + timedelta(days=12)
    paradas: list[tuple[object, ...]] = [
        (U(502), U(503), 0, U(202), None, None, "visitada", U(501), conforme),
        (U(507), U(503), 1, None, None, PADRON, None, None, None),
        (U(508), U(504), 0, U(201), None, PADRON_OTRO, None, None, None),
        (U(509), U(504), 1, None, U(511), None, None, None, None),
        (U(510), U(505), 0, None, None, None, "visitada", U(506), T0),
    ]
    for p in paradas:
        con.execute(
            "INSERT INTO parada_ruta (id, id_ruta, orden, id_habilitacion, id_reclamo, "
            "id_comercio_padron, resultado, id_relevamiento, marcada_en, nombre) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s, 'Parada PRUEBA')",
            p,
        )


if __name__ == "__main__":
    cargar(sys.argv[1], Path(sys.argv[2]))
    print("Copia ficticia cargada.")
