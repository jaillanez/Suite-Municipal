"""Expedientes contra PostgreSQL real: carátula, actuaciones foliadas, pases, archivo y permisos.

Datos de prueba identificables y separados de los reales: oficinas «PRBA/PRBB/PRBC» con nombre
«PRUEBA-…», expedientes con letra «ZZZ», integrantes «@prueba.test». Se borran al terminar con el
rol dueño del esquema (la API no puede borrar). Los eventos de auditoría no se borran nunca.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
API = "/api/v1/expedientes"
CONFIG = "/api/v1/expedientes-config"
PDF = b"%PDF-1.7\n% nota de prueba\n"


def _token(roles: list[str], sub: str, email: str, verificado: bool = True) -> dict[str, str]:
    t = emitir(CFG, roles, sub=sub, email=email, email_verified=verificado, name=f"PRUEBA {sub}")
    return {"Authorization": f"Bearer {t}"}


def _mesa() -> dict[str, str]:
    return _token(["expedientes"], "mesa-prueba", "mesa@prueba.test")


def _ana() -> dict[str, str]:  # integra PRBA
    return _token(["usuario"], "ana-prueba", "ANA@prueba.test")


def _beto() -> dict[str, str]:  # integra PRBB
    return _token(["usuario"], "beto-prueba", "beto@prueba.test")


def _admin() -> dict[str, str]:  # administrador, no integra ninguna oficina
    return _token(["administrador"], "admin-prueba", "admin@prueba.test")


def _ajeno() -> dict[str, str]:
    return _token(["usuario"], "ajeno-prueba", "ajeno@prueba.test")


def _sql(sentencias: list[tuple[str, dict[str, Any]]]) -> None:
    engine = create_engine(str(CFG.database_migrator_url))
    with engine.begin() as c:
        for s, p in sentencias:
            c.execute(text(s), p)
    engine.dispose()


def _limpiar() -> None:
    sub = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'"
    _sql(
        [
            (f"DELETE FROM expedientes.pase WHERE expediente_id IN ({sub})", {}),
            (f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({sub})", {}),
            (f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({sub})", {}),
            ("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'", {}),
            ("DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRB%'", {}),
        ]
    )


def _eventos(accion: str) -> int:
    engine = create_engine(str(CFG.database_url))
    with engine.connect() as c:
        n = c.execute(
            text("SELECT count(*) FROM auditoria.evento WHERE accion = :a"), {"a": accion}
        ).scalar_one()
    engine.dispose()
    return int(n)


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c
    _limpiar()


def _oficinas_e_integrantes(c: TestClient) -> None:
    for codigo, nombre in [("PRBA", "PRUEBA-Oficina A"), ("PRBB", "PRUEBA-Oficina B")]:
        r = c.post(f"{CONFIG}/oficinas", json={"codigo": codigo, "nombre": nombre}, headers=_mesa())
        assert r.status_code == 201, r.text
    for oficina, email, nombre in [
        ("PRBA", "ana@prueba.test", "PRUEBA Ana"),
        ("PRBB", "beto@prueba.test", "PRUEBA Beto"),
    ]:
        r = c.post(
            f"{CONFIG}/integrantes",
            json={"oficina_codigo": oficina, "email": email, "nombre": nombre},
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text


def _caratular(c: TestClient, numero: int = 99991, **cambios: Any) -> dict[str, Any]:
    datos = {
        "numero": numero,
        "letra": "zzz",
        "anio": 2026,
        "asunto": "PRUEBA-Solicita compra de insumos ficticios",
        "fecha_caratula": "2026-10-20",
        "oficina_iniciadora": "PRBA",
        "fojas_iniciales": 2,
    }
    datos.update(cambios)
    r = c.post(API, json=datos, headers=_mesa())
    assert r.status_code == 201, r.text
    return r.json()


def test_quien_no_integra_una_oficina_no_entra(cliente: TestClient) -> None:
    r = cliente.get(f"{API}/acceso", headers=_ajeno())
    assert r.status_code == 200
    assert r.json()["participa"] is False
    assert r.json()["oficinas"] == []
    assert cliente.get(f"{API}/bandeja", headers=_ajeno()).status_code == 403
    assert cliente.get(API, headers=_ajeno()).status_code == 403
    r = cliente.get(f"{API}/bandeja/resumen", headers=_ajeno())
    assert r.json() == {"participa": False, "en_mi_oficina": 0, "para_recibir": 0, "vencidos": 0}


def test_correo_sin_verificar_no_da_acceso(cliente: TestClient) -> None:
    _oficinas_e_integrantes(cliente)
    h = _token(["usuario"], "otra", "ana@prueba.test", verificado=False)
    assert cliente.get(f"{API}/acceso", headers=h).json()["participa"] is False


def test_oficinas_las_administra_mesa_de_entradas(cliente: TestClient) -> None:
    r = cliente.post(
        f"{CONFIG}/oficinas", json={"codigo": "PRBC", "nombre": "PRUEBA-C"}, headers=_ana()
    )
    assert r.status_code == 403
    _oficinas_e_integrantes(cliente)
    r = cliente.post(
        f"{CONFIG}/oficinas", json={"codigo": "prba", "nombre": "Otra"}, headers=_mesa()
    )
    assert r.status_code == 409
    r = cliente.post(
        f"{CONFIG}/integrantes",
        json={"oficina_codigo": "PRBA", "email": "ANA@prueba.test", "nombre": "PRUEBA Ana"},
        headers=_mesa(),
    )
    assert r.status_code == 409
    nombres = [o["codigo"] for o in cliente.get(f"{CONFIG}/oficinas", headers=_mesa()).json()]
    assert {"PRBA", "PRBB", "CONT", "AUD"} <= set(nombres)
    assert cliente.get(f"{CONFIG}/integrantes", headers=_ana()).status_code == 403


def test_caratula(cliente: TestClient) -> None:
    _oficinas_e_integrantes(cliente)
    r = cliente.post(
        API,
        json={
            "numero": 99990,
            "letra": "ZZZ",
            "anio": 2026,
            "asunto": "PRUEBA-No puede",
            "fecha_caratula": "2026-10-20",
            "oficina_iniciadora": "PRBA",
        },
        headers=_ana(),
    )
    assert r.status_code == 403
    e = _caratular(cliente)
    assert e["identificacion"] == "99991-ZZZ-2026"
    assert e["estado"] == "en_oficina"
    assert e["oficina_actual"] == "PRBA"
    assert e["ultimo_folio"] == 2
    r = cliente.post(
        API,
        json={
            "numero": 99991,
            "letra": "ZZZ",
            "anio": 2026,
            "asunto": "PRUEBA-Repetido",
            "fecha_caratula": "2026-10-20",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 409
    assert "ya está registrado" in r.json()["mensaje"]
    # Búsqueda por número y por asunto.
    assert [
        x["id"] for x in cliente.get(API, params={"q": "99991-zzz"}, headers=_ana()).json()
    ] == [e["id"]]
    # La oficina B todavía no lo tuvo: no lo encuentra ni lo abre. Mesa y el administrador sí.
    assert cliente.get(API, params={"q": "99991-zzz"}, headers=_beto()).json() == []
    assert cliente.get(f"{API}/{e['id']}", headers=_beto()).status_code == 404
    for quien in (_mesa(), _admin()):
        encontrados = cliente.get(API, params={"q": "insumos ficticios"}, headers=quien).json()
        assert e["id"] in [x["id"] for x in encontrados]


def test_administrador_consulta_todo_sin_actuar(cliente: TestClient) -> None:
    _oficinas_e_integrantes(cliente)
    e = _caratular(cliente)
    url = f"{API}/{e['id']}"
    acceso = cliente.get(f"{API}/acceso", headers=_admin()).json()
    assert (acceso["participa"], acceso["consulta_todo"], acceso["gestiona"]) == (
        True,
        True,
        False,
    )
    d = cliente.get(url, headers=_admin()).json()
    assert d["expediente"]["identificacion"] == "99991-ZZZ-2026"
    assert not any(d["acciones"].values())
    nota = {"texto": "PRUEBA-No puede", "fojas": 1, "archivos": []}
    assert cliente.post(f"{url}/actuaciones", json=nota, headers=_admin()).status_code == 403
    pase = {"hacia_oficina": "PRBB", "texto": "PRUEBA-No puede dar pase."}
    assert cliente.post(f"{url}/pases", json=pase, headers=_admin()).status_code == 403
    assert (
        cliente.post(f"{url}/archivar", json={"motivo": "PRUEBA"}, headers=_admin()).status_code
        == 403
    )
    caratula = {
        "numero": 99992,
        "letra": "ZZZ",
        "anio": 2026,
        "asunto": "PRUEBA-No puede caratular",
        "fecha_caratula": "2026-10-20",
        "oficina_iniciadora": "PRBA",
    }
    assert cliente.post(API, json=caratula, headers=_admin()).status_code == 403


def test_circuito_completo(cliente: TestClient) -> None:
    _oficinas_e_integrantes(cliente)
    e = _caratular(cliente)
    url = f"{API}/{e['id']}"
    antes = _eventos("expedientes.pase")

    # Solo la oficina que lo tiene agrega actuaciones.
    nota = {
        "texto": "PRUEBA-Pedido de insumos",
        "fojas": 3,
        "archivos": [
            {"nombre_archivo": "pedido.pdf", "contenido_base64": base64.b64encode(PDF).decode()}
        ],
    }
    assert cliente.post(f"{url}/actuaciones", json=nota, headers=_beto()).status_code == 403
    falso = {**nota, "archivos": [{"nombre_archivo": "x.pdf", "contenido_base64": "TVogZXhl"}]}
    r = cliente.post(f"{url}/actuaciones", json=falso, headers=_ana())
    assert r.status_code == 422
    assert "PDF, JPG o PNG" in r.json()["mensaje"]
    r = cliente.post(f"{url}/actuaciones", json=nota, headers=_ana())
    assert r.status_code == 201, r.text
    d = r.json()
    act = d["actuaciones"][0]
    assert (act["folio_desde"], act["folio_hasta"]) == (3, 5)  # ya traía 2 fojas en papel
    assert act["autor_nombre"] == "PRUEBA ana-prueba"
    adj = act["adjuntos"][0]
    # La oficina B no lo tuvo todavía: no ve el archivo.
    assert cliente.get(f"{url}/adjuntos/{adj['id']}", headers=_beto()).status_code == 404
    r = cliente.get(f"{url}/adjuntos/{adj['id']}", headers=_ana())
    assert r.content == PDF
    assert r.headers["content-type"] == "application/pdf"

    # Pase a la oficina B.
    pase = {"hacia_oficina": "PRBB", "texto": "Pasen a la Oficina B a sus efectos."}
    assert cliente.post(f"{url}/pases", json=pase, headers=_beto()).status_code == 403
    r = cliente.post(f"{url}/pases", json={**pase, "hacia_oficina": "PRBA"}, headers=_ana())
    assert r.status_code == 422
    r = cliente.post(f"{url}/pases", json=pase, headers=_ana())
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["expediente"]["estado"] == "en_pase"
    assert d["actuaciones"][-1]["folio_desde"] == 6
    assert d["acciones"] == {
        "actuar": False,
        "recibir": False,
        "anular_pase": True,
        "desarchivar": False,
        "asignar_tipo": False,
        "devolver": False,
        "vincular": False,
        "agregar": False,
        "desagregar": False,
    }
    # En pase nadie agrega actuaciones; el destino lo ve para recibir.
    assert cliente.post(f"{url}/actuaciones", json=nota, headers=_ana()).status_code == 422
    b = cliente.get(f"{API}/bandeja", headers=_beto()).json()
    assert [x["expediente"]["id"] for x in b["para_recibir"]] == [e["id"]]
    assert [
        x["expediente"]["id"]
        for x in cliente.get(f"{API}/bandeja", headers=_ana()).json()["enviados"]
    ] == [e["id"]]
    assert cliente.get(f"{API}/bandeja/resumen", headers=_beto()).json()["para_recibir"] == 1

    # La oficina que lo pasó lo anula (destino equivocado): vuelve, la foja queda.
    pase_id = d["pase_pendiente"]["id"]
    r = cliente.post(f"{url}/pases/{pase_id}/anular", json={"motivo": "x"}, headers=_ana())
    assert r.status_code == 422
    r = cliente.post(
        f"{url}/pases/{pase_id}/anular", json={"motivo": "Oficina equivocada"}, headers=_beto()
    )
    assert r.status_code == 403
    r = cliente.post(
        f"{url}/pases/{pase_id}/anular", json={"motivo": "Oficina equivocada"}, headers=_ana()
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["expediente"]["estado"] == "en_oficina"
    assert d["expediente"]["oficina_actual"] == "PRBA"
    assert d["expediente"]["ultimo_folio"] == 6

    # Nuevo pase y recepción.
    d = cliente.post(f"{url}/pases", json=pase, headers=_ana()).json()
    assert d["actuaciones"][-1]["folio_desde"] == 7
    pase_id = d["pase_pendiente"]["id"]
    assert cliente.post(f"{url}/pases/{pase_id}/recibir", headers=_ana()).status_code == 403
    r = cliente.post(f"{url}/pases/{pase_id}/recibir", headers=_beto())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["expediente"]["oficina_actual"] == "PRBB"
    assert d["pase_pendiente"] is None
    assert d["acciones"]["actuar"] is True
    assert cliente.post(f"{url}/pases/{pase_id}/recibir", headers=_beto()).status_code == 422
    assert _eventos("expedientes.pase") == antes + 2

    # Archivar no consume folio; solo Mesa de Entradas desarchiva.
    r = cliente.post(f"{url}/archivar", json={"motivo": "Cumplido, archívese"}, headers=_beto())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["expediente"]["estado"] == "archivado"
    assert d["actuaciones"][-1]["folio_desde"] is None
    assert d["expediente"]["ultimo_folio"] == 7
    assert cliente.post(f"{url}/actuaciones", json=nota, headers=_beto()).status_code == 422
    motivo = {"motivo": "Se reabre para agregar el recibo"}
    assert cliente.post(f"{url}/desarchivar", json=motivo, headers=_beto()).status_code == 403
    r = cliente.post(f"{url}/desarchivar", json=motivo, headers=_mesa())
    assert r.status_code == 200
    assert r.json()["expediente"]["estado"] == "en_oficina"
    assert [a["orden"] for a in r.json()["actuaciones"]] == [1, 2, 3, 4, 5]


def test_no_se_desactiva_una_oficina_con_expedientes(cliente: TestClient) -> None:
    _oficinas_e_integrantes(cliente)
    _caratular(cliente)
    r = cliente.put(
        f"{CONFIG}/oficinas/PRBA",
        json={"nombre": "PRUEBA-Oficina A", "activa": False},
        headers=_mesa(),
    )
    assert r.status_code == 422
    r = cliente.put(
        f"{CONFIG}/oficinas/PRBB",
        json={"nombre": "PRUEBA-Oficina B", "activa": False},
        headers=_mesa(),
    )
    assert r.status_code == 200
    # Integrar una oficina inactiva no da acceso a nada.
    assert cliente.get(f"{API}/acceso", headers=_beto()).json()["mis_oficinas"] == []


def test_las_fojas_no_se_modifican_desde_la_api(cliente: TestClient) -> None:
    _oficinas_e_integrantes(cliente)
    e = _caratular(cliente)
    cliente.post(
        f"{API}/{e['id']}/actuaciones", json={"texto": "PRUEBA-Foja", "fojas": 1}, headers=_ana()
    )
    engine = create_engine(str(CFG.database_url))
    with pytest.raises(ProgrammingError), engine.begin() as c:
        c.execute(text("UPDATE expedientes.actuacion SET texto = 'cambiado'"))
    with pytest.raises(ProgrammingError), engine.begin() as c:
        c.execute(text("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'"))
    engine.dispose()


def test_nota_con_formato_y_descargas(cliente: TestClient) -> None:
    c = cliente
    _oficinas_e_integrantes(c)
    exp = _caratular(c)
    formato = (
        '<p style="text-align: right">A la <strong>Secretaría</strong> de Hacienda</p>'
        '<p data-sangria="1" style="text-align: justify">PRUEBA-Se solicita la <em>compra</em> '
        "de <u>insumos</u>.<script>alert(1)</script></p>"
        "<ul><li><p>Resmas</p></li><li><p>Tóner</p></li></ul>"
        '<img src="x" onerror="alert(1)"><a href="javascript:alert(1)">Saludo atentamente.</a>'
    )
    r = c.post(
        f"{API}/{exp['id']}/actuaciones",
        json={"texto": "lo que diga el navegador", "formato": formato, "fojas": 1},
        headers=_ana(),
    )
    assert r.status_code == 201, r.text
    act = r.json()["actuaciones"][-1]
    # El texto plano sale del formato (no de lo que mandó el navegador) y sin lo no permitido.
    assert act["texto"] == (
        "A la Secretaría de Hacienda\n\nPRUEBA-Se solicita la compra de insumos.\n\n"
        "• Resmas\n• Tóner\n\nSaludo atentamente."
    )
    assert "script" not in act["formato"] and "onerror" not in act["formato"]
    assert "href" not in act["formato"]
    b = act["bloques"]
    assert b[0]["alineacion"] == "derecha" and b[0]["tramos"][1] == {
        "texto": "Secretaría",
        "negrita": True,
        "cursiva": False,
        "subrayado": False,
    }
    assert b[1]["sangria"] is True and b[1]["alineacion"] == "justificado"
    assert [x["lista"] for x in b[2:4]] == ["viñetas", "viñetas"]

    # Sin formato: igual que antes (bloques y formato vacíos).
    r = c.post(
        f"{API}/{exp['id']}/actuaciones",
        json={"texto": "PRUEBA-Texto simple", "formato": "<p>PRUEBA-Texto simple</p>", "fojas": 1},
        headers=_ana(),
    )
    simple = r.json()["actuaciones"][-1]
    assert simple["bloques"] is None and simple["formato"] is None
    assert simple["texto"] == "PRUEBA-Texto simple"

    # Integridad: la huella cubre el formato y sigue verificando.
    r = c.get(f"{API}/{exp['id']}/integridad", headers=_ana())
    assert r.status_code == 200 and r.json()["integro"] is True, r.text
    # Si alguien cambia el formato directo en la base, se detecta.
    _sql(
        [
            ("ALTER TABLE expedientes.actuacion DISABLE TRIGGER USER", {}),
            (
                "UPDATE expedientes.actuacion "
                "SET formato = replace(formato, 'Hacienda', 'Gobierno') WHERE id = :i",
                {"i": act["id"]},
            ),
            ("ALTER TABLE expedientes.actuacion ENABLE TRIGGER USER", {}),
        ]
    )
    assert c.get(f"{API}/{exp['id']}/integridad", headers=_ana()).json()["integro"] is False

    # Descargas de la nota: PDF y Word. Queda en auditoría.
    antes = _eventos("expediente.nota_descargada")
    url = f"{API}/{exp['id']}/actuaciones/{act['id']}/nota"
    r = c.get(f"{url}.pdf", headers=_ana())
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert r.headers["content-type"] == "application/pdf"
    assert "ZZZ-2026-actuacion-" in r.headers["content-disposition"]
    r = c.get(f"{url}.docx", headers=_ana())
    assert r.status_code == 200 and r.content.startswith(b"PK")
    assert "wordprocessingml" in r.headers["content-type"]
    assert _eventos("expediente.nota_descargada") == antes + 2
    assert c.get(f"{url}.txt", headers=_ana()).status_code == 422
    # Otra oficina que no lo tuvo: no existe para ella. Una actuación que no es de este expediente,
    # tampoco.
    assert c.get(f"{url}.pdf", headers=_beto()).status_code == 404
    otro = _caratular(c, numero=99992)
    r = c.get(f"{API}/{otro['id']}/actuaciones/{act['id']}/nota.pdf", headers=_ana())
    assert r.status_code == 404
    # El expediente completo en PDF sigue armándose con la nota con formato.
    r = c.get(f"{API}/{exp['id']}/pdf", headers=_ana())
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


def _png_prueba() -> str:
    import base64 as b64
    import io

    from PIL import Image

    salida = io.BytesIO()
    Image.new("RGB", (240, 80), (10, 80, 150)).save(salida, format="PNG")
    return b64.b64encode(salida.getvalue()).decode()


def test_logos_del_membrete(cliente: TestClient) -> None:
    import io

    from pypdf import PdfReader

    c = cliente
    _oficinas_e_integrantes(c)
    exp = _caratular(c)
    png = _png_prueba()
    # La migración trae el logo de las notas: se aparta y se vuelve a poner al final.
    previo = c.get(f"{CONFIG}/membrete/notas.png", headers=_admin())
    assert previo.status_code == 200 and previo.content[:4] == b"\x89PNG"
    assert c.delete(f"{CONFIG}/membrete/notas", headers=_admin()).status_code == 204
    try:
        r = c.put(f"{CONFIG}/membrete/notas", json={"contenido_base64": png}, headers=_ana())
        assert r.status_code == 403, r.text
        r = c.put(f"{CONFIG}/membrete/otro", json={"contenido_base64": png}, headers=_admin())
        assert r.status_code == 404, r.text
        r = c.put(
            f"{CONFIG}/membrete/notas", json={"contenido_base64": "bm8gZXM="}, headers=_admin()
        )
        assert r.status_code == 422, r.text
        r = c.put(f"{CONFIG}/membrete/decretos", json={"contenido_base64": png}, headers=_admin())
        assert r.status_code == 204, r.text
        r = c.get(f"{CONFIG}/membrete", headers=_ana())
        assert {x["clave"]: x["cargado"] for x in r.json()} == {"notas": False, "decretos": True}
        r = c.get(f"{CONFIG}/membrete/decretos.png", headers=_ana())
        assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
        # Un decreto baja con el escudo; una nota común, sin logo (no hay de notas cargado).
        for texto, imagenes in (("DECRETO N° 1 -D.E.- PRUEBA", 1), ("PRUEBA nota común", 0)):
            r = c.post(
                f"{API}/{exp['id']}/actuaciones", json={"texto": texto, "fojas": 1}, headers=_ana()
            )
            assert r.status_code == 201, r.text
            act = r.json()["actuaciones"][-1]
            r = c.get(f"{API}/{exp['id']}/actuaciones/{act['id']}/nota.pdf", headers=_ana())
            assert r.status_code == 200, r.text
            assert len(PdfReader(io.BytesIO(r.content)).pages[0].images) == imagenes
    finally:
        c.delete(f"{CONFIG}/membrete/decretos", headers=_admin())
        r = c.put(
            f"{CONFIG}/membrete/notas",
            json={"contenido_base64": base64.b64encode(previo.content).decode()},
            headers=_admin(),
        )
        assert r.status_code == 204, r.text
    r = c.delete(f"{CONFIG}/membrete/decretos", headers=_admin())
    assert r.status_code == 404, r.text
