"""La ficha de una persona o empresa contra PostgreSQL real.

Datos ficticios: DNI 0000000X, nomenclaturas «99…» y nombres «PRUEBA…». Se borran al terminar.
"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_bancos_caja_db import CAJA, _integrantes
from tests.integration.test_gasto_db import HOY, _admin, _de, _sql
from tests.integration.test_gasto_db import cliente as _cliente_base  # noqa: F401
from tests.integration.test_rentas_db import API, SELLADO, _emitir, _preparar, _rige_hoy
from tests.integration.test_rentas_db import cliente as _cliente_rentas  # noqa: F401
from tests.unit.test_bancos_caja_reglas import _xlsx
from tests.unit.test_rentas_informes import cuenta, padron, planes

pytestmark = pytest.mark.integration

PERSONAS = f"{API}/contribuyentes/personas"
INMUEBLES = f"{API}/contribuyentes/inmuebles"
UNO, DOS, NUEVE = "990000000001", "990000000002", "990000000009"
DOCUMENTOS = ["00000000", "00000001", "00000002", "00000009", "30000000001", "30000000007"]


def _limpiar() -> None:
    fichas = "SELECT id FROM rentas.contribuyente WHERE documento = ANY(:d)"
    d = {"d": DOCUMENTOS}
    comercios = f"SELECT id FROM rentas.comercio WHERE contribuyente_id IN ({fichas})"
    suyo = (
        f"contribuyente_id IN ({fichas}) OR comercio_id IN ({comercios}) "
        "OR nomenclatura LIKE '9900000000%'"
    )
    _sql(
        [
            (f"DELETE FROM rentas.cambio WHERE {suyo}", d),
            (f"DELETE FROM rentas.documento WHERE {suyo}", d),
            (f"DELETE FROM rentas.comercio WHERE contribuyente_id IN ({fichas})", d),
            ("DELETE FROM rentas.inmueble WHERE nomenclatura LIKE '9900000000%'", {}),
            (f"DELETE FROM rentas.contribuyente_inmueble WHERE contribuyente_id IN ({fichas})", d),
            ("DELETE FROM rentas.contribuyente WHERE documento = ANY(:d)", d),
            ("DELETE FROM rentas.informe WHERE subido_por LIKE 'PRUEBA%'", {}),
            ("DELETE FROM habilitaciones.solicitud WHERE razon_social LIKE 'PRUEBA-%'", {}),
        ]
    )


@pytest.fixture
def cliente(_cliente_rentas: TestClient) -> Iterator[TestClient]:  # noqa: F811
    _limpiar()
    yield _cliente_rentas
    _limpiar()


def _solicitud(dni: str, nomenclatura: str) -> None:
    _sql(
        [
            (
                "INSERT INTO habilitaciones.solicitud (id, anio, numero, estado, origen, "
                "titular_nombre, titular_apellido, dni, razon_social, nombre_fantasia, calle, "
                "numero_puerta, nomenclatura_catastral, rubro, telefono, email, motivo, "
                "tomada_por, enlace_hash, enlace_vence_en, presentada_en, actualizado_en) VALUES "
                "(:id, 1999, 1, 'RECIBIDA', 'WEB', 'VECINO', 'PRUEBA', :dni, 'PRUEBA-SRL', "
                "'PRUEBA-Kiosco', 'PRUEBA-Calle', '1', :nom, 'PRUEBA-Kiosco', '2640000001', "
                "'prueba@prueba.test', '', '', :hash, now(), now(), now())",
                {
                    "id": uuid.uuid4(),
                    "dni": dni,
                    "nom": nomenclatura,
                    "hash": uuid.uuid4().hex,
                },
            )
        ]
    )


def test_ficha_completa(cliente: TestClient) -> None:
    c = cliente
    _preparar(c)
    _integrantes()
    _rige_hoy(c)
    rentas, consulta, teso = _de("rentas"), _de("consultarentas"), _de("tesoreria")
    for filas in (padron(), cuenta(), planes()):
        archivo = base64.b64encode(_xlsx([list(f) for f in filas])).decode()
        cuerpo = {"archivo": archivo, "fecha": "2026-10-02"}
        assert c.post(f"{API}/informes", json=cuerpo, headers=rentas).status_code == 201

    def abrir(documento: str, quien: dict[str, str] = consulta) -> Any:
        return c.post(f"{PERSONAS}/abrir", json={"documento": documento}, headers=quien)

    def ficha(id_: str, quien: dict[str, str] = consulta) -> dict[str, Any]:
        r = c.get(f"{PERSONAS}/{id_}", headers=quien)
        assert r.status_code == 200, r.text
        return dict(r.json())

    # Permisos: solo Rentas, consulta y administradores.
    for quien in (_de("obras"), _de("ajeno")):
        assert abrir("00000001", quien).status_code == 403
        assert c.get(f"{PERSONAS}/{uuid.uuid4()}", headers=quien).status_code == 403
        assert c.get(f"{INMUEBLES}/{UNO}/movimientos", headers=quien).status_code == 403
        r = c.post(f"{PERSONAS}/buscar", json={"texto": "prueba"}, headers=quien)
        assert r.status_code == 403
    assert c.get(f"{PERSONAS}/{uuid.uuid4()}", headers=consulta).status_code == 404
    assert abrir("12").status_code == 422

    # El DNI y el CUIT de una persona abren la misma ficha.
    suscriptora = abrir("00000001").json()["id"]
    assert abrir("20-00000001-9").json()["id"] == suscriptora
    f = ficha(suscriptora)
    assert (f["nombre"], f["documento"]) == ("PRUEBA SUSCRIPTORA", "00000001")
    assert f["telefonos"] == ["2640000000"] and f["correos"] == ["prueba@ejemplo.test"]
    assert {x["nomenclatura"]: x["relaciones"] for x in f["inmuebles"]} == {
        UNO: ["Firmó un plan de pago"]
    }  # el otro plan trae un DNI incompleto
    uno = next(x for x in f["inmuebles"] if x["nomenclatura"] == UNO)
    assert (uno["planes"], uno["impagas"], uno["cuotas"], uno["sin_pago"]) == (1, 2, 2, 1)
    assert uno["ultimo_pago"] == "2026-04-09"
    assert {p["numero"] for p in f["planes"]} == {107001}
    assert f["puede_confirmar"] is False and f["comercios"] == [] and f["proveedor"] is None

    # Un certificado pagado con transferencia: se ve el recibo y el medio.
    r = c.post(
        f"{CAJA}/configuracion/conceptos",
        json={"nombre": "PRUEBA-Sellados", "rubros": ["administrativos"]},
        headers=_admin(),
    )
    assert r.status_code == 201, r.text
    r = c.post(f"{CAJA}/configuracion/cajas", json={"nombre": "PRUEBA-Caja A"}, headers=teso)
    r = c.post(f"{CAJA}/cajas/{r.json()['id']}/abrir", json={"fondo_inicial": "0"}, headers=teso)
    dia = f"{CAJA}/dias/{r.json()['id']}"
    quien_paga = {"contribuyente": "PRUEBA VECINO UNO", "documento": "00000009"}
    liq = _emitir(c, "rentas", SELLADO, **quien_paga, objeto_numero=DOS).json()
    debe = _emitir(c, "rentas", SELLADO, **quien_paga, objeto_numero=DOS).json()
    cobro = {"medio": "efectivo", **quien_paga, "lineas": [], "liquidaciones": [liq["id"]]}
    r = c.post(f"{dia}/cobros", json=cobro, headers=teso)
    assert r.status_code == 201, r.text
    _solicitud("00000009", DOS)

    vecino = abrir("00000009").json()["id"]
    f = ficha(vecino, _admin())
    assert f["nombre"] == "PRUEBA VECINO UNO"
    tramites = {t["numero"]: t for t in f["tramites"]}
    assert tramites[liq["numero"]]["estado"] == "cobrada"
    assert tramites[liq["numero"]]["medio"] == "Efectivo"
    assert tramites[liq["numero"]]["pagada_el"] == HOY.isoformat()
    assert tramites[debe["numero"]]["estado"] == "pendiente"
    assert tramites[debe["numero"]]["recibo"] is None
    assert [p["medio"] for p in f["pagos"]] == ["Efectivo"]
    assert f["pagos"][0]["recibo"] == tramites[liq["numero"]]["recibo"]
    assert [x["nombre"] for x in f["comercios"]] == ["PRUEBA-Kiosco"]
    assert [x["que"] for x in f["movimientos"]].count("Liquidación") == 2
    assert {x["que"] for x in f["movimientos"]} == {"Liquidación", "Pago", "Comercio"}
    assert [x["relaciones"] for x in f["inmuebles"]] == [["Hizo un trámite"]]
    # Quien no puede ver Habilitaciones no ve los comercios ni sus movimientos.
    f = ficha(vecino, rentas)
    assert f["comercios"] == [] and "Comercio" not in {x["que"] for x in f["movimientos"]}

    # Un nombre igual es solo una posibilidad: no suma planes hasta que alguien lo confirma.
    assert {x["nomenclatura"] for x in f["posibles"]} == {UNO, NUEVE} and f["planes"] == []
    ruta = f"{PERSONAS}/{vecino}/inmuebles"
    for quien in (consulta, _de("obras")):
        assert c.put(f"{ruta}/{UNO}", headers=quien).status_code == 403
    assert c.put(f"{ruta}/990000000077", headers=rentas).status_code == 404
    assert c.put(f"{ruta}/{UNO}", headers=rentas).status_code == 204
    assert c.put(f"{ruta}/{UNO}", headers=rentas).status_code == 204  # repetir no cambia nada
    f = ficha(vecino, rentas)
    assert [x["nomenclatura"] for x in f["inmuebles"] if x["confirmado"]] == [UNO]
    assert {x["nomenclatura"] for x in f["posibles"]} == {NUEVE}
    assert [p["numero"] for p in f["planes"]] == [107001]
    d = c.get(f"{INMUEBLES}/{UNO}/movimientos", headers=consulta).json()
    assert [(x["id"], x["nombre"]) for x in d["titulares"]] == [(vecino, "PRUEBA VECINO UNO")]
    d = c.get(f"{INMUEBLES}/{DOS}/movimientos", headers=_admin()).json()
    assert d["titulares"] == [] and len(d["tramites"]) == 2 and len(d["comercios"]) == 1
    assert c.delete(f"{ruta}/{UNO}", headers=consulta).status_code == 403
    assert c.delete(f"{ruta}/{UNO}", headers=rentas).status_code == 204
    assert c.delete(f"{ruta}/{UNO}", headers=rentas).status_code == 404

    # Desde el inmueble se carga el documento del titular, también de una empresa.
    titular = f"{INMUEBLES}/{DOS}/titular"
    cuerpo = {"documento": "30-00000000-1"}
    assert c.post(titular, json=cuerpo, headers=consulta).status_code == 403
    empresa = c.post(titular, json=cuerpo, headers=rentas).json()["id"]
    f = ficha(empresa)
    assert (f["nombre"], f["documento"]) == ("PRUEBA VECINO DOS Y OTRO", "30-00000000-1")

    # Buscar personas: por nombre, DNI o CUIT, y también a quien solo se le cargó el documento.
    def buscar(texto: str) -> dict[str, str]:
        r = c.post(f"{PERSONAS}/buscar", json={"texto": texto}, headers=consulta)
        assert r.status_code == 200, r.text
        return {x["documento"]: x["nombre"] for x in r.json()["filas"]}

    assert buscar("20-00000001-9") == {"00000001": "PRUEBA SUSCRIPTORA"}
    assert buscar("prueba vecino uno") == {"00000009": "PRUEBA VECINO UNO"}
    assert buscar("30-00000000-1") == buscar("dos y otro")
    assert buscar("dos y otro") == {"30-00000000-1": "PRUEBA VECINO DOS Y OTRO"}
    assert buscar("100%") == buscar("") == {}
    # Nada de esto deja el documento en el registro de eventos.
    n = _sql(
        [
            (
                "SELECT count(*) FROM auditoria.evento WHERE accion LIKE 'rentas.titular%' "
                "AND datos::text ~ '00000009|30000000001'",
                {},
            )
        ]
    )
    assert n[0][0][0] == 0
