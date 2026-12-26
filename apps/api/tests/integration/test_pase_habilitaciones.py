"""Pase de Habilitaciones desde suite-tarjeta, contra PostgreSQL real.

La «copia de suite-tarjeta» se arma en un esquema aparte (``pase_prueba_origen``) con las tablas
tal cual las tiene suite-tarjeta (tests/pase/tarjeta_minima.sql) y datos FICTICIOS
(tests/pase/copia_ficticia.py). Se prueba: ensayo sin guardar, pase guardado, que no se copie dos
veces, códigos SOL y HAB, archivos byte a byte, estados vencidos, inspecciones, configuración,
que el origen no se pueda escribir y que «deshacer» deje todo como estaba.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest

from municipal.config import get_settings
from municipal.pase import comun, ejemplos
from municipal.pase.__main__ import main
from tests.pase import copia_ficticia

pytestmark = pytest.mark.integration
ESQUEMA = "pase_prueba_origen"
DDL = Path(__file__).parent.parent / "pase" / "tarjeta_minima.sql"
H = "habilitaciones"
# Tabla → cuántas filas trae la copia ficticia.
COMERCIO = {
    "calle_variante": 2,
    "padron": 4,  # 2 del padrón y 2 a investigar
    "padron_nota": 4,  # su ficha, un dudoso, unos horarios y otro relevado del mismo comercio
    "padron_cambio": 1,
    "padron_foto": 1,  # la otra no tiene archivo
    "item_control": 1,
    "inspector": 2,
    "relevamiento": 1,  # la de adhesión queda en Riva+
    "relevamiento_foto": 2,
    "derivacion": 1,
    "ruta": 2,
    "parada": 4,
}


def _url() -> str:
    return comun.dsn_psycopg(str(get_settings().database_migrator_url))


def _origen_url() -> str:
    separador = "&" if "?" in _url() else "?"
    return f"{_url()}{separador}options=-csearch_path%3D{ESQUEMA}"


def _uno(sql: str, *valores: object) -> object:
    with psycopg.connect(_url()) as con:
        fila = con.execute(sql, valores).fetchone()
        return fila[0] if fila else None


def _conteos() -> dict[str, int]:
    tablas = (
        "solicitud",
        "solicitud_archivo",
        "habilitacion",
        "inspeccion",
        "decreto",
        "calle",
        "rubro",
        *COMERCIO,
    )
    return {t: int(_uno(f"SELECT count(*) FROM {H}.{t}")) for t in tablas}  # type: ignore[arg-type]


@pytest.fixture
def origen(tmp_path: Path) -> Iterator[Path]:
    with psycopg.connect(_url(), autocommit=True) as con:
        con.execute(f"DROP SCHEMA IF EXISTS {ESQUEMA} CASCADE")
        con.execute(f"CREATE SCHEMA {ESQUEMA}")
        con.execute(DDL.read_text().replace("public.", f"{ESQUEMA}."))
    copia_ficticia.cargar(_origen_url(), tmp_path)
    try:
        yield tmp_path
    finally:
        with psycopg.connect(_url(), autocommit=True) as con:
            for (lote,) in con.execute(
                "SELECT id FROM pase.lote WHERE estado = 'COPIADO' AND origen = 'suite-tarjeta' "
                "AND resumen->'origen'->>'solicitud' = '7'"
            ).fetchall():
                main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"])
            con.execute(f"DROP SCHEMA IF EXISTS {ESQUEMA} CASCADE")


def _pase(archivos: Path, *extra: str) -> int:
    return main(
        [
            "habilitaciones",
            "--origen",
            _origen_url(),
            "--archivos",
            str(archivos),
            "--destino",
            _url(),
            *extra,
        ]
    )


def test_el_origen_no_se_puede_escribir(origen: Path) -> None:
    con = comun.abrir_origen(_origen_url())
    try:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            con.execute("DELETE FROM solicitud")
    finally:
        con.close()


def test_pase_completo_y_deshacer(origen: Path) -> None:
    antes = _conteos()
    config_antes = _uno(f"SELECT provisoria_dias FROM {H}.configuracion WHERE id = 1")

    # Ensayo: no guarda nada.
    assert _pase(origen) == 0
    assert _conteos() == antes

    # Pase guardado.
    assert _pase(origen, "--aplicar") == 0
    despues = _conteos()
    assert despues["solicitud"] == antes["solicitud"] + 8  # 7 + 1 de reemplazo
    assert despues["habilitacion"] == antes["habilitacion"] + 5
    assert despues["solicitud_archivo"] == antes["solicitud_archivo"] + 4  # uno no tenía archivo
    assert despues["inspeccion"] == antes["inspeccion"] + 3
    decretos = despues["decreto"] - antes["decreto"]
    assert decretos == 2
    assert despues["calle"] == antes["calle"] + 4  # Este y Oeste son dos calles
    for tabla, cuantas in COMERCIO.items():
        assert despues[tabla] == antes[tabla] + cuantas, tabla
    assert _uno(f"SELECT provisoria_dias FROM {H}.configuracion WHERE id = 1") == 20
    assert _uno(f"SELECT dias_subsanar FROM {H}.configuracion WHERE id = 1") == 45

    # El código SOL de suite-tarjeta abre el seguimiento; la calle conserva el cardinal.
    huella = hashlib.sha256(b"SOL-AAAA-2222").hexdigest()
    sol = _uno(f"SELECT id FROM {H}.solicitud WHERE codigo_hash = %s", huella)
    assert sol is not None
    assert _uno(f"SELECT calle FROM {H}.solicitud WHERE id = %s", sol) == "Calle Prueba Uno (Oeste)"
    assert _uno(f"SELECT estado FROM {H}.solicitud WHERE id = %s", sol) == "RECIBIDA"
    # De los dos DNI, solo el último queda vigente; los bytes son los mismos.
    assert _uno(f"SELECT count(*) FROM {H}.solicitud_archivo WHERE solicitud_id = %s", sol) == 3
    assert (
        _uno(
            f"SELECT nombre_archivo FROM {H}.solicitud_archivo WHERE solicitud_id = %s "
            "AND vigente AND nombre_documento = 'Fotocopia de DNI del titular'",
            sol,
        )
        == "dni.pdf"
    )
    assert (
        _uno(
            f"SELECT encode(sha256(contenido), 'hex') FROM {H}.solicitud_archivo "
            "WHERE nombre_archivo = 'dni.pdf' AND solicitud_id = %s",
            sol,
        )
        == hashlib.sha256(copia_ficticia.PDF + b"v2").hexdigest()
    )

    # Los códigos HAB se conservan; la vencida queda como provisoria con su fecha.
    assert _uno(f"SELECT estado FROM {H}.habilitacion WHERE codigo = 'HAB-KKKK-4444'") == (
        "PROVISORIA"
    )
    assert str(_uno(f"SELECT vence_el FROM {H}.habilitacion WHERE codigo = 'HAB-KKKK-4444'")) == (
        "2026-11-20"
    )
    assert (
        _uno(
            f"SELECT i.inspector FROM {H}.inspeccion i JOIN {H}.habilitacion h "
            "ON h.id = i.habilitacion_id WHERE h.codigo = 'HAB-JJJJ-3333'"
        )
        == "Inés Inspectora PRUEBA"
    )
    assert (
        _uno(
            f"SELECT s.motivo FROM {H}.habilitacion h JOIN {H}.solicitud s "
            "ON s.id = h.solicitud_id WHERE h.codigo = 'HAB-LLLL-5555'"
        )
        == "Habilitación cargada en suite-tarjeta sin solicitud web."
    )

    # Correr otra vez no duplica, y el informe cuenta lo que ya estaba.
    assert _pase(origen, "--aplicar") == 0
    assert _conteos() == despues
    for tabla, cuantas in {
        "decreto": decretos,
        "inspeccion": 3,
        "solicitud_archivo": 4,
        "habilitacion": 5,
        "padron_foto": 2,
        "relevamiento_foto": 2,
    }.items():
        assert (
            _uno(
                "SELECT (resumen->'reutilizado'->>%s)::int FROM pase.lote "
                "ORDER BY iniciado_en DESC LIMIT 1",
                tabla,
            )
            == cuantas
        ), tabla

    # Deshacer deja todo como estaba (también la configuración).
    lote = _uno(
        "SELECT id FROM pase.lote WHERE estado = 'COPIADO' AND (resumen->'copiado'->>'solicitud')"
        "::int = 7 ORDER BY iniciado_en DESC LIMIT 1"
    )
    assert main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"]) == 0
    assert _conteos() == antes
    assert _uno(f"SELECT provisoria_dias FROM {H}.configuracion WHERE id = 1") == config_antes
    assert _uno("SELECT estado FROM pase.lote WHERE id = %s", lote) == "DESHECHO"


def test_segunda_corrida_trae_solo_lo_que_entro_despues(origen: Path) -> None:
    """Lo que un vecino presenta entre el pase y el cambio del sitio público entra con otra corrida,
    sin pisar lo que Comercio ya cambió en 1908."""
    u = copia_ficticia.U
    assert _pase(origen, "--aplicar") == 0
    antes = _conteos()
    huella = hashlib.sha256(b"SOL-AAAA-2222").hexdigest()
    with psycopg.connect(_url()) as con:
        con.execute(
            f"UPDATE {H}.solicitud SET estado = 'EN_REVISION' WHERE codigo_hash = %s",
            (huella,),
        )
        con.execute(
            f"UPDATE {H}.padron SET nombre_fantasia = 'Editado PRUEBA', version = version + 1 "
            "WHERE id = %s",
            (copia_ficticia.PADRON,),
        )
    with psycopg.connect(_origen_url()) as con:
        columnas = [
            f[0]
            for f in con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
                "AND table_name = 'solicitud' AND column_name NOT IN ('id', 'codigo')",
                (ESQUEMA,),
            ).fetchall()
        ]
        resto = ", ".join(columnas)
        con.execute(
            f"INSERT INTO solicitud (id, codigo, {resto}) SELECT %s, 'SOL-TARD-9999', {resto} "
            "FROM solicitud WHERE codigo = 'SOL-AAAA-2222'",
            (u(990),),
        )
    try:
        assert _pase(origen, "--aplicar") == 0
        assert _conteos() == antes | {"solicitud": antes["solicitud"] + 1}
        nueva = hashlib.sha256(b"SOL-TARD-9999").hexdigest()
        estado = f"SELECT estado FROM {H}.solicitud WHERE codigo_hash = %s"
        assert _uno(estado, nueva) == "RECIBIDA"
        assert _uno(estado, huella) == "EN_REVISION"
        nombre = f"SELECT nombre_fantasia FROM {H}.padron WHERE id = %s"
        assert _uno(nombre, copia_ficticia.PADRON) == "Editado PRUEBA"
        # Unificada en 1908, otra corrida no la vuelve a traer ni la separa.
        with psycopg.connect(_url()) as con:
            con.execute(
                f"UPDATE {H}.solicitud SET unificada_en_id = (SELECT id FROM {H}.solicitud "
                "WHERE codigo_hash = %s) WHERE codigo_hash = %s",
                (huella, nueva),
            )
        total = _conteos()
        assert _pase(origen, "--aplicar") == 0
        assert _conteos() == total
        assert _uno(
            f"SELECT unificada_en_id IS NOT NULL FROM {H}.solicitud WHERE codigo_hash = %s", nueva
        )
    finally:
        with psycopg.connect(_url()) as con:
            con.execute(
                f"UPDATE {H}.solicitud SET unificada_en_id = NULL WHERE codigo_hash = %s",
                (hashlib.sha256(b"SOL-TARD-9999").hexdigest(),),
            )
        # Los de esta prueba (copian 8 solicitudes de origen); el primero lo deshace el fixture.
        with psycopg.connect(_url()) as con:
            lotes = con.execute(
                "SELECT id FROM pase.lote WHERE estado = 'COPIADO' "
                "AND resumen->'origen'->>'solicitud' = '8' ORDER BY id DESC"
            ).fetchall()
        for (lote,) in lotes:
            main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"])


def test_segunda_corrida_trae_los_papeles_sumados_despues(origen: Path) -> None:
    """Un vecino suma papeles en Riva+ a una solicitud que ya pasó: entran en esa, aunque en 1908
    esté unificada en otra, sin tocar su estado ni un papel más nuevo cargado en 1908."""
    u, t0 = copia_ficticia.U, copia_ficticia.T0
    assert _pase(origen, "--aplicar") == 0
    huella = hashlib.sha256(b"SOL-AAAA-2222").hexdigest()
    otra = hashlib.sha256(b"SOL-BBBB-3333").hexdigest()
    papeles = (
        "SELECT string_agg(nombre_archivo || ':' || vigente, ' ' ORDER BY subido_en, a.id) FROM "
        f"{H}.solicitud_archivo a JOIN {H}.solicitud s ON s.id = a.solicitud_id "
        "WHERE s.codigo_hash = %s"
    )
    assert _uno(papeles, huella) == "dni-viejo.pdf:false dni.pdf:true plano.png:true"
    with psycopg.connect(_url()) as con:
        con.execute(
            f"UPDATE {H}.solicitud SET estado = 'EN_REVISION', unificada_en_id = "
            f"(SELECT id FROM {H}.solicitud WHERE codigo_hash = %s) WHERE codigo_hash = %s",
            (otra, huella),
        )
        # En 1908 cambiaron el plano después de lo que va a llegar de Riva+.
        con.execute(
            f"UPDATE {H}.solicitud_archivo SET subido_en = %s WHERE nombre_archivo = 'plano.png'",
            (t0 + timedelta(days=9),),
        )
    antes = _conteos()
    with psycopg.connect(_origen_url()) as con:
        for n, tipo, nombre in (
            (991, "Fotocopia de DNI del titular", "dni-nuevo.pdf"),
            (992, "Boleta de Contribución sobre Inmuebles", "boleta.pdf"),
            (993, "Plano o croquis del local", "plano-tarde.pdf"),
        ):
            con.execute(
                "INSERT INTO solicitud_documento (id, id_solicitud, tipo, nombre_archivo, url, "
                "subido_en) VALUES (%s, %s, %s, %s, '', %s)",
                (u(n), u(101), tipo, nombre, t0 + timedelta(days=1, minutes=n)),
            )
            ruta = origen / "solicitud" / str(u(101)) / str(u(n))
            ruta.write_bytes(copia_ficticia.PDF + nombre.encode())
    esperado = (
        "dni-viejo.pdf:false dni.pdf:false dni-nuevo.pdf:true boleta.pdf:true "
        "plano-tarde.pdf:false plano.png:true"
    )
    lote = None
    try:
        assert _pase(origen) == 0
        assert _conteos() == antes, "el ensayo no guarda"
        assert _pase(origen, "--aplicar") == 0
        lote = _uno("SELECT id FROM pase.lote WHERE estado = 'COPIADO' ORDER BY id DESC LIMIT 1")
        con_nuevos = antes | {"solicitud_archivo": antes["solicitud_archivo"] + 3}
        assert _conteos() == con_nuevos
        assert _uno(papeles, huella) == esperado
        fila = f"SELECT estado || (unificada_en_id IS NOT NULL) FROM {H}.solicitud "
        assert _uno(fila + "WHERE codigo_hash = %s", huella) == "EN_REVISIONtrue"
        notas = f"SELECT count(*) FROM {H}.solicitud_historial WHERE detalle LIKE %s"
        assert _uno(notas, "El titular sumó papeles%") == 1
        # Una corrida más no repite nada, y deshacer deja los papeles como estaban.
        assert _pase(origen, "--aplicar") == 0
        assert _conteos() == con_nuevos and _uno(notas, "El titular sumó papeles%") == 1
    finally:
        with psycopg.connect(_url()) as con:
            con.execute(
                f"UPDATE {H}.solicitud SET unificada_en_id = NULL WHERE codigo_hash = %s", (huella,)
            )
        if lote:
            ultimo = _uno("SELECT id FROM pase.lote WHERE estado = 'COPIADO' ORDER BY id DESC")
            for cual in dict.fromkeys((str(ultimo), str(lote))):
                main(["deshacer", "--lote", cual, "--destino", _url(), "--aplicar"])
    assert _conteos() == antes
    assert _uno(papeles, huella) == "dni-viejo.pdf:false dni.pdf:true plano.png:true"


def test_se_pueden_dejar_afuera_las_que_tienen_decreto(origen: Path) -> None:
    """Con --sin-decretos el trámite entero queda en suite-tarjeta, y otra corrida lo trae."""
    antes = _conteos()
    assert _pase(origen, "--sin-decretos", "--aplicar") == 0
    sin = _conteos()
    # Dos habilitaciones con decreto; una tenía solicitud, con un papel. La otra no tenía.
    assert sin["decreto"] == antes["decreto"]
    assert sin["habilitacion"] == antes["habilitacion"] + 3
    assert sin["solicitud"] == antes["solicitud"] + 6
    assert sin["solicitud_archivo"] == antes["solicitud_archivo"] + 3
    assert sin["inspeccion"] == antes["inspeccion"] + 1
    assert sin["parada"] == antes["parada"] + 4
    parada = f"SELECT habilitacion_id FROM {H}.parada WHERE id = %s"
    unida = copia_ficticia.U(502)
    assert _uno(parada, unida) is None
    excluido = _uno(
        "SELECT resumen->'excluido' FROM pase.lote WHERE estado = 'COPIADO' "
        "ORDER BY iniciado_en DESC LIMIT 1"
    )
    assert isinstance(excluido, dict)
    assert {k: excluido.get(k) for k in ("habilitacion", "decreto", "solicitud", "inspeccion")} == {
        "habilitacion": 2,
        "decreto": 2,
        "solicitud": 1,
        "inspeccion": 2,
    }
    # Una solicitud aprobada nunca queda sin su habilitación.
    assert (
        _uno(
            f"SELECT count(*) FROM {H}.solicitud s JOIN pase.registro r ON r.id_destino = "
            f"s.id::text WHERE s.estado = 'APROBADA' AND NOT EXISTS (SELECT 1 FROM "
            f"{H}.habilitacion h WHERE h.solicitud_id = s.id)"
        )
        == 0
    )
    # Repetir con la misma opción no cambia nada.
    assert _pase(origen, "--sin-decretos", "--aplicar") == 0
    assert _conteos() == sin

    # Sin la opción entran las que faltaban y la parada vuelve a tener su habilitación.
    assert _pase(origen, "--aplicar") == 0
    todo = _conteos()
    assert todo["decreto"] == antes["decreto"] + 2
    assert todo["habilitacion"] == antes["habilitacion"] + 5
    assert todo["solicitud"] == antes["solicitud"] + 8
    assert todo["solicitud_archivo"] == antes["solicitud_archivo"] + 4
    assert _uno(parada, unida) is not None

    # Deshacer solo esa última tanda deja lo anterior.
    lote = _uno(
        "SELECT id FROM pase.lote WHERE estado = 'COPIADO' ORDER BY iniciado_en DESC LIMIT 1"
    )
    assert main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"]) == 0
    assert _conteos() == sin
    assert _uno(parada, unida) is None


def test_quitar_los_datos_de_ejemplo(origen: Path) -> None:
    """Saca solo lo que cargó el programa de ejemplos de suite-tarjeta, y no vuelve a entrar."""
    u = copia_ficticia.U
    base = _conteos()
    # Una habilitación sin solicitud ni historial y una ruta, como las deja ese programa. El primer
    # pase no las reconoce (todavía sin la marca): entran, como pasó el 25/12/2026.
    with psycopg.connect(_origen_url()) as con:
        con.execute(
            "INSERT INTO habilitacion (id, codigo_verificacion, estado, nombre, rubro, domicilio, "
            "emitida_en, vence_el, prorrogas_usadas, observaciones, inspeccion_conforme, "
            "creado_en, actualizado_en) VALUES (%s, 'HAB-NNNN-7777', 'provisoria', "
            "'Muestra PRUEBA', '', 'Calle Prueba Uno 1', '2026-11-01', '2026-12-28', 0, '', "
            "false, now(), now())",
            (u(971),),
        )
        con.execute(
            "INSERT INTO ruta (id, nombre, fecha, estado, creado_por, tipo) VALUES "
            "(%s, 'Muestra PRUEBA', current_date, 'planificada', %s, 'habilitacion')",
            (ejemplos.RUTA, copia_ficticia.AGENTE),
        )
        con.execute(
            "INSERT INTO parada_ruta (id, id_ruta, orden, nombre) VALUES (%s, %s, 0, 'PRUEBA')",
            (u(972), ejemplos.RUTA),
        )
        con.execute(
            "INSERT INTO reclamo SELECT (jsonb_populate_record(r, jsonb_build_object("
            "'id', %s::text, 'codigo', 'REC-PRUE-0973', 'numero_seguimiento', 99973))).* "
            "FROM reclamo r LIMIT 1",
            (str(u(973)),),
        )
        con.execute("UPDATE parada_ruta SET id_reclamo = %s WHERE id = %s", (u(973), u(972)))
    assert _pase(origen, "--aplicar") == 0
    con_ejemplos = _conteos()
    with psycopg.connect(_origen_url()) as con:
        con.execute(
            "UPDATE habilitacion SET observaciones = %s WHERE id = %s", (ejemplos.MARCA, u(971))
        )
        con.execute(
            "UPDATE ruta SET creado_por = %s WHERE id = %s", (ejemplos.ACTOR, ejemplos.RUTA)
        )
    with psycopg.connect(_url()) as con:
        con.execute(
            f"UPDATE {H}.habilitacion SET observaciones = %s WHERE codigo = 'HAB-NNNN-7777'",
            (ejemplos.MARCA,),
        )
    quitar = ["quitar-ejemplos", "--destino", _url()]
    limpio = con_ejemplos | {
        t: con_ejemplos[t] - 1 for t in ("solicitud", "habilitacion", "ruta", "parada")
    }
    limpio["derivacion"] = con_ejemplos["derivacion"] - 1

    assert main(quitar) == 0  # sin --aplicar no borra
    assert _conteos() == con_ejemplos

    # Si alguien ya trabajó encima, no se borra nada.
    hab = _uno(f"SELECT id FROM {H}.habilitacion WHERE codigo = 'HAB-NNNN-7777'")
    with psycopg.connect(_url()) as con:
        con.execute(
            f"INSERT INTO {H}.habilitacion_historial (id, habilitacion_id, estado_anterior, "
            "estado_nuevo, detalle, por, fecha) VALUES (%s, %s, 'PROVISORIA', 'PROVISORIA', "
            "'Posterior PRUEBA', 'PRUEBA', now())",
            (u(974), hab),
        )
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        main([*quitar, "--aplicar"])
    assert _conteos() == con_ejemplos
    with psycopg.connect(_url()) as con:
        con.execute(f"DELETE FROM {H}.habilitacion_historial WHERE id = %s", (u(974),))

    assert main([*quitar, "--aplicar"]) == 0
    assert _conteos() == limpio
    assert main([*quitar, "--aplicar"]) == 0  # repetirlo no saca nada más
    assert _conteos() == limpio

    # Un pase posterior no los vuelve a traer.
    assert _pase(origen, "--aplicar") == 0
    assert _conteos() == limpio

    # Y deshacer el pase sigue dejando todo como estaba.
    lote = _uno(
        "SELECT id FROM pase.lote WHERE estado = 'COPIADO' AND "
        "(resumen->'copiado'->>'solicitud')::int = 7 ORDER BY iniciado_en DESC LIMIT 1"
    )
    assert main(["deshacer", "--lote", str(lote), "--destino", _url(), "--aplicar"]) == 0
    assert _conteos() == base


def _fila(sql: str, *valores: object) -> tuple[object, ...]:
    with psycopg.connect(_url()) as con:
        fila = con.execute(sql, valores).fetchone()
        assert fila is not None
        return tuple(fila)


def test_padron_rutas_y_visitas(origen: Path, capsys: pytest.CaptureFixture[str]) -> None:
    u = copia_ficticia.U
    assert _pase(origen, "--aplicar") == 0
    salida = capsys.readouterr().out
    assert "1 ruta(s) de adhesión a la tarjeta quedan en Riva+." in salida
    assert "Solicitudes que parecen de prueba" in salida
    # El informe no lleva datos de nadie.
    for privado in ("Vecina Reservada", "2641111111", "prueba.invalid", "30-99999999", "90000000"):
        assert privado not in salida

    assert "De 4 relevado(s), 1 ya están unidos a un comercio del padrón y 1 coinciden" in salida
    assert "padrón con datos de investigación | 1 | 1 | 0" in salida

    # Los relevados sin inscripción entran aparte, sin el CUIT provisorio ni lo de la tarjeta.
    posible = _fila(
        f"SELECT posible_nuevo, cuit, domicilio_encontrado, origen FROM {H}.padron WHERE id = %s",
        u(401),
    )
    assert posible == (True, "", "Calle Muñoz Prueba 401", "CAPTACION")
    assert _uno(f"SELECT count(*) FROM {H}.padron WHERE id = %s", u(403)) == 0
    assert _uno(f"SELECT count(*) FROM {H}.padron WHERE id = %s", u(404)) == 0
    repetido = f"SELECT padron_id::text FROM {H}.padron_nota WHERE texto LIKE 'También relevado%%'"
    assert _uno(repetido) == str(copia_ficticia.PADRON)
    dudoso = _uno(f"SELECT texto FROM {H}.padron_nota WHERE padron_id = %s", u(402))
    horario = _uno(f"SELECT texto FROM {H}.padron_nota WHERE padron_id = %s", u(401))
    assert horario == "Horarios relevados: lunes 09:00 a 13:00."
    assert "PRUEBA-0001, PRUEBA-0002" in str(dudoso)
    assert "comercio a investigar | 2 | 2 | 0" in salida

    # El comercio conserva su id; la ñ se puede buscar.
    padron = _fila(
        f"SELECT cuit, investigado, busqueda FROM {H}.padron WHERE id = %s", copia_ficticia.PADRON
    )
    assert padron[:2] == ("30999999991", True) and "nandu" in str(padron[2])
    assert _fila(f"SELECT nombre_normalizado FROM {H}.calle WHERE id = %s", u(323)) == (
        "munoz prueba",
    )
    # El trámite apuntaba al buscador de suite-tarjeta: queda unido al padrón.
    huella = hashlib.sha256(b"SOL-AAAA-2222").hexdigest()
    assert _uno(f"SELECT padron_id FROM {H}.solicitud WHERE codigo_hash = %s", huella) == (
        copia_ficticia.PADRON
    )
    pedida = f"SELECT inspeccion_pedida_en IS NOT NULL FROM {H}.habilitacion WHERE codigo = %s"
    assert _uno(pedida, "HAB-HHHH-2222") is True
    assert _uno(pedida, "HAB-JJJJ-3333") is False

    parada = f"SELECT resultado, conforme, relevamiento_id FROM {H}.parada WHERE id = %s"
    assert _fila(parada, u(502)) == ("visitada", True, u(501))
    assert _uno(f"SELECT estado FROM {H}.ruta WHERE id = %s", u(504)) == "planificada"
    assert _uno(f"SELECT resumen->>'visitas_en_ruta' FROM {H}.ruta WHERE id = %s", u(503)) == "1"
    derivacion = f"SELECT estado, domicilio FROM {H}.derivacion WHERE externo_id = %s"
    assert _fila(derivacion, str(u(511))) == ("EN_RUTA", "Prueba Uno 50 (Este)")
    assert (
        _uno(f"SELECT datos->'control'->0->>'texto' FROM {H}.relevamiento WHERE id = %s", u(501))
        == "Matafuegos PRUEBA"
    )
    foto = (
        f"SELECT contenido FROM {H}.relevamiento_foto WHERE relevamiento_id = %s "
        "AND tipo_foto = 'firma'"
    )
    assert _uno(foto, u(501)) == copia_ficticia.PNG + b"firma"
    # Credencial: pasa la foto, no el QR. Sin correo verificado queda sin usuario.
    inspector = f"SELECT email, activo, credencial_codigo, foto FROM {H}.inspector WHERE id = %s"
    assert _fila(inspector, copia_ficticia.INSPECTOR) == (
        "inés@prueba.invalid",
        True,
        None,
        copia_ficticia.PNG + b"cara",
    )
    assert _fila(inspector, copia_ficticia.SIN_CORREO)[:2] == ("", False)


def test_con_errores_no_queda_nada(origen: Path) -> None:
    """Un problema al final de la copia deshace todo lo anterior."""
    u = copia_ficticia.U
    antes = _conteos()
    with psycopg.connect(_origen_url()) as con:
        for n in (1, 2):
            con.execute(
                "INSERT INTO ruta (id, nombre, fecha, id_inspector, estado, creado_por) VALUES "
                "(%s, 'Ruta PRUEBA', current_date + 5, %s, 'planificada', %s)",
                (u(900 + n), copia_ficticia.INSPECTOR, copia_ficticia.AGENTE),
            )
    assert _pase(origen, "--aplicar") == 1
    assert _conteos() == antes
    # También si se corta de golpe, sin llegar a armar el informe.
    with psycopg.connect(_origen_url()) as con:
        con.execute("DELETE FROM ruta WHERE id = %s", (u(902),))
        con.execute("ALTER TABLE parada_ruta RENAME TO parada_rota")
    with pytest.raises(psycopg.errors.UndefinedTable):
        _pase(origen, "--aplicar")
    assert _conteos() == antes


def test_no_se_deshace_si_ya_se_trabajo_encima(origen: Path) -> None:
    """Después del corte, volver atrás no puede llevarse lo que cargó la oficina."""
    assert _pase(origen, "--aplicar") == 0
    lote = str(
        _uno("SELECT id FROM pase.lote WHERE estado = 'COPIADO' ORDER BY iniciado_en DESC LIMIT 1")
    )
    nota = "INSERT INTO habilitaciones.padron_nota (id, padron_id, texto, por, fecha) VALUES "
    nota += "(gen_random_uuid(), %s, 'PRUEBA posterior', 'PRUEBA', now())"
    with psycopg.connect(_url()) as con:
        con.execute(nota, (copia_ficticia.PADRON,))
    despues = _conteos()
    try:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            main(["deshacer", "--lote", lote, "--destino", _url(), "--aplicar"])
        assert _conteos() == despues
    finally:
        with psycopg.connect(_url()) as con:
            con.execute(f"DELETE FROM {H}.padron_nota WHERE texto = 'PRUEBA posterior'")
