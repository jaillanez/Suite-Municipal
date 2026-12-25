"""Comercio contra PostgreSQL real: padrón, callejero, rutas, inspector (con reintentos y sin
señal), credencial, pedidos de Riva+ y sus permisos.

Datos de prueba: los de ``test_habilitaciones_db`` más comercios con inscripción «PRUEBA-…»,
inspectores ``@prueba.test`` y pedidos con código «PRUEBA-…». Todo se borra al terminar.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from municipal.config import get_settings
from municipal.modules.habilitaciones.application.inspector import CAMPOS_COMERCIO
from municipal.modules.habilitaciones.domain.padron import texto_busqueda
from tests.integration.test_gasto_db import CFG, HOY, _admin, _de, _sql
from tests.integration.test_habilitaciones_db import (  # noqa: F401 (son fixtures)
    API,
    JPG,
    PDF,
    PUB,
    CorreoDePrueba,
    _b64,
    _config,
    _formulario,
    _id_solicitud,
    _oficinas,
    cliente,
    correo,
)

pytestmark = pytest.mark.integration
INS = "/api/v1/inspector"
DER = "/api/v1/integraciones/derivaciones"
CLAVE = "clave-de-prueba-larga"

_INSP = "SELECT id FROM habilitaciones.inspector WHERE email LIKE '%@prueba.test'"
_PAD = "SELECT id FROM habilitaciones.padron WHERE inscripcion LIKE 'PRUEBA-%'"
_VIS = f"SELECT id FROM habilitaciones.relevamiento WHERE inspector_id IN ({_INSP})"
_RUTA = "SELECT id FROM habilitaciones.ruta WHERE nombre LIKE 'PRUEBA-%'"


def _limpiar_rutas() -> None:
    sentencias = (
        f"DELETE FROM habilitaciones.parada WHERE ruta_id IN ({_RUTA})",
        "DELETE FROM habilitaciones.ruta WHERE nombre LIKE 'PRUEBA-%'",
        f"DELETE FROM habilitaciones.relevamiento_foto WHERE relevamiento_id IN ({_VIS})",
        f"DELETE FROM habilitaciones.relevamiento WHERE inspector_id IN ({_INSP})",
        "DELETE FROM habilitaciones.derivacion WHERE codigo LIKE 'PRUEBA-%'",
        f"UPDATE habilitaciones.habilitacion SET padron_id = NULL WHERE padron_id IN ({_PAD})",
        f"UPDATE habilitaciones.solicitud SET padron_id = NULL WHERE padron_id IN ({_PAD})",
        f"DELETE FROM habilitaciones.padron_nota WHERE padron_id IN ({_PAD})",
        f"DELETE FROM habilitaciones.padron_cambio WHERE padron_id IN ({_PAD})",
        f"DELETE FROM habilitaciones.padron_foto WHERE padron_id IN ({_PAD})",
        "DELETE FROM habilitaciones.padron WHERE inscripcion LIKE 'PRUEBA-%'",
        "DELETE FROM habilitaciones.inspector WHERE email LIKE '%@prueba.test'",
        "DELETE FROM habilitaciones.item_control WHERE texto LIKE 'PRUEBA-%'",
        "DELETE FROM habilitaciones.calle_variante WHERE calle_id IN "
        "(SELECT id FROM habilitaciones.calle WHERE nombre LIKE 'PRUEBA-%')",
    )
    _sql([(s, {}) for s in sentencias])


@pytest.fixture
def antes() -> None:
    _limpiar_rutas()


@pytest.fixture
def c(antes: None, cliente: TestClient) -> Iterator[TestClient]:  # noqa: F811
    con_clave = CFG.model_copy(update={"derivaciones_clave": SecretStr(CLAVE)})
    cliente.app.dependency_overrides[get_settings] = lambda: con_clave  # type: ignore[attr-defined]
    _oficinas(cliente)
    assert _config(cliente, _admin(), oficina_comercio="PRBHC", oficinas_consulta=["PRBHQ"]) == 200
    yield cliente
    _limpiar_rutas()


def _padron(n: int, nombre: str, domicilio: str, **cambios: Any) -> str:
    datos: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "inscripcion": f"PRUEBA-{n}",
        "cuit": "",
        "nombre": nombre,
        "domicilio": domicilio,
        "busqueda": texto_busqueda([nombre], domicilio),
        "lat": None,
        "lon": None,
        "rubro": "PRUEBA-Rubro",
        **cambios,
    }
    _sql(
        [
            (
                "INSERT INTO habilitaciones.padron (id, inscripcion, cuit, razon_social, "
                "nombre_titular, nombre_fantasia, rubro, localidad, domicilio_declarado, "
                "domicilio_encontrado, revisar_domicilio, nomenclatura, telefono, lat, lon, "
                "instagram, facebook, web, whatsapp, investigado, posible_nuevo, origen, "
                "procedencia, busqueda, version, creado_en, actualizado_en) VALUES (:id, "
                ":inscripcion, :cuit, :nombre, 'PRUEBA Titular', '', :rubro, 'Rivadavia', "
                ":domicilio, '', false, '', '264 400-1111', :lat, :lon, '', '', '', '', false, "
                "false, 'PRUEBA', '{}', :busqueda, 1, now(), now())",
                datos,
            )
        ]
    )
    return str(datos["id"])


def _inspector(c: TestClient, quien: str) -> str:
    r = c.post(
        f"{API}/inspectores",
        json={"nombre": f"PRUEBA {quien}", "email": f"{quien}@Prueba.test"},
        headers=_de("comercio"),
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _ruta(c: TestClient, inspector: str | None, dias: int = 0, **que: Any) -> dict[str, Any]:
    r = c.post(
        f"{API}/rutas",
        json={
            "nombre": "PRUEBA-ruta",
            "fecha": (HOY + timedelta(days=dias)).isoformat(),
            "inspector_id": inspector,
            **que,
        },
        headers=_de("comercio"),
    )
    assert r.status_code == 201, r.text
    salida: dict[str, Any] = r.json()
    return salida


def _provisoria(c: TestClient) -> str:
    com = _de("comercio")
    c.post(f"{API}/callejero", json={"nombre": "PRUEBA-Calle Uno"}, headers=com)
    c.post(f"{API}/rubros", json={"nombre": "PRUEBA-Almacén"}, headers=com)
    docs = [d for d in c.get(f"{PUB}/requisitos").json()["documentos"] if d["obligatorio"]]
    r = c.post(f"{PUB}/solicitud", json=_formulario(docs))
    assert r.status_code == 202, r.text
    sid = _id_solicitud(c, "PRUEBA-Almacén SRL")
    c.post(f"{API}/solicitudes/{sid}/tomar", headers=com)
    for estado in ("EN_REVISION", "APROBADA"):
        c.post(f"{API}/solicitudes/{sid}/estado", json={"estado": estado}, headers=com)
    r = c.post(f"{API}/solicitudes/{sid}/provisoria", headers=com)
    assert r.status_code == 200, r.text
    return str(r.json()["id"])


def _visita(clave: str, **cambios: Any) -> dict[str, Any]:
    return {
        "clave": clave,
        "fecha": datetime.now(UTC).isoformat(),
        "identidad": {"nombre_fantasia": "PRUEBA-Kiosco"},
        "firma": {"estado": "se_nego", "motivo": "No quiso"},
        **cambios,
    }


# --- Padrón y callejero ---------------------------------------------------------------------------


def test_padron(c: TestClient) -> None:
    com = _de("comercio")
    uno = _padron(1, "PRUEBA Panadería Zanzíbar", "Mitre 100", cuit="30999999991")
    _padron(2, "PRUEBA Ferretería", "Libertad 850")

    # Quien no es de Comercio ni consulta no ve nada; un inspector, tampoco el padrón completo.
    _inspector(c, "inspe")
    for ajeno in ("pide", "inspe"):
        assert c.post(f"{API}/padron/buscar", json={}, headers=_de(ajeno)).status_code == 403
        assert c.get(f"{API}/padron/{uno}", headers=_de(ajeno)).status_code == 403

    # Tolera errores de tipeo; por CUIT con guiones o inscripción, exacto.
    for q in ("panaderia zansibar", "30-99999999-1", "PRUEBA-1"):
        filas = c.post(f"{API}/padron/buscar", json={"q": q}, headers=com).json()["comercios"]
        assert filas[0]["id"] == uno, (q, filas)
    assert c.post(f"{API}/padron/buscar", json={"q": "zz"}, headers=com).status_code == 422
    r = c.post(
        f"{API}/padron/buscar", json={"rubro": "PRUEBA-Rubro"}, headers=_de("consultah")
    ).json()
    assert r["total"] == 2

    ficha = c.get(f"{API}/padron/{uno}", headers=com).json()
    cuerpo = {
        "version": ficha["version"],
        "datos": {"telefono": "264 1", "domicilio_encontrado": "Libertad 900"},
        "lat": -31.53,
        "lon": -68.6,
    }
    url = f"{API}/padron/{uno}"
    assert c.put(url, json=cuerpo, headers=_de("consultah")).status_code == 403
    assert c.put(url, json=cuerpo, headers=com).status_code == 204
    assert c.put(url, json=cuerpo, headers=com).status_code == 409  # ya lo cambió otro
    mala = {"version": 2, "datos": {"inscripcion": "9"}, "lat": None, "lon": None}
    assert c.put(url, json=mala, headers=com).status_code == 422
    ficha = c.get(url, headers=com).json()
    assert ficha["fila"]["revisar_domicilio"] and ficha["fila"]["domicilio"] == "Libertad 900"
    assert "Teléfono" in ficha["cambios"][0]["detalle"]
    assert next(x for x in ficha["campos"] if x["campo"] == "telefono")["fuente"]

    assert c.post(f"{url}/notas", json={"texto": " "}, headers=com).status_code == 422
    assert c.post(f"{url}/notas", json={"texto": "Una nota"}, headers=com).status_code == 204
    assert (
        c.post(f"{url}/fotos", json={"contenido_base64": _b64(PDF)}, headers=com).status_code == 422
    )
    assert (
        c.post(f"{url}/fotos", json={"contenido_base64": _b64(JPG)}, headers=com).status_code == 204
    )
    ficha = c.get(url, headers=com).json()
    assert ficha["notas"][0]["detalle"] == "Una nota"
    foto = ficha["fotos"][0]["id"]
    assert c.get(f"{API}/fotos/{foto}", headers=com).content == JPG
    assert c.get(f"{API}/fotos/{foto}", headers=_de("pide")).status_code == 403
    assert c.delete(f"{url}/fotos/{foto}", headers=com).status_code == 204
    assert c.get(url, headers=com).json()["fotos"] == []
    assert c.get(f"{API}/fotos/{foto}", headers=com).status_code == 404
    # No se borró: queda dada de baja.
    quedan = _sql([("SELECT count(*) FROM habilitaciones.padron_foto WHERE id = :i", {"i": foto})])
    assert quedan[0][0][0] == 1


def test_callejero(c: TestClient) -> None:
    com = _de("comercio")
    url = f"{API}/callejero"
    este = c.post(url, json={"nombre": "PRUEBA-Cabot", "cardinal": "ESTE"}, headers=com)
    assert este.status_code == 201, este.text
    assert este.json()["etiqueta"] == "PRUEBA-Cabot (Este)"
    oeste = c.post(url, json={"nombre": "PRUEBA-Cabot", "cardinal": "OESTE"}, headers=com)
    assert oeste.status_code == 201, oeste.text
    repetida = c.post(url, json={"nombre": "prueba-cabot", "cardinal": "ESTE"}, headers=com)
    assert repetida.status_code == 409
    assert (
        c.post(url, json={"nombre": "PRUEBA-X", "cardinal": "ARRIBA"}, headers=com).status_code
        == 422
    )
    assert c.post(url, json={"nombre": "PRUEBA-X"}, headers=_de("consultah")).status_code == 403

    # Una forma de escribirla queda en una sola calle.
    id_este = este.json()["id"]
    alias = {"texto": "PRUEBA-Cavot"}
    assert c.post(f"{url}/{id_este}/variantes", json=alias, headers=com).status_code == 204
    assert (
        c.post(f"{url}/{oeste.json()['id']}/variantes", json=alias, headers=com).status_code == 409
    )
    _sql(
        [
            (
                "UPDATE habilitaciones.calle_variante SET confirmada_por = NULL, "
                "confirmada_en = NULL WHERE original = 'PRUEBA-Cavot'",
                {},
            )
        ]
    )
    pendientes = c.get(f"{url}/por-confirmar", headers=com).json()
    v = next(x for x in pendientes if x["texto"] == "PRUEBA-Cavot")
    confirmar = f"{url}/variantes/{v['id']}/confirmar"
    assert c.post(confirmar, headers=_de("consultah")).status_code == 403
    assert c.post(confirmar, headers=com).status_code == 204
    assert c.get(f"{url}/{id_este}", headers=com).json()["variantes"][0]["confirmada_por"]
    assert c.get(url, params={"q": "cavot"}, headers=com).json()["total"] == 1

    # La variante sirve para encontrar comercios en un tramo de esa calle.
    en = _padron(3, "PRUEBA En tramo", "PRUEBA-Cavot 150", lat=-31.53, lon=-68.6)
    cerca = _padron(4, "PRUEBA Cerca", "PRUEBA-Otra 1", lat=-31.5305, lon=-68.6)
    _padron(5, "PRUEBA Lejos", "PRUEBA-Otra 9000", lat=-31.6, lon=-68.6)
    r = c.get(
        f"{API}/rutas/tramo",
        params={"calle": "PRUEBA-Cabot", "desde": 200, "hasta": 100, "radio_m": 100},
        headers=com,
    ).json()
    assert [(x["comercio"]["id"], x["sobre_la_calle"]) for x in r["comercios"]] == [
        (en, True),
        (cerca, False),
    ]


# --- Rutas e inspector ----------------------------------------------------------------------------


def test_ruta_de_inspeccion_completa(c: TestClient) -> None:
    com, insp, otro = _de("comercio"), _de("inspe"), _de("otroinsp")
    hid = _provisoria(c)
    kiosco = _padron(10, "PRUEBA Kiosco", "Mitre 300")
    almacen = _padron(11, "PRUEBA Almacén", "Mitre 100")
    yo, segundo = _inspector(c, "inspe"), _inspector(c, "otroinsp")

    # Antes de asignarle nada, el inspector no tiene ruta y no puede armar una.
    assert c.get(f"{INS}/ruta", headers=insp).json() is None
    assert c.get(f"{INS}/ruta", headers=com).status_code == 403
    cuerpo = {"fecha": HOY.isoformat(), "comercios": [kiosco]}
    for ajeno in (insp, _de("consultah"), _de("pide")):
        assert c.post(f"{API}/rutas", json=cuerpo, headers=ajeno).status_code == 403

    # Una habilitación entra en una ruta cuando Comercio pide la inspección, y en una sola.
    pedido = {"fecha": HOY.isoformat(), "nombre": "PRUEBA-x", "habilitaciones": [hid]}
    assert c.post(f"{API}/rutas", json=pedido, headers=com).status_code == 409
    assert c.post(f"{API}/{hid}/pedir-inspeccion", headers=_de("consultah")).status_code == 403
    assert c.post(f"{API}/{hid}/pedir-inspeccion", headers=com).status_code == 204
    cand = c.get(f"{API}/rutas/candidatas", headers=com).json()
    assert hid in [x["id"] for x in cand["habilitaciones"]]
    ruta = _ruta(c, yo, comercios=[kiosco, almacen], habilitaciones=[hid])
    assert c.post(f"{API}/rutas", json=pedido, headers=com).status_code == 409
    cand = c.get(f"{API}/rutas/candidatas", headers=com).json()
    assert hid not in [x["id"] for x in cand["habilitaciones"]]
    # Un inspector tiene una sola ruta abierta por día.
    assert (
        c.post(f"{API}/rutas", json={**cuerpo, "inspector_id": yo}, headers=com).status_code == 409
    )

    paradas = {p["nombre"]: p for p in ruta["paradas"]}
    orden = [p["nombre"] for p in ruta["paradas"]]
    assert orden.index("PRUEBA Almacén") < orden.index("PRUEBA Kiosco")  # por número de puerta
    ids = [p["id"] for p in ruta["paradas"]]
    url = f"{API}/rutas/{ruta['fila']['id']}"
    assert c.put(f"{url}/orden", json={"paradas": ids[:-1]}, headers=com).status_code == 409
    r = c.put(f"{url}/orden", json={"paradas": ids[::-1]}, headers=com)
    assert [p["id"] for p in r.json()["paradas"]] == ids[::-1]

    # Solo su inspector la ve y la marca.
    assert c.get(f"{INS}/ruta", headers=insp).json()["fila"]["id"] == ruta["fila"]["id"]
    assert c.get(f"{INS}/ruta", headers=otro).json() is None
    hab = paradas["PRUEBA-Almacén Don Pepe"]["id"]
    kio = paradas["PRUEBA Kiosco"]["id"]
    ok = {"resultado": "visitada"}
    assert c.put(f"{INS}/paradas/{kio}", json=ok, headers=otro).status_code == 404
    assert c.put(f"{INS}/paradas/{kio}", json=ok, headers=com).status_code == 403
    r = c.post(f"{INS}/ruta/iniciar", headers=insp)
    assert r.json()["fila"]["estado"] == "en_curso"

    # Un veredicto solo va en una inspección; el no conforme dice por qué.
    conforme = {"resultado": "visitada", "conforme": True}
    assert c.put(f"{INS}/paradas/{kio}", json=conforme, headers=insp).status_code == 422
    malo = {"resultado": "visitada", "conforme": False}
    assert c.put(f"{INS}/paradas/{hab}", json=malo, headers=insp).status_code == 422
    malo["observaciones"] = "Falta el matafuegos."
    for _ in range(2):  # el celular reintenta: no agrega otra inspección
        assert c.put(f"{INS}/paradas/{hab}", json=malo, headers=insp).status_code == 200
    ficha = c.get(f"{API}/{hid}", headers=com).json()
    assert ficha["fila"]["estado"] == "CON_OBSERVACIONES" and len(ficha["inspecciones"]) == 1
    assert ficha["inspecciones"][0]["inspector"] == "PRUEBA inspe"
    assert ficha["visitas"][0]["conforme"] is False and ficha["inspeccion_pedida_en"] is None

    # La visita con ficha, fotos y firma: repetir el envío no la duplica.
    clave = f"visita-{uuid.uuid4()}"
    for _ in range(2):
        r = c.post(f"{INS}/visitas", json=_visita(clave, padron_id=kiosco), headers=insp)
        assert r.status_code == 200, r.text
    visita = r.json()["id"]
    assert c.post(f"{INS}/visitas", json=_visita(clave), headers=otro).status_code == 409
    fotos = f"{INS}/visitas/{clave}/fotos"
    foto = {"contenido_base64": _b64(JPG)}
    assert c.put(f"{fotos}/fachada", json=foto, headers=otro).status_code == 404
    assert (
        c.put(f"{fotos}/fachada", json={"contenido_base64": _b64(PDF)}, headers=insp).status_code
        == 422
    )
    for _ in range(2):
        assert c.put(f"{fotos}/fachada", json=foto, headers=insp).status_code == 204
    con_visita = {"resultado": "visitada", "visita": clave}
    r = c.put(f"{INS}/paradas/{kio}", json=con_visita, headers=insp)
    assert r.json()["relevamiento_id"] == visita
    detalle = c.get(f"{API}/visitas/{visita}", headers=com).json()
    assert detalle["fotos"] == ["fachada"] and detalle["firma"] == "Se negó a firmar"
    assert c.get(f"{API}/visitas/{visita}/fotos/fachada", headers=com).content == JPG
    assert c.get(f"{API}/visitas/{visita}", headers=otro).status_code == 403
    assert c.get(f"{API}/padron/{kiosco}", headers=com).json()["visitas"][0]["id"] == visita

    # Cierre con resumen. Lo que llega tarde necesita que Comercio la reabra.
    assert c.post(f"{url}/cerrar", headers=insp).status_code == 403
    cerrada = c.post(f"{url}/cerrar", headers=com).json()
    assert cerrada["resumen"] == {
        "paradas": 3,
        "hechas": 2,
        "por_resultado": {"visitada": 2},
        "visitas_en_ruta": 1,
        "visitas_fuera_de_ruta": 0,
    }
    alm = paradas["PRUEBA Almacén"]["id"]
    tarde = {"resultado": "no_estaba"}
    assert c.put(f"{INS}/paradas/{alm}", json=tarde, headers=insp).status_code == 422
    # Un reintento de algo que ya había llegado se acepta igual.
    assert c.put(f"{INS}/paradas/{hab}", json=malo, headers=insp).status_code == 200
    assert c.post(f"{url}/reabrir", headers=com).json()["fila"]["estado"] == "en_curso"
    assert c.put(f"{INS}/paradas/{alm}", json=tarde, headers=insp).status_code == 200
    r = c.put(f"{url}/inspector", json={"inspector_id": segundo}, headers=com)
    assert r.json()["fila"]["inspector"] == "PRUEBA otroinsp"
    assert c.put(f"{INS}/paradas/{alm}", json=tarde, headers=insp).status_code == 404

    rango = {"desde": HOY.isoformat(), "hasta": HOY.isoformat()}
    res = c.get(f"{API}/rutas/resultados", params=rango, headers=com).json()
    assert res["marcadas"] >= 3
    assert c.get(f"{API}/rutas/resultados", params=rango, headers=insp).status_code == 403
    largo = {"desde": "2020-01-01", "hasta": HOY.isoformat()}
    assert c.get(f"{API}/rutas", params=largo, headers=com).status_code == 422


def test_reinspeccion_conforme_deja_otorgar_la_definitiva(c: TestClient) -> None:
    com, insp = _de("comercio"), _de("inspe")
    hid = _provisoria(c)
    yo = _inspector(c, "inspe")
    for conforme in (False, True):
        assert c.post(f"{API}/{hid}/pedir-inspeccion", headers=com).status_code == 204
        ruta = _ruta(c, yo, habilitaciones=[hid])
        marca = {
            "resultado": "visitada",
            "conforme": conforme,
            "observaciones": "" if conforme else "Falta la luz de emergencia.",
            # Sin señal: la hora del celular es de hace un rato.
            "marcada_en": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        }
        parada = ruta["paradas"][0]["id"]
        r = c.put(f"{INS}/paradas/{parada}", json=marca, headers=insp)
        assert r.status_code == 200, r.text
        c.post(f"{API}/rutas/{ruta['fila']['id']}/cerrar", headers=com)
    ficha = c.get(f"{API}/{hid}", headers=com).json()
    assert ficha["inspeccion_conforme"] and ficha["definitiva"] is None
    assert len(ficha["inspecciones"]) == 2
    assert c.post(f"{API}/{hid}/pedir-inspeccion", headers=com).status_code == 422
    panel = c.get(f"{API}/panel", headers=com).json()
    assert panel["listas_definitiva"] >= 1 and panel["inspecciones_mes"] >= 2
    assert c.get(f"{API}/panel", headers=insp).status_code == 403


def test_paquete_solo_lleva_comercios_y_calles(c: TestClient) -> None:
    insp = _de("inspe")
    _padron(20, "PRUEBA Paquete", "Mitre 1")
    assert c.get(f"{INS}/paquete", headers=insp).status_code == 403
    assert c.get(f"{INS}/yo", headers=insp).json() == {
        "es_inspector": False,
        "id": None,
        "nombre": "",
    }
    yo = _inspector(c, "inspe")
    p = c.get(f"{INS}/paquete", headers=insp).json()
    assert set(p["datos"]) == {
        "comercios",
        "calles",
        "variantes",
        "control",
        "descargo",
        "sin_senal_horas",
    }
    # Lista permitida: si alguien suma un campo (teléfono, deuda, tarjeta), esto falla.
    assert all(tuple(x) == CAMPOS_COMERCIO for x in p["datos"]["comercios"])
    assert set(CAMPOS_COMERCIO) == {
        "id",
        "inscripto",
        "relevado",
        "inscripcion",
        "cuit",
        "nombre",
        "titular",
        "domicilio",
        "rubro",
        "texto",
    }
    assert "264 400-1111" not in str(p)

    version = c.get(f"{INS}/paquete/version", headers=insp).json()["version"]
    assert version == p["version"]  # nada cambió: no hay que bajarlo otra vez
    item = {"texto": "PRUEBA-Matafuegos", "orden": 1}
    assert c.post(f"{API}/control", json=item, headers=insp).status_code == 403
    assert c.post(f"{API}/control", json=item, headers=_de("comercio")).status_code == 204
    assert c.get(f"{INS}/paquete/version", headers=insp).json()["version"] != version

    # Dado de baja, no entra más.
    baja = {"nombre": "PRUEBA inspe", "email": "inspe@prueba.test", "activo": False}
    r = c.put(f"{API}/inspectores/{yo}", json=baja, headers=_de("comercio"))
    assert r.status_code == 200
    for camino in ("paquete", "ruta", "credencial"):
        assert c.get(f"{INS}/{camino}", headers=insp).status_code == 403


def test_firma_y_descargo(c: TestClient) -> None:
    com, insp = _de("comercio"), _de("inspe")
    _inspector(c, "inspe")
    vacio = {"oficina": "", "horario": "", "contacto": "", "sin_senal_horas": 12}
    assert c.put(f"{API}/descargo", json=vacio, headers=com).status_code == 204
    firma = {"estado": "firmada", "texto": "Leí el acta.", "version": "v1", "nombre": "PRUEBA"}
    firmada = _visita(f"firma-{uuid.uuid4()}", firma=firma)
    assert c.post(f"{INS}/visitas", json=firmada, headers=insp).status_code == 422
    lleno = {**vacio, "oficina": "PRUEBA Comercio", "contacto": "PRUEBA 264"}
    assert c.put(f"{API}/descargo", json=lleno, headers=insp).status_code == 403
    assert c.put(f"{API}/descargo", json=lleno, headers=com).status_code == 204
    r = c.post(f"{INS}/visitas", json=firmada, headers=insp)
    assert r.status_code == 200, r.text
    v = c.get(f"{API}/visitas/{r.json()['id']}", headers=com).json()
    assert v["firma_texto"] == "Leí el acta." and v["firmante_nombre"] == "PRUEBA"


def test_credencial(c: TestClient) -> None:
    com, insp = _de("comercio"), _de("inspe")
    publica = "/api/v1/publico/inspectores"
    yo = _inspector(c, "inspe")
    cred = c.get(f"{INS}/credencial", headers=insp).json()
    codigo = cred["direccion"].rsplit("/", 1)[1]
    assert "<svg" in cred["qr"]
    assert c.get(f"{INS}/credencial", headers=insp).json()["direccion"] == cred["direccion"]
    v = c.get(f"{publica}/{codigo}").json()
    assert set(v) == {"nombre", "funcion", "vence_en", "tiene_foto"}  # ni correo ni documento
    assert c.get(f"{publica}/{codigo}/foto").status_code == 404
    foto = {"contenido_base64": _b64(JPG)}
    assert c.put(f"{INS}/credencial/foto", json=foto, headers=insp).status_code == 204
    assert c.get(f"{publica}/{codigo}/foto").content == JPG

    assert c.delete(f"{API}/inspectores/{yo}/credencial", headers=insp).status_code == 403
    assert c.delete(f"{API}/inspectores/{yo}/credencial", headers=com).status_code == 204
    assert c.get(f"{publica}/{codigo}").status_code == 404
    nueva = c.get(f"{INS}/credencial", headers=insp).json()["direccion"].rsplit("/", 1)[1]
    assert nueva != codigo and c.get(f"{publica}/{nueva}").status_code == 200
    assert c.get(f"{publica}/inventado").status_code == 404


def test_pedidos_de_atencion_al_vecino(c: TestClient) -> None:
    com, insp = _de("comercio"), _de("inspe")
    url = f"{DER}/{uuid.uuid4()}"
    pedido = {"codigo": "PRUEBA-REC-1", "detalle": "Ruidos", "domicilio": "Mitre 5"}
    clave = {"X-Clave-Integracion": CLAVE}
    # Ni sin clave, ni con otra, ni con un usuario de 1908.
    for mal in ({}, {"X-Clave-Integracion": "otra"}, _admin()):
        assert c.put(url, json=pedido, headers=mal).status_code == 403
    # No se aceptan datos de quien reclama.
    assert c.put(url, json={**pedido, "vecino": "Ana"}, headers=clave).status_code == 422
    for _ in range(2):
        r = c.put(url, json=pedido, headers=clave)
        assert r.json() == {
            "codigo": "PRUEBA-REC-1",
            "estado": "PENDIENTE",
            "inspeccionada_en": None,
        }
    cand = c.get(f"{API}/rutas/candidatas", headers=com).json()["reclamos"]
    propios = [x for x in cand if x["codigo"] == "PRUEBA-REC-1"]
    assert len(propios) == 1

    yo = _inspector(c, "inspe")
    ruta = _ruta(c, yo, reclamos=[propios[0]["id"]])
    assert c.delete(url, headers=clave).status_code == 409
    # Cerrada sin haber ido: vuelve a estar pendiente para otra ruta.
    c.post(f"{API}/rutas/{ruta['fila']['id']}/cerrar", headers=com)
    assert c.get(url, headers=clave).json()["estado"] == "PENDIENTE"
    ruta = _ruta(c, yo, reclamos=[propios[0]["id"]])
    marca = {"resultado": "visitada", "observaciones": "Dato interno"}
    c.put(f"{INS}/paradas/{ruta['paradas'][0]['id']}", json=marca, headers=insp)
    r = c.get(url, headers=clave).json()
    assert r["estado"] == "INSPECCIONADA" and r["inspeccionada_en"]
    assert "Dato interno" not in str(r)


def test_vincular_solicitud_con_el_padron(c: TestClient, correo: CorreoDePrueba) -> None:  # noqa: F811
    com = _de("comercio")
    hid = _provisoria(c)
    comercio = _padron(30, "PRUEBA Vinculado", "Mitre 7")
    sid = c.get(f"{API}/{hid}", headers=com).json()["solicitud_id"]
    url = f"{API}/solicitudes/{sid}/comercio"
    cuerpo = {"padron_id": comercio}
    assert c.put(url, json=cuerpo, headers=_de("consultah")).status_code == 403
    assert c.put(url, json={"padron_id": str(uuid.uuid4())}, headers=com).status_code == 404
    assert c.put(url, json=cuerpo, headers=com).status_code == 204
    assert c.get(f"{API}/{hid}", headers=com).json()["comercio"]["id"] == comercio
    ficha = c.get(f"{API}/padron/{comercio}", headers=com).json()
    assert ficha["habilitaciones"][0]["id"] == hid and ficha["solicitudes"][0]["id"] == sid

    mias = {"mias": True, "q": "30.123.456"}
    assert len(c.post(f"{API}/solicitudes/buscar", json=mias, headers=com).json()) == 1
    assert c.post(f"{API}/solicitudes/buscar", json=mias, headers=_admin()).json() == []
