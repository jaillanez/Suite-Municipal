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


AGENTE, INSPECTOR = U(1), U(2)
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
        _habilitaciones(con)


def _personas(con: psycopg.Connection[object]) -> None:
    for pid, nombre, apellido in (
        (AGENTE, "Agente", "Comercio PRUEBA"),
        (INSPECTOR, "Inés", "Inspectora PRUEBA"),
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
    con.execute(
        "INSERT INTO relevamiento (id, clave_idempotencia, id_inspector, fecha_visita, datos, "
        "firma_estado, firmante_nombre, firmante_dni, creado_en) VALUES "
        "(%s, 'prueba-1', %s, %s, %s, 'sin_firma', '', '', %s)",
        (U(501), INSPECTOR, T0, json.dumps({"prueba": True}), T0),
    )
    con.execute(
        "INSERT INTO parada_ruta (id, id_ruta, orden, nombre, domicilio, calle, cardinal, "
        "precision, resultado, id_relevamiento, marcada_en, motivo, id_habilitacion) VALUES "
        "(%s, %s, 1, 'Comercio PRUEBA H2', '', '', 'SIN', 'sin_resolver', 'visitada', %s, %s, "
        "'Inspección de habilitación provisoria', %s)",
        (U(502), U(503), U(501), T0, U(202)),
    )


if __name__ == "__main__":
    cargar(sys.argv[1], Path(sys.argv[2]))
    print("Copia ficticia cargada.")
