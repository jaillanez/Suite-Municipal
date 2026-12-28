"""Portal del comercio y DDJJ contra PostgreSQL real: cuentas separadas del municipio, presentar,
observar, corregir, rectificar, carga en papel, aceptar con pase a la ficha y permisos.

Datos de prueba: nombres «PRUEBA-…», correos `@prueba.test`. El correo no sale. Al terminar se borra
todo y el ejercicio vuelve a como estaba.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador, get_verificador_cuenta
from municipal.modules.identidad.infrastructure.verificador import VerificadorCuenta
from municipal.shared.infrastructure.correo import get_correo
from tests.integration.test_gasto_db import CFG, HOY, _admin, _de, _sql
from tests.integration.test_habilitaciones_db import (
    JPG,
    PDF,
    CorreoDePrueba,
    _b64,
    _config,
    _oficinas,
)
from tests.integration.test_habilitaciones_db import _limpiar as _limpiar_oficinas
from tests.tokens import CLAVE, emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
API = "/api/v1/declaraciones"
PORTAL = "/api/v1/portal"
SITIO = "https://comercio.prueba.test"
CFG_PORTAL = CFG.model_copy(
    update={
        "comercio_oidc_issuer": "https://ingreso.prueba.test/realms/comercios",
        "sitio_comercio_url": SITIO,
    }
)
CUIT = "30500000003"


def _cuenta(quien: str, **cambios: Any) -> dict[str, str]:
    cfg = CFG_PORTAL.model_copy(
        update={
            "oidc_issuer": CFG_PORTAL.comercio_oidc_issuer,
            "oidc_audience": CFG_PORTAL.comercio_oidc_audience,
        }
    )
    datos = {"sub": f"cuenta-{quien}", "email": f"{quien}@prueba.test", "email_verified": True}
    return {"Authorization": f"Bearer {emitir(cfg, **{**datos, **cambios})}"}


def _limpiar() -> None:
    suyas = "SELECT id FROM declaraciones.declaracion WHERE comercio LIKE 'PRUEBA-%'"
    comercios = "SELECT id FROM rentas.comercio WHERE nombre LIKE 'PRUEBA-DJ%'"
    _sql(
        [
            (s, {})
            for s in (
                f"DELETE FROM declaraciones.historial WHERE declaracion_id IN ({suyas})",
                f"DELETE FROM declaraciones.archivo WHERE declaracion_id IN ({suyas})",
                f"UPDATE declaraciones.declaracion SET rectifica_id = NULL WHERE id IN ({suyas})",
                "DELETE FROM declaraciones.declaracion WHERE comercio LIKE 'PRUEBA-%'",
                f"DELETE FROM rentas.cambio WHERE comercio_id IN ({comercios})",
                "DELETE FROM rentas.comercio WHERE nombre LIKE 'PRUEBA-DJ%'",
                "DELETE FROM rentas.cambio WHERE contribuyente_id IN "
                "(SELECT id FROM rentas.contribuyente WHERE nombre LIKE 'PRUEBA-DJ%')",
                "DELETE FROM rentas.contribuyente WHERE nombre LIKE 'PRUEBA-DJ%'",
            )
        ]
    )
    _limpiar_oficinas()


@pytest.fixture
def correo() -> CorreoDePrueba:
    return CorreoDePrueba()


@pytest.fixture
def cliente(correo: CorreoDePrueba) -> Iterator[TestClient]:
    ejercicio = _sql([("SELECT * FROM declaraciones.ejercicio WHERE anio = 2027", {})])[0][0]
    oficinas = _sql(
        [("SELECT oficina_comercio, oficinas_consulta FROM habilitaciones.configuracion", {})]
    )[0][0]
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    app.dependency_overrides[get_verificador_cuenta] = lambda: VerificadorCuenta(
        CFG_PORTAL, obtener_clave=lambda _t: CLAVE.public_key()
    )
    app.dependency_overrides[get_correo] = lambda: correo
    from municipal.config import get_settings

    app.dependency_overrides[get_settings] = lambda: CFG_PORTAL
    with TestClient(app) as c:
        yield c
    _limpiar()
    _sql(
        [
            (
                "UPDATE declaraciones.ejercicio SET vence_el = :vence_el, abierta = :abierta, "
                "abre_el = :abre_el, "
                "iva_obligatoria = :iva_obligatoria, sin_iva = :sin_iva, "
                "ultimo_numero = :ultimo_numero, actualizado_por = :actualizado_por "
                "WHERE anio = 2027",
                dict(ejercicio._mapping),
            ),
            (
                "UPDATE habilitaciones.configuracion SET oficina_comercio = :o, "
                "oficinas_consulta = :c",
                {"o": oficinas[0], "c": oficinas[1]},
            ),
        ]
    )


def _datos(**cambios: Any) -> dict[str, Any]:
    return {
        "ejercicio": 2027,
        "cuit": CUIT,
        "nombre": "PRUEBA-DJ Almacén SRL",
        "comercio": "PRUEBA-DJ Don Pepe",
        "domicilio": "Calle PRUEBA 123",
        "actividad": "general",
        "situacion": "diciembre",
        "importe": "30000000.00",
        "firmante": "Ana PRUEBA",
        "dni": "30123456",
        "caracter": "titular",
        "telefono": "264 4000000",
        **cambios,
    }


def _archivo(papel: str, contenido: bytes = PDF) -> dict[str, str]:
    return {"papel": papel, "nombre": f"{papel}.pdf", "contenido_base64": _b64(contenido)}


def _abrir(c: TestClient, **cambios: Any) -> None:
    cuerpo = {
        "vence_el": "2027-01-31",
        "abierta": True,
        "abre_el": "2026-12-01",
        "iva_obligatoria": False,
        "sin_iva": True,
        **cambios,
    }
    r = c.put(f"{API}/ejercicios/2027", json=cuerpo, headers=_de("comercio"))
    assert r.status_code == 200, r.text


def _empezar(c: TestClient, quien: dict[str, str], **cambios: Any) -> str:
    """Los tres pasos de datos, como los guarda el portal."""
    r = c.post(f"{PORTAL}/declaraciones", json=_datos(**cambios), headers=quien)
    assert r.status_code == 201, r.text
    una = f"{PORTAL}/declaraciones/{r.json()['id']}"
    for parte in ("declarado", "firmante"):
        r = c.put(una, json=_datos(parte=parte, **cambios), headers=quien)
        assert r.status_code == 200, r.text
    return una


def _presentar(c: TestClient, quien: dict[str, str], **cambios: Any) -> str:
    una = _empezar(c, quien, **cambios)
    for papel in ("constancia", "firmada"):
        assert c.post(f"{una}/archivos", json=_archivo(papel), headers=quien).status_code == 204
    r2 = c.post(f"{una}/presentar", headers=quien)
    assert r2.status_code == 200, r2.text
    return una.rsplit("/", 1)[1]


def _estado(c: TestClient, id_: str) -> str:
    r = c.get(f"{API}/{id_}", headers=_de("comercio"))
    assert r.status_code == 200, r.text
    return str(r.json()["declaracion"]["resumen"]["estado"])


@pytest.fixture
def con_oficina(cliente: TestClient) -> TestClient:
    _oficinas(cliente)
    assert _config(cliente, _admin(), oficina_comercio="PRBHC", oficinas_consulta=["PRBHQ"]) == 200
    return cliente


def test_las_cuentas_y_los_usuarios_no_se_mezclan(con_oficina: TestClient) -> None:
    c = con_oficina
    ana = _cuenta("ana")
    assert c.get(f"{PORTAL}/cuenta", headers=ana).json()["correo"] == "ana@prueba.test"
    # Un usuario del municipio no entra al portal, ni una cuenta del portal al sistema.
    assert c.get(f"{PORTAL}/cuenta", headers=_admin()).status_code == 401
    assert c.get(f"{API}/inicio", headers=ana).status_code == 401
    assert c.get("/api/v1/sesion", headers=ana).status_code == 401
    assert c.get(f"{PORTAL}/cuenta").status_code == 401
    sin_confirmar = _cuenta("ana", email_verified=False)
    assert c.get(f"{PORTAL}/cuenta", headers=sin_confirmar).status_code == 401
    # Las oficinas que solo consultan Habilitaciones no ven lo que factura un comercio.
    for quien in (_de("consultah"), _de("pide")):
        assert c.get(f"{API}/inicio", headers=quien).status_code == 403
        r = c.post(f"{API}/buscar", json={"ejercicio": 2027}, headers=quien)
        assert r.status_code == 403


def test_de_la_presentacion_a_la_ficha(con_oficina: TestClient, correo: CorreoDePrueba) -> None:
    c, com = con_oficina, _de("comercio")
    ana, beto = _cuenta("ana"), _cuenta("beto")
    # Cerrada: no se puede.
    _abrir(c, abierta=False)
    r = c.post(f"{PORTAL}/declaraciones", json=_datos(), headers=ana)
    assert r.status_code == 422
    # Abierta, pero todavía no llegó el día: abre sola, y mientras tanto avisa desde cuándo.
    manana = (HOY + timedelta(days=1)).isoformat()
    _abrir(c, abre_el=manana, vence_el="2027-12-31")
    assert c.post(f"{PORTAL}/declaraciones", json=_datos(), headers=ana).status_code == 422
    mi = c.get(f"{PORTAL}/cuenta", headers=ana).json()
    assert (mi["ejercicios"], [e["abre_el"] for e in mi["por_abrir"]]) == ([], [manana])
    _abrir(c, abre_el=HOY.isoformat(), vence_el="2027-12-31")
    mi = c.get(f"{PORTAL}/cuenta", headers=ana).json()
    assert ([e["anio"] for e in mi["ejercicios"]], mi["por_abrir"]) == ([2027], [])
    _abrir(c)
    r = c.post(f"{PORTAL}/declaraciones", json=_datos(cuit="30500000004"), headers=ana)
    assert r.status_code == 422
    r = c.post(f"{PORTAL}/declaraciones", json=_datos(), headers=ana)
    assert r.status_code == 201, r.text
    id_ = r.json()["id"]
    una = f"{PORTAL}/declaraciones/{id_}"

    # Quedó guardado el primer paso. Sin los otros no hay hoja ni se presenta.
    mia = c.get(una, headers=ana).json()
    assert mia["completar"] == ["declarado", "firmante"]
    assert (mia["declaracion"]["datos"]["cuit"], mia["declaracion"]["declarado"]) == (CUIT, [])
    assert mia["declaracion"]["datos"]["importe"] is None
    assert c.get(f"{una}/hoja", headers=ana).status_code == 422
    assert c.post(f"{una}/presentar", headers=ana).status_code == 422
    # Un paso con un error no se guarda, y no toca los otros.
    r = c.put(una, json=_datos(parte="declarado", importe=None, cuit="1"), headers=ana)
    assert "facturación" in r.json()["mensaje"]
    for parte in ("declarado", "firmante"):
        r = c.put(una, json=_datos(parte=parte, cuit="1"), headers=ana)
        assert r.json() == {"volver_a_firmar": False}, r.text
    mia = c.get(una, headers=ana).json()
    assert (mia["completar"], mia["declaracion"]["datos"]["cuit"]) == ([], CUIT)

    # Es de Ana: a Beto le contestan como si no existiera, y la oficina todavía no la ve.
    for metodo, ruta in (("GET", una), ("GET", f"{una}/hoja"), ("POST", f"{una}/presentar")):
        assert c.request(metodo, ruta, headers=beto).status_code == 404
    assert c.get(f"{PORTAL}/cuenta", headers=beto).json()["declaraciones"] == []
    assert c.get(f"{API}/{id_}", headers=com).status_code == 404
    r = c.post(f"{API}/buscar", json={"ejercicio": 2027, "q": "PRUEBA-DJ"}, headers=com)
    assert r.json()["filas"] == []

    # Sin constancia o sin firma no se presenta.
    assert c.get(f"{una}/hoja", headers=ana).content.startswith(b"%PDF-")
    assert c.get(f"{una}/comprobante", headers=ana).status_code == 422
    assert "Constancia" in c.post(f"{una}/presentar", headers=ana).json()["mensaje"]
    malo = _archivo("constancia", b"MZ ejecutable")
    assert c.post(f"{una}/archivos", json=malo, headers=ana).status_code == 422
    assert c.post(f"{una}/archivos", json=_archivo("dni"), headers=ana).status_code == 422
    for papel in ("constancia", "firmada"):
        r = c.post(f"{una}/archivos", json=_archivo(papel, JPG), headers=ana)
        assert r.status_code == 204, r.text
        if papel == "constancia":
            assert "firmada" in c.post(f"{una}/presentar", headers=ana).json()["mensaje"]

    # Cambiar lo declarado invalida la firma; cambiar el teléfono, no.
    r = c.put(una, json=_datos(parte="firmante", telefono="264 4111111"), headers=ana)
    assert r.json() == {"volver_a_firmar": False}, r.text
    r = c.put(una, json=_datos(parte="declarado", importe="30000001"), headers=ana)
    assert r.json() == {"volver_a_firmar": True}, r.text
    assert c.post(f"{una}/presentar", headers=ana).status_code == 422
    c.post(f"{una}/archivos", json=_archivo("firmada"), headers=ana)
    r = c.post(f"{una}/presentar", headers=ana)
    assert r.status_code == 200, r.text
    numero = r.json()["numero"]
    assert numero.endswith("/2027")
    assert f"{SITIO}/mi-cuenta/declaraciones/{id_}" in correo.para("ana@prueba.test")[-1].texto
    assert c.get(f"{una}/comprobante", headers=ana).content.startswith(b"%PDF-")
    # Ya presentada no se toca.
    assert c.put(una, json=_datos(parte="comercio"), headers=ana).status_code == 422
    assert c.post(f"{una}/archivos", json=_archivo("otro"), headers=ana).status_code == 422
    assert c.post(f"{una}/presentar", headers=ana).status_code == 422

    # La oficina: categoría en las dos zonas, y los papeles.
    f = c.get(f"{API}/{id_}", headers=com).json()
    assert [(x["zona"], x["categoria"], x["total"]) for x in f["tasas"]] == [
        ("A", "Categoría II", "85500.00"),
        ("B", "Categoría II", "80700.00"),
    ]
    assert f["arca_resultado"] == ""
    papel = f["declaracion"]["papeles"][0]["id"]
    assert c.get(f"{API}/archivos/{papel}", headers=com).content == JPG
    assert c.get(f"{API}/archivos/{papel}", headers=_de("consultah")).status_code == 403
    assert c.get(f"{API}/archivos/{papel}", headers=ana).status_code == 401
    for buscado in (CUIT, "30-50000000-3", numero.split("/")[0], "don pepe"):
        r = c.post(f"{API}/buscar", json={"ejercicio": 2027, "q": buscado}, headers=com)
        assert id_ in [x["id"] for x in r.json()["filas"]], buscado

    r = c.post(f"{API}/buscar", json={"ejercicio": 2027, "q": CUIT, "pagina": 2}, headers=com)
    assert (r.json()["filas"], r.json()["total"], r.json()["por_pagina"]) == ([], 1, 8)

    # Observada: Ana corrige y vuelve con el mismo número y la misma fecha.
    r = c.post(f"{API}/{id_}/arca", json={"resultado": "NO_COINCIDE"}, headers=com)
    assert r.status_code == 422
    arca = {"resultado": "NO_COINCIDE", "detalle": "Otra razón social"}
    assert c.post(f"{API}/{id_}/arca", json=arca, headers=com).status_code == 204
    observar = {"estado": "OBSERVADA", "motivo": " "}
    assert c.post(f"{API}/{id_}/devolver", json=observar, headers=com).status_code == 422
    observar["motivo"] = "Falta el sello"
    assert c.post(f"{API}/{id_}/devolver", json=observar, headers=com).status_code == 204
    assert "Falta el sello" in correo.para("ana@prueba.test")[-1].texto
    assert c.get(una, headers=ana).json()["declaracion"]["motivo"] == "Falta el sello"
    r = c.post(f"{una}/presentar", headers=ana)
    assert r.json()["numero"] == numero
    assert c.get(f"{API}/{id_}", headers=com).json()["arca_resultado"] == ""

    # Aceptar pide la zona y pasa lo declarado a la ficha de un comercio de ese CUIT.
    aceptar = f"{API}/{id_}/aceptar"
    assert c.post(aceptar, json={}, headers=com).status_code == 422
    r = c.post(aceptar, json={"zona": "A", "comercio_id": str(uuid.uuid4())}, headers=com)
    assert r.status_code == 422
    _alta_comercio()
    comercio = c.get(f"{API}/{id_}", headers=com).json()["comercios"][0]
    r = c.post(aceptar, json={"zona": "A", "comercio_id": comercio["id"]}, headers=com)
    assert r.status_code == 204, r.text
    fila = _sql(
        [
            (
                "SELECT ingresos, ingresos_mes::text, declarado_el, zona FROM rentas.comercio "
                "WHERE id = :i",
                {"i": comercio["id"]},
            )
        ]
    )[0][0]
    assert (str(fila[0]), fila[1], fila[2], fila[3]) == ("30000001.00", "2026-12-01", HOY, "A")
    f = c.get(f"{API}/{id_}", headers=com).json()
    assert (f["categoria"], f["zona"], f["calculo"]["total"]) == ("Categoría II", "A", "85500.00")
    assert [h["que"] for h in f["historial"]][-1] == "Aceptada"

    # Rectificativa: la anterior vale hasta que se presenta la nueva. Pedirla dos veces no duplica.
    nueva = c.post(f"{una}/rectificar", headers=ana).json()["id"]
    assert c.post(f"{una}/rectificar", headers=ana).json()["id"] == nueva
    assert _estado(c, id_) == "ACEPTADA"
    otra = f"{PORTAL}/declaraciones/{nueva}"
    r = c.put(otra, json=_datos(parte="comercio", cuit="30600000000"), headers=ana)
    assert r.status_code == 422
    c.put(otra, json=_datos(parte="declarado", importe="100000001"), headers=ana)
    for papel in ("constancia", "firmada"):
        c.post(f"{otra}/archivos", json=_archivo(papel), headers=ana)
    assert c.post(f"{otra}/presentar", headers=ana).json()["numero"] != numero
    assert _estado(c, id_) == "REEMPLAZADA"
    f = c.get(f"{API}/{nueva}", headers=com).json()
    assert f["declaracion"]["rectifica"] == numero
    assert f["tasas"][0]["categoria"] == "Categoría III"

    # Rechazar y volver a abrir, con motivo.
    rechazo = {"estado": "RECHAZADA", "motivo": "PRUEBA"}
    assert c.post(f"{API}/{nueva}/devolver", json=rechazo, headers=com).status_code == 204
    r = c.post(f"{API}/{nueva}/reabrir", json={"motivo": "Me equivoqué"}, headers=com)
    assert r.status_code == 204, r.text
    assert _estado(c, nueva) == "PRESENTADA"
    # Todo quedó en la auditoría, sin CUIT ni importes.
    eventos = _sql(
        [
            (
                "SELECT accion, datos::text FROM auditoria.evento WHERE entidad = 'declaracion' "
                "AND entidad_id = ANY(:ids)",
                {"ids": [id_, nueva]},
            )
        ]
    )[0]
    assert {"declaraciones.presentada", "declaraciones.aceptada", "declaraciones.reabierta"} <= {
        e[0] for e in eventos
    }
    assert not any(CUIT in e[1] or "30000001" in e[1] for e in eventos)


def _alta_comercio() -> None:
    """Un contribuyente y su comercio, como los deja Rentas."""
    persona, local = str(uuid.uuid4()), str(uuid.uuid4())
    columnas = _sql(
        [
            (
                "SELECT table_name, column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = 'rentas' AND table_name IN ('contribuyente', 'comercio') "
                "AND is_nullable = 'NO' AND column_default IS NULL",
                {},
            )
        ]
    )[0]
    valores: dict[str, dict[str, Any]] = {
        "contribuyente": {"id": persona, "documento": CUIT, "nombre": "PRUEBA-DJ SRL"},
        "comercio": {"id": local, "contribuyente_id": persona, "nombre": "PRUEBA-DJ Local"},
    }
    vacios = {"integer": 0, "boolean": False, "jsonb": "{}", "date": HOY}
    for tabla, columna, tipo in columnas:
        if tipo.startswith("timestamp"):
            valores[tabla].setdefault(columna, HOY)
        else:
            valores[tabla].setdefault(columna, vacios.get(tipo, ""))
    _sql(
        [
            (
                f"INSERT INTO rentas.{tabla} ({', '.join(v)}) "
                f"VALUES ({', '.join(f':{k}' for k in v)})",
                v,
            )
            for tabla, v in valores.items()
        ]
    )


def test_termino_papel_e_iva(con_oficina: TestClient, correo: CorreoDePrueba) -> None:
    c, com, ana = con_oficina, _de("comercio"), _cuenta("ana")
    _abrir(c)
    en_papel = _datos(
        recibida_el=HOY.isoformat(),
        correo="ana@prueba.test",
        archivos=[_archivo("constancia"), _archivo("firmada")],
    )
    assert c.post(API, json=en_papel, headers=_de("consultah")).status_code == 403
    r = c.post(API, json={**en_papel, "archivos": [_archivo("firmada")]}, headers=com)
    assert r.status_code == 422
    r = c.post(API, json={**en_papel, "recibida_el": str(HOY + timedelta(days=1))}, headers=com)
    assert r.status_code == 422
    r = c.post(API, json=en_papel, headers=com)
    assert r.status_code == 201, r.text
    id_ = r.json()["id"]
    f = c.get(f"{API}/{id_}", headers=com).json()
    assert (f["origen"], f["declaracion"]["resumen"]["fuera_de_termino"]) == ("PAPEL", False)
    # Dejó su correo: la ve en su cuenta. Otra cuenta, no.
    mias = c.get(f"{PORTAL}/cuenta", headers=ana).json()["declaraciones"]
    assert id_ in [d["id"] for d in mias]
    assert c.get(f"{PORTAL}/cuenta", headers=_cuenta("beto")).json()["declaraciones"] == []
    # Sin correo no se puede devolver para corregir por internet, y no sale ningún aviso.
    antes = len(correo.enviados)
    r = c.post(API, json={**en_papel, "correo": "", "telefono": ""}, headers=com)
    sin_correo = r.json()["id"]
    r = c.post(
        f"{API}/{sin_correo}/devolver",
        json={"estado": "OBSERVADA", "motivo": "PRUEBA"},
        headers=com,
    )
    assert r.status_code == 422
    assert len(correo.enviados) == antes

    # La DDJJ de IVA, si Comercio la hace obligatoria.
    _abrir(c, iva_obligatoria=True)
    una = _empezar(c, ana)
    for papel in ("constancia", "firmada"):
        c.post(f"{una}/archivos", json=_archivo(papel), headers=ana)
    assert "IVA" in c.post(f"{una}/presentar", headers=ana).json()["mensaje"]
    _abrir(c)

    # Vencida: se recibe igual y queda marcada. La rectificativa de una en término no se marca.
    presentada = _presentar(c, ana)
    _sql([("UPDATE declaraciones.ejercicio SET vence_el = '2026-01-31' WHERE anio = 2027", {})])
    tarde = _presentar(c, ana, comercio="PRUEBA-DJ Otro local")
    nueva = c.post(f"{PORTAL}/declaraciones/{presentada}/rectificar", headers=ana).json()["id"]
    otra = f"{PORTAL}/declaraciones/{nueva}"
    for papel in ("constancia", "firmada"):
        c.post(f"{otra}/archivos", json=_archivo(papel), headers=ana)
    assert c.post(f"{otra}/presentar", headers=ana).status_code == 200
    marcas = [
        c.get(f"{API}/{x}", headers=com).json()["declaracion"]["resumen"]["fuera_de_termino"]
        for x in (tarde, nueva)
    ]
    assert marcas == [True, False]


def test_la_habilitacion_en_la_cuenta(con_oficina: TestClient) -> None:
    c, com, ana = con_oficina, _de("comercio"), _cuenta("ana")
    c.post("/api/v1/habilitaciones/callejero", json={"nombre": "PRUEBA-Calle Uno"}, headers=com)
    c.post("/api/v1/habilitaciones/rubros", json={"nombre": "PRUEBA-Almacén"}, headers=com)
    from tests.integration.test_habilitaciones_db import _formulario

    pedidos = c.get("/api/v1/publico/habilitaciones/requisitos").json()["documentos"]
    cuerpo = _formulario([d for d in pedidos if d["obligatorio"]], email="Ana@prueba.test")
    r = c.post("/api/v1/publico/habilitaciones/solicitud", json=cuerpo)
    assert r.status_code == 202, r.text
    assert c.get(f"{PORTAL}/cuenta", headers=_cuenta("beto")).json()["solicitudes"] == []
    (s,) = c.get(f"{PORTAL}/cuenta", headers=ana).json()["solicitudes"]
    una = f"{PORTAL}/solicitudes/{s['id']}"
    assert c.get(una, headers=_cuenta("beto")).status_code == 404
    assert c.get(una, headers=ana).json()["puede_completar"] is False
    archivos = {"archivos": cuerpo["archivos"][:1]}
    assert c.post(f"{una}/archivos", json=archivos, headers=ana).status_code == 422
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET estado = 'FALTA_DOCUMENTACION' WHERE id = :i",
                {"i": s["id"]},
            )
        ]
    )
    assert c.post(f"{una}/archivos", json=archivos, headers=_cuenta("beto")).status_code == 404
    assert c.post(f"{una}/archivos", json=archivos, headers=ana).status_code == 200
    assert c.get(una, headers=ana).json()["estado"] == "EN_REVISION"

    # Traída de suite-tarjeta, conserva el correo como se escribió: igual es de esa cuenta.
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET email = ' Ana@Prueba.test ' WHERE id = :i",
                {"i": s["id"]},
            )
        ]
    )
    assert c.get(una, headers=ana).status_code == 200
    assert c.get(una, headers=_cuenta("beto")).status_code == 404

    # De las unificadas ve una sola; si la que quedó es de otra cuenta, conserva la suya.
    otra = _formulario([d for d in pedidos if d["obligatorio"]], email="ana@prueba.test")
    assert c.post("/api/v1/publico/habilitaciones/solicitud", json=otra).status_code == 202
    dos = c.get(f"{PORTAL}/cuenta", headers=ana).json()["solicitudes"]
    repetida = next(x["id"] for x in dos if x["id"] != s["id"])
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET unificada_en_id = :q WHERE id = :i",
                {"q": s["id"], "i": repetida},
            )
        ]
    )
    ve = c.get(f"{PORTAL}/cuenta", headers=ana).json()["solicitudes"]
    assert [x["id"] for x in ve] == [s["id"]]
    _sql(
        [
            (
                "UPDATE habilitaciones.solicitud SET email = 'beto@prueba.test' WHERE id = :i",
                {"i": s["id"]},
            )
        ]
    )
    ve = c.get(f"{PORTAL}/cuenta", headers=ana).json()["solicitudes"]
    assert [x["id"] for x in ve] == [repetida]


def test_correo_con_mas_de_un_dni(con_oficina: TestClient) -> None:
    """Un mismo correo en solicitudes de dos personas: la cuenta no ve ninguna sin revisión."""
    c, com, ana = con_oficina, _de("comercio"), _cuenta("ana")
    c.post("/api/v1/habilitaciones/callejero", json={"nombre": "PRUEBA-Calle Uno"}, headers=com)
    c.post("/api/v1/habilitaciones/rubros", json={"nombre": "PRUEBA-Almacén"}, headers=com)
    from tests.integration.test_habilitaciones_db import _formulario

    pedidos = c.get("/api/v1/publico/habilitaciones/requisitos").json()["documentos"]
    papeles = [d for d in pedidos if d["obligatorio"]]
    for dni in ("30111222", "30333444"):
        cuerpo = _formulario(papeles, email="ana@prueba.test", dni=dni)
        r = c.post("/api/v1/publico/habilitaciones/solicitud", json=cuerpo)
        assert r.status_code == 202, r.text
    mia = c.get(f"{PORTAL}/cuenta", headers=ana).json()
    assert mia["solicitudes"] == [] and mia["solicitudes_por_revisar"] is True
    assert (
        c.get(f"{PORTAL}/cuenta", headers=_cuenta("beto")).json()["solicitudes_por_revisar"]
        is False
    )
    filas = c.post("/api/v1/habilitaciones/solicitudes/buscar", json={}, headers=com).json()
    por_revisar = [f for f in filas if f["correo_por_revisar"]]
    assert len(por_revisar) == 2
    detalles = [
        c.get(f"/api/v1/habilitaciones/solicitudes/{f['id']}", headers=com).json() for f in filas
    ]
    suyas = {d["dni"]: d for d in detalles if d["email"] == "ana@prueba.test"}
    assert set(suyas) == {"30111222", "30333444"}
    assert all(d["correo_compartido"] and not d["correo_revisado"] for d in suyas.values())
    una, otra = (suyas[d]["fila"]["id"] for d in ("30111222", "30333444"))
    archivos = {"archivos": cuerpo["archivos"][:1]}
    for i in (una, otra):
        assert c.get(f"{PORTAL}/solicitudes/{i}", headers=ana).status_code == 404
        r = c.post(f"{PORTAL}/solicitudes/{i}/archivos", json=archivos, headers=ana)
        assert r.status_code == 404

    # Solo la oficina la habilita, una por una, y se puede volver atrás.
    revisar = f"/api/v1/habilitaciones/solicitudes/{una}/correo"
    assert c.post(revisar, json={"mostrar": True}, headers=ana).status_code == 401
    assert c.post(revisar, json={"mostrar": True}, headers=_de("ajena")).status_code == 403
    r = c.post(revisar, json={"mostrar": True}, headers=com)
    assert r.status_code == 200, r.text
    mia = c.get(f"{PORTAL}/cuenta", headers=ana).json()
    assert [s["id"] for s in mia["solicitudes"]] == [una]
    assert mia["solicitudes_por_revisar"] is True  # falta la otra
    assert c.get(f"{PORTAL}/solicitudes/{otra}", headers=ana).status_code == 404
    assert c.post(revisar, json={"mostrar": False}, headers=com).status_code == 200
    assert c.get(f"{PORTAL}/solicitudes/{una}", headers=ana).status_code == 404
