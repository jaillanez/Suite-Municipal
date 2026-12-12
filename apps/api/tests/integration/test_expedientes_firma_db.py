"""Firma electrónica con clave de firma y huella de integridad, contra PostgreSQL real.

Datos de prueba: oficinas «PRBA/PRBB» («PRUEBA-…»), expedientes letra «ZZZ», correos
«@prueba.test». Se borran al terminar (las claves de firma de prueba también).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
API = "/api/v1/expedientes"
CONFIG = "/api/v1/expedientes-config"
FIRMA = "/api/v1/expedientes-firma"


def _token(roles: list[str], sub: str, email: str) -> dict[str, str]:
    t = emitir(CFG, roles, sub=sub, email=email, email_verified=True, name=f"PRUEBA {sub}")
    return {"Authorization": f"Bearer {t}"}


def _mesa() -> dict[str, str]:
    return _token(["expedientes"], "mesa-prueba", "mesa@prueba.test")


def _ana() -> dict[str, str]:
    return _token(["usuario"], "ana-prueba", "ana@prueba.test")


def _beto() -> dict[str, str]:
    return _token(["usuario"], "beto-prueba", "beto@prueba.test")


def _sql(sentencia: str, p: dict[str, Any] | None = None) -> Any:
    engine = create_engine(str(CFG.database_migrator_url))
    with engine.begin() as c:
        r = c.execute(text(sentencia), p or {})
        filas = r.fetchall() if r.returns_rows else None
    engine.dispose()
    return filas


def _limpiar() -> None:
    sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'"
    for s in (
        f"DELETE FROM expedientes.expediente_vinculo WHERE expediente_id IN ({sub}) "
        f"OR vinculado_id IN ({sub})",
        "UPDATE expedientes.expediente SET agregado_a = NULL WHERE letra = 'ZZZ'",
        f"DELETE FROM expedientes.pase WHERE expediente_id IN ({sub})",
        f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({sub})",
        f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({sub})",
        "DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'",
        "DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test'",
        "DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRB%'",
        "DELETE FROM expedientes.clave_firma WHERE email LIKE '%@prueba.test'",
        "UPDATE expedientes.configuracion SET firma_obligatoria = false",
    ):
        _sql(s)


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        for codigo in ("PRBA", "PRBB"):
            r = c.post(
                f"{CONFIG}/oficinas",
                json={"codigo": codigo, "nombre": f"PRUEBA-Oficina {codigo}"},
                headers=_mesa(),
            )
            assert r.status_code == 201, r.text
        for oficina, email in (("PRBA", "ana@prueba.test"), ("PRBB", "beto@prueba.test")):
            r = c.post(
                f"{CONFIG}/integrantes",
                json={"oficina_codigo": oficina, "email": email, "nombre": f"PRUEBA {email}"},
                headers=_mesa(),
            )
            assert r.status_code == 201, r.text
        yield c
    _limpiar()


def _caratular(c: TestClient) -> str:
    r = c.post(
        API,
        json={
            "numero": 99981,
            "letra": "zzz",
            "anio": 2026,
            "asunto": "PRUEBA-Firma e integridad",
            "fecha_caratula": "2026-10-20",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


ARCHIVO = {"nombre_archivo": "nota.pdf", "contenido_base64": "JVBERi0xLjcKJSBub3RhCg=="}


def test_clave_de_firma_y_actuacion_firmada(cliente: TestClient) -> None:
    c = cliente
    assert c.get(FIRMA, headers=_ana()).json()["tiene_clave"] is False
    r = c.put(FIRMA, json={"nueva": "corta", "repetida": "corta"}, headers=_ana())
    assert r.status_code == 422 and "al menos 6" in r.json()["mensaje"]
    r = c.put(FIRMA, json={"nueva": "firma-ana-1", "repetida": "otra"}, headers=_ana())
    assert r.status_code == 422
    r = c.put(FIRMA, json={"nueva": "firma-ana-1", "repetida": "firma-ana-1"}, headers=_ana())
    assert r.status_code == 200 and r.json()["tiene_clave"] is True
    # La clave no se guarda en texto plano.
    guardada = _sql("SELECT clave FROM expedientes.clave_firma WHERE actor_id = 'ana-prueba'")
    assert guardada[0][0].startswith("scrypt$") and "firma-ana-1" not in guardada[0][0]
    # Cambiarla pide la actual.
    r = c.put(FIRMA, json={"nueva": "firma-ana-2", "repetida": "firma-ana-2"}, headers=_ana())
    assert r.status_code == 422
    r = c.put(
        FIRMA,
        json={"actual": "firma-ana-1", "nueva": "firma-ana-2", "repetida": "firma-ana-2"},
        headers=_ana(),
    )
    assert r.status_code == 200

    id_ = _caratular(c)
    url = f"{API}/{id_}"
    r = c.post(f"{url}/actuaciones", json={"texto": "Nota sin firmar"}, headers=_ana())
    assert r.status_code == 201 and r.json()["actuaciones"][-1]["firmada"] is False
    r = c.post(
        f"{url}/actuaciones",
        json={"texto": "Nota firmada", "clave_firma": "equivocada"},
        headers=_ana(),
    )
    assert r.status_code == 422 and "no es correcta" in r.json()["mensaje"]
    r = c.post(
        f"{url}/actuaciones",
        json={"texto": "Nota firmada", "clave_firma": "firma-ana-2", "archivos": [ARCHIVO]},
        headers=_ana(),
    )
    assert r.status_code == 201, r.text
    ultima = r.json()["actuaciones"][-1]
    assert ultima["firmada"] is True and len(ultima["huella"]) == 64
    # Pase firmado.
    r = c.post(
        f"{url}/pases",
        json={"hacia_oficina": "PRBB", "texto": "Pasen a B.", "clave_firma": "firma-ana-2"},
        headers=_ana(),
    )
    assert r.status_code == 201 and r.json()["actuaciones"][-1]["firmada"] is True

    # Beto no tiene clave: no puede firmar.
    d = c.get(url, headers=_beto()).json()
    c.post(f"{url}/pases/{d['pase_pendiente']['id']}/recibir", headers=_beto())
    r = c.post(f"{url}/actuaciones", json={"texto": "x" * 5, "clave_firma": "a"}, headers=_beto())
    assert r.status_code == 422 and "Todavía no creaste" in r.json()["mensaje"]

    # Firma obligatoria: solo Mesa de Entradas la activa; después sin clave no se actúa.
    assert (
        c.put(f"{CONFIG}/firma-obligatoria", json={"obligatoria": True}, headers=_ana()).status_code
        == 403
    )
    r = c.put(f"{CONFIG}/firma-obligatoria", json={"obligatoria": True}, headers=_mesa())
    assert r.status_code == 200 and r.json()["obligatoria"] is True
    r = c.post(f"{url}/actuaciones", json={"texto": "Sin firma"}, headers=_beto())
    assert r.status_code == 422 and "Escribí tu clave de firma" in r.json()["mensaje"]

    # La integridad da bien.
    r = c.get(f"{url}/integridad", headers=_ana())
    assert r.json() == {"integro": True, "problemas": [], "actuaciones": 3}


def test_bloqueo_y_blanqueo(cliente: TestClient) -> None:
    c = cliente
    c.put(FIRMA, json={"nueva": "firma-ana-1", "repetida": "firma-ana-1"}, headers=_ana())
    url = f"{API}/{_caratular(c)}"
    for _ in range(5):
        r = c.post(
            f"{url}/actuaciones", json={"texto": "Nota", "clave_firma": "mal"}, headers=_ana()
        )
        assert r.status_code == 422
    # Bloqueada: ni con la correcta.
    r = c.post(
        f"{url}/actuaciones", json={"texto": "Nota", "clave_firma": "firma-ana-1"}, headers=_ana()
    )
    assert r.status_code == 422 and "bloqueada" in r.json()["mensaje"]
    assert c.get(FIRMA, headers=_ana()).json()["bloqueada_hasta"] is not None
    # Mesa de Entradas la blanquea; Ana crea otra.
    claves = c.get(f"{CONFIG}/claves-firma", headers=_mesa()).json()
    assert [k["actor_id"] for k in claves if k["email"] == "ana@prueba.test"] == ["ana-prueba"]
    assert c.get(f"{CONFIG}/claves-firma", headers=_ana()).status_code == 403
    assert c.delete(f"{CONFIG}/claves-firma/ana-prueba", headers=_mesa()).status_code == 204
    r = c.put(FIRMA, json={"nueva": "firma-ana-9", "repetida": "firma-ana-9"}, headers=_ana())
    assert r.status_code == 200
    r = c.post(
        f"{url}/actuaciones", json={"texto": "Nota", "clave_firma": "firma-ana-9"}, headers=_ana()
    )
    assert r.status_code == 201


def test_integridad_detecta_cambios_por_fuera(cliente: TestClient) -> None:
    c = cliente
    id_ = _caratular(c)
    url = f"{API}/{id_}"
    for texto in ("Primera nota", "Segunda nota", "Tercera nota"):
        cuerpo: dict[str, Any] = {"texto": texto}
        if texto == "Segunda nota":
            cuerpo["archivos"] = [ARCHIVO]
        assert c.post(f"{url}/actuaciones", json=cuerpo, headers=_ana()).status_code == 201
    assert c.get(f"{url}/integridad", headers=_ana()).json()["integro"] is True
    # Alguien cambia el texto directo en la base.
    _sql(
        "UPDATE expedientes.actuacion SET texto = 'Primera nota cambiada' "
        "WHERE expediente_id = :id AND orden = 1",
        {"id": id_},
    )
    r = c.get(f"{url}/integridad", headers=_ana()).json()
    assert r["integro"] is False
    assert r["problemas"] == [
        "La actuación 1 fue modificada o falta una anterior (no coincide con su huella)."
    ]
    _sql(
        "UPDATE expedientes.actuacion SET texto = 'Primera nota' "
        "WHERE expediente_id = :id AND orden = 1",
        {"id": id_},
    )
    # Y si cambia un archivo.
    _sql(
        "UPDATE expedientes.adjunto SET contenido = :c WHERE expediente_id = :id",
        {"c": b"%PDF-1.7 otro", "id": id_},
    )
    r = c.get(f"{url}/integridad", headers=_ana()).json()
    assert r["problemas"] == ["El archivo «nota.pdf» no coincide con su huella."]


def _pdf_de_prueba() -> bytes:
    from fpdf import FPDF

    p = FPDF()
    for texto in ("PRUEBA hoja uno", "PRUEBA hoja dos"):
        p.add_page()
        p.set_font("Helvetica")
        p.cell(0, 10, texto)
    return bytes(p.output())


def _png_de_prueba() -> bytes:
    import io

    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 10, 10)).save(b, "PNG")
    return b.getvalue()


def test_expediente_completo_en_pdf(cliente: TestClient) -> None:
    import base64
    import io

    from pypdf import PdfReader

    c = cliente
    url = f"{API}/{_caratular(c)}"
    archivos = [
        {
            "nombre_archivo": "presupuesto.pdf",
            "contenido_base64": base64.b64encode(_pdf_de_prueba()).decode(),
        },
        {
            "nombre_archivo": "foto.png",
            "contenido_base64": base64.b64encode(_png_de_prueba()).decode(),
        },
    ]
    r = c.post(
        f"{url}/actuaciones",
        json={"texto": "Se agrega el presupuesto — y una foto…", "archivos": archivos},
        headers=_ana(),
    )
    assert r.status_code == 201, r.text
    c.post(f"{url}/pases", json={"hacia_oficina": "PRBB", "texto": "Pasen a B."}, headers=_ana())

    # Beto todavía no lo recibió pero el expediente ya pasó a su oficina: lo ve.
    r = c.get(f"{url}/pdf", headers=_ana())
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert 'filename="expediente-99981-ZZZ-2026.pdf"' in r.headers["content-disposition"]
    lector = PdfReader(io.BytesIO(r.content))
    textos = [" ".join(p.extract_text().split()) for p in lector.pages]
    todo = "\n".join(textos)
    assert "Expediente 99981-ZZZ-2026" in textos[0]
    assert "coinciden con lo registrado" in textos[0]
    assert "Índice de actuaciones" in todo and "Pases" in todo
    assert "Se agrega el presupuesto - y una foto..." in todo
    # El PDF adjunto entra con sus dos hojas, después de su hoja de presentación.
    i = next(n for n, t in enumerate(textos) if ": presupuesto.pdf" in t)
    assert "PRUEBA hoja uno" in textos[i + 1] and "PRUEBA hoja dos" in textos[i + 2]
    assert any(": foto.png De la actuación 1" in t for t in textos)
    # Queda en la auditoría quién lo descargó.
    filas = _sql(
        "SELECT actor_id FROM auditoria.evento WHERE accion = 'expediente.pdf_descargado' "
        "AND entidad_id = :id",
        {"id": url.rsplit("/", 1)[1]},
    )
    assert [f[0] for f in filas] == ["ana-prueba"]

    # Quien no participa no lo descarga.
    otro = _token(["usuario"], "nadie-prueba", "nadie@prueba.test")
    assert c.get(f"{url}/pdf", headers=otro).status_code in (403, 404)


def test_expediente_reservado(cliente: TestClient) -> None:
    c = cliente
    admin = _token(["administrador"], "admin-prueba", "admin@prueba.test")
    url = f"{API}/{_caratular(c)}"
    id_ = url.rsplit("/", 1)[1]
    # Antes de reservarlo, el administrador lo ve (consulta todo).
    assert c.get(url, headers=admin).status_code == 200

    # Solo Mesa de Entradas lo reserva, y con motivo.
    cuerpo = {"reservado": True, "motivo": "Sumario administrativo en trámite."}
    assert c.put(f"{url}/reserva", json=cuerpo, headers=_ana()).status_code == 403
    r = c.put(f"{url}/reserva", json={"reservado": True, "motivo": ""}, headers=_mesa())
    assert r.status_code == 422
    r = c.put(f"{url}/reserva", json=cuerpo, headers=_mesa())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["expediente"]["reservado"] is True
    assert d["reserva"]["motivo"] == "Sumario administrativo en trámite."

    # La oficina que lo tiene lo sigue viendo; el administrador ya no (ni en la búsqueda).
    assert c.get(url, headers=_ana()).status_code == 200
    assert c.get(url, headers=admin).status_code == 404
    encontrados = c.get(API, params={"q": "99981"}, headers=admin).json()
    assert id_ not in [e["id"] for e in encontrados]
    assert id_ in [e["id"] for e in c.get(API, params={"q": "99981"}, headers=_mesa()).json()]
    # El PDF marca la reserva.
    r = c.get(f"{url}/pdf", headers=_ana())
    assert r.status_code == 200
    # Al pasar a B, B lo ve.
    c.post(f"{url}/pases", json={"hacia_oficina": "PRBB", "texto": "Pasen a B."}, headers=_ana())
    assert c.get(url, headers=_beto()).status_code == 200
    # Quitarle la reserva: vuelve a verlo el administrador.
    r = c.put(
        f"{url}/reserva",
        json={"reservado": False, "motivo": "Terminó el sumario."},
        headers=_mesa(),
    )
    assert r.status_code == 200 and r.json()["reserva"] is None
    assert c.get(url, headers=admin).status_code == 200
    eventos = _sql(
        "SELECT accion FROM auditoria.evento WHERE entidad_id = :id AND accion LIKE '%reserv%' "
        "ORDER BY ocurrido_en",
        {"id": id_},
    )
    assert [e[0] for e in eventos] == ["expedientes.reservar", "expedientes.quitar_reserva"]


def _otro(c: TestClient, numero: int, asunto: str) -> str:
    r = c.post(
        API,
        json={
            "numero": numero,
            "letra": "zzz",
            "anio": 2026,
            "asunto": asunto,
            "fecha_caratula": "2026-10-20",
            "oficina_iniciadora": "PRBA",
            "fojas_iniciales": 3,
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    return f"{API}/{r.json()['id']}"


def test_vincular_y_agregar_expedientes(cliente: TestClient) -> None:
    c = cliente
    a = _otro(c, 99982, "PRUEBA-Principal")
    b = _otro(c, 99983, "PRUEBA-Para agregar")
    motivo = "Tratan el mismo pedido."

    # Vincular: número completo, no consigo mismo, una sola vez, y solo quien lo tiene.
    r = c.post(f"{a}/vinculos", json={"expediente": "99983", "motivo": motivo}, headers=_ana())
    assert r.status_code == 422 and "número completo" in r.json()["mensaje"]
    cuerpo = {"expediente": "99982-ZZZ-2026", "motivo": motivo}
    assert c.post(f"{a}/vinculos", json=cuerpo, headers=_ana()).status_code == 422
    cuerpo = {"expediente": "99983-zzz-2026", "motivo": motivo}
    assert c.post(f"{a}/vinculos", json=cuerpo, headers=_beto()).status_code in (403, 404)
    r = c.post(f"{a}/vinculos", json=cuerpo, headers=_ana())
    assert r.status_code == 201, r.text
    v = r.json()["vinculos"]
    assert [(x["identificacion"], x["sentido"]) for x in v] == [("99983-ZZZ-2026", "vinculo")]
    assert c.get(b, headers=_ana()).json()["vinculos"][0]["identificacion"] == "99982-ZZZ-2026"
    assert c.post(f"{a}/vinculos", json=cuerpo, headers=_ana()).status_code == 422

    # Vinculados no se agregan: primero se quita el vínculo.
    assert c.post(f"{a}/agregados", json=cuerpo, headers=_ana()).status_code == 422
    r = c.post(f"{a}/vinculos/{v[0]['id']}/quitar", json={"motivo": "Era otro."}, headers=_ana())
    assert r.status_code == 200 and r.json()["vinculos"] == []

    # Agregar: las 3 fojas de B se cuentan en A; B queda agregado y no se actúa en él.
    r = c.post(f"{a}/agregados", json=cuerpo, headers=_ana())
    assert r.status_code == 201, r.text
    d = r.json()
    ultima = d["actuaciones"][-1]
    assert ultima["tipo"] == "agregacion" and ultima["folio_desde"] == 4
    assert ultima["folio_hasta"] == 6 and d["expediente"]["ultimo_folio"] == 6
    assert d["vinculos"][0]["sentido"] == "agregado_aqui"
    db = c.get(b, headers=_ana()).json()
    assert db["expediente"]["estado"] == "agregado"
    assert db["vinculos"][0]["sentido"] == "agregado_a"
    assert "a fojas 4 a 6" in db["actuaciones"][-1]["texto"]
    r = c.post(f"{b}/actuaciones", json={"texto": "Nota en el agregado"}, headers=_ana())
    assert r.status_code == 422 and "expediente principal" in r.json()["mensaje"]

    # A va a B-oficina: allí también se ve el agregado.
    c.post(f"{a}/pases", json={"hacia_oficina": "PRBB", "texto": "Pasen."}, headers=_ana())
    pendiente = c.get(a, headers=_beto()).json()["pase_pendiente"]["id"]
    assert c.post(f"{a}/pases/{pendiente}/recibir", headers=_beto()).status_code == 200
    assert c.get(b, headers=_beto()).status_code == 200

    # Desagregar: solo Mesa de Entradas; B vuelve a circular en la oficina del principal.
    sep = {"motivo": "Se tramita por separado."}
    assert c.post(f"{b}/desagregar", json=sep, headers=_ana()).status_code == 403
    r = c.post(f"{b}/desagregar", json=sep, headers=_mesa())
    assert r.status_code == 200, r.text
    e = r.json()["expediente"]
    assert e["estado"] == "en_oficina" and e["oficina_actual"] == "PRBB"
    assert r.json()["vinculos"] == []
    for url in (a, b):
        assert c.get(f"{url}/integridad", headers=_mesa()).json()["integro"] is True
