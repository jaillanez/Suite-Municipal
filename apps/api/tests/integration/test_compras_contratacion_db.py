"""Tipos de contratación, pliego, garantías y pedidos repetidos contra PostgreSQL real. Los topes y
porcentajes son inventados: no salen de ninguna norma."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_compras_cotizacion_db import (
    HOY,
    PDF,
    PUBLICO,
    _archivo,
    _en_compras,
    _pedir,
    _token_de,
    _vencer,
)
from tests.integration.test_compras_db import (
    ANIO,
    API,
    CONFIG,
    EXP,
    _admin,
    _compras,
    _mesa,
    _pase,
    _pide,
    _proveedor,
    _sql,
    cliente,  # noqa: F401  (fixture)
)

pytestmark = pytest.mark.integration
MOTIVO = "PRUEBA-Motivo ficticio suficiente"


def _tipo(c: TestClient, nombre: str, **valores: Any) -> str:
    r = c.post(
        "/api/v1/gasto/formas", json={"nombre": f"PRUEBA-Compras {nombre}"}, headers=_admin()
    )
    assert r.status_code == 201, r.text
    id_forma = str(r.json()["id"])
    if valores:
        r = c.put(f"{API}/tipos/{id_forma}/valores/{HOY}", json=valores, headers=_admin())
        assert r.status_code == 200, r.text
    return id_forma


def _tres_tipos(c: TestClient) -> tuple[str, str, str]:
    """El pedido de `_en_compras` estima $ 987.654: corresponde el concurso."""
    return (
        _tipo(c, "Directa", tope="100.000"),
        _tipo(c, "Concurso", tope="1.000.000", minimo_presupuestos=2),
        _tipo(
            c,
            "Licitación",
            sin_tope=True,
            lleva_pliego=True,
            garantia_oferta=True,
            garantia_oferta_pct="1",
            garantia_cumplimiento=True,
            garantia_cumplimiento_pct="10",
        ),
    )


def _presupuesto(c: TestClient, url: str, proveedor: str, precios: dict[str, str]) -> Any:
    return c.post(
        f"{url}/presupuestos",
        json={"proveedor_id": proveedor, "fecha": HOY.isoformat(), "precios": precios},
        headers=_compras(),
    )


def test_valores_por_fecha(cliente: TestClient) -> None:  # noqa: F811
    tipo = _tipo(cliente, "Valores")
    url = f"{API}/tipos/{tipo}/valores"

    def ver() -> dict[str, Any]:
        filas = cliente.get(f"{API}/tipos", headers=_compras()).json()
        return next(dict(t) for t in filas if t["id"] == tipo)

    assert ver()["vigente"] is None and ver()["reglas"] == []
    ayer, manana = HOY - timedelta(days=1), HOY + timedelta(days=1)
    assert cliente.put(f"{url}/{ayer}", json={"tope": "10"}, headers=_compras()).status_code == 403
    assert cliente.put(f"{url}/{ayer}", json={}, headers=_admin()).status_code == 422
    malo = {"tope": "10", "sin_tope": True}
    assert cliente.put(f"{url}/{ayer}", json=malo, headers=_admin()).status_code == 422
    for fecha, tope in ((ayer, "1.000"), (manana, "2.000,50"), (ayer, "1.500")):
        r = cliente.put(f"{url}/{fecha}", json={"tope": tope}, headers=_admin())
        assert r.status_code == 200, r.text
    # La de mañana ya está cargada, pero hoy rige la otra (corregida, no repetida).
    assert ver()["vigente"]["tope"] == "1500.00"
    assert [r["tope"] for r in ver()["reglas"]] == ["2000.50", "1500.00"]
    assert cliente.delete(f"{url}/{ayer}", headers=_compras()).status_code == 403
    assert cliente.delete(f"{url}/{ayer}", headers=_admin()).status_code == 204
    assert cliente.delete(f"{url}/{ayer}", headers=_admin()).status_code == 404
    assert ver()["vigente"] is None
    eventos = _sql(
        [
            (
                "SELECT accion FROM auditoria.evento WHERE entidad_id = :t "
                "AND accion LIKE 'compras.tipo%'",
                {"t": tipo},
            )
        ]
    )[0]
    assert len(eventos) == 4


def test_sin_topes_cargados_no_se_controla(cliente: TestClient) -> None:  # noqa: F811
    _, url, (azucar, cafe) = _en_compras(cliente)
    d = cliente.get(f"{url}/contratacion", headers=_compras()).json()
    assert d["control"] is False and d["sugerido"] is None and d["elegida"] is None
    assert _presupuesto(cliente, url, _proveedor("Alfa"), {azucar: "1", cafe: "1"}).is_success
    r = cliente.post(f"{url}/adjudicar", json={"fojas": 1}, headers=_compras())
    assert r.status_code == 200, r.text


def test_tipo_sugerido_minimo_y_tope(cliente: TestClient) -> None:  # noqa: F811
    exp, url, (azucar, cafe) = _en_compras(cliente)
    directa, concurso, _ = _tres_tipos(cliente)
    curl = f"{url}/contratacion"
    d = cliente.get(curl, headers=_compras()).json()
    assert d["control"] is True and d["sugerido"]["id"] == concurso and d["puede_elegir"] is True
    d = cliente.get(curl, headers=_pide()).json()
    assert d["puede_elegir"] is False and d["opciones"] == [] and d["puede_garantias"] is False

    # Con topes cargados hace falta el tipo.
    alfa, beta = _proveedor("Alfa"), _proveedor("Beta")
    assert _presupuesto(cliente, url, alfa, {azucar: "5.000", cafe: "5.000"}).is_success
    adjudicar: dict[str, Any] = {"fojas": 1}
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 422 and "tipo de contratación" in r.json()["mensaje"]

    assert cliente.put(curl, json={"forma_id": concurso}, headers=_pide()).status_code == 403
    r = cliente.put(curl, json={"forma_id": directa}, headers=_compras())
    assert r.status_code == 422 and "Concurso" in r.json()["mensaje"]
    r = cliente.put(curl, json={"forma_id": concurso, "motivo": MOTIVO}, headers=_compras())
    assert r.status_code == 200, r.text
    # El sugerido no necesita motivo: no se guarda.
    assert r.json()["elegida"]["motivo"] == ""
    assert "al menos 2" in r.json()["observaciones"][0]

    # Un solo presupuesto: pide el motivo, y con el segundo ya no.
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 422 and "al menos 2" in r.json()["mensaje"]
    r = cliente.get(url, headers=_compras())
    assert r.json()["estado"] == "confirmado"
    assert _presupuesto(cliente, url, beta, {azucar: "120.000", cafe: "120.000"}).is_success
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 200, r.text
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert "Tipo de contratación: PRUEBA-Compras Concurso." in texto

    # Adjudicado no se cambia; al reabrir sí. Beta pasa el tope: 10 × 120.000 × 2.
    r = cliente.put(curl, json={"forma_id": concurso}, headers=_compras())
    assert r.status_code == 422
    r = cliente.post(f"{url}/reabrir", json={"motivo": MOTIVO}, headers=_compras())
    pres_b = next(p["id"] for p in r.json()["presupuestos"] if p["proveedor_id"] == beta)
    eleccion = {"presupuesto_id": pres_b, "motivo": MOTIVO}
    adjudicar["elecciones"] = {azucar: eleccion, cafe: eleccion}
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 422 and "pasa el tope" in r.json()["mensaje"]
    adjudicar["motivo_tipo"] = "PRUEBA-Precio de plaza ficticio"
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 200, r.text
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert "PRUEBA-Precio de plaza ficticio" in texto and "$ 2.400.000,00" in texto

    # La preventiva lleva el tipo que eligió Compras.
    cont = _sql([("SELECT oficina_contaduria FROM gasto.configuracion", {})])[0][0][0]
    r = cliente.post(
        f"{CONFIG}/integrantes",
        json={"oficina_codigo": cont, "email": "pide@prueba.test", "nombre": "PRUEBA Pide"},
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    _pase(cliente, exp, _compras(), cont, _pide())
    gasto = f"/api/v1/gasto/pedidos/{url.rsplit('/', 1)[1]}/preventiva"
    cuerpo = {"forma_id": directa, "lineas": [], "fojas": 1}
    r = cliente.post(gasto, json=cuerpo, headers=_pide())
    assert r.status_code == 422 and "Compras eligió" in r.json()["mensaje"]
    r = cliente.post(gasto, json={**cuerpo, "forma_id": concurso}, headers=_pide())
    assert r.status_code == 422 and "Compras eligió" not in r.json()["mensaje"]


def test_otro_tipo_con_motivo_no_se_vuelve_a_preguntar(cliente: TestClient) -> None:  # noqa: F811
    exp, url, (azucar, cafe) = _en_compras(cliente)
    directa, *_ = _tres_tipos(cliente)
    r = cliente.put(
        f"{url}/contratacion", json={"forma_id": directa, "motivo": MOTIVO}, headers=_compras()
    )
    assert r.status_code == 200 and r.json()["elegida"]["motivo"] == MOTIVO
    assert r.json()["observaciones"] == []
    alfa = _proveedor("Alfa")
    assert _presupuesto(cliente, url, alfa, {azucar: "20.000", cafe: "20.000"}).is_success
    r = cliente.post(f"{url}/adjudicar", json={"fojas": 1}, headers=_compras())
    assert r.status_code == 200, r.text
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert f"Motivo del tipo elegido: {MOTIVO}" in texto


def test_un_tipo_puede_impedir_adjudicar(cliente: TestClient) -> None:  # noqa: F811
    exp, url, (azucar, cafe) = _en_compras(cliente)
    directa = _tipo(cliente, "Directa", tope="100.000", impide_adjudicar=True)
    concurso = _tipo(
        cliente,
        "Concurso",
        tope="1.000.000",
        minimo_presupuestos=2,
        impide_adjudicar=True,
        norma="  PRUEBA-Norma   ficticia ",
    )
    curl = f"{url}/contratacion"
    # Con el motivo no alcanza para pasar el tope.
    r = cliente.put(curl, json={"forma_id": directa, "motivo": MOTIVO}, headers=_compras())
    assert r.status_code == 422 and "Elegí otro tipo" in r.json()["mensaje"]
    r = cliente.put(curl, json={"forma_id": concurso}, headers=_compras())
    assert r.status_code == 200, r.text
    assert r.json()["elegida"]["regla"]["impide_adjudicar"] is True

    precios = {azucar: "5.000", cafe: "5.000"}
    assert _presupuesto(cliente, url, _proveedor("Alfa"), precios).is_success
    adjudicar = {"fojas": 1, "motivo_tipo": MOTIVO}
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 422 and "no deja adjudicar" in r.json()["mensaje"]
    assert cliente.get(url, headers=_compras()).json()["estado"] == "confirmado"
    assert _presupuesto(cliente, url, _proveedor("Beta"), precios).is_success
    r = cliente.post(f"{url}/adjudicar", json=adjudicar, headers=_compras())
    assert r.status_code == 200, r.text
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert "Norma: PRUEBA-Norma ficticia." in texto and MOTIVO not in texto


def test_cambiar_los_valores_no_toca_las_compras_empezadas(  # noqa: F811
    cliente: TestClient,  # noqa: F811
) -> None:
    _, url, _ = _en_compras(cliente)
    tipo = _tipo(cliente, "Anual", tope="1.000.000", norma="PRUEBA-Norma vieja")
    curl = f"{url}/contratacion"
    assert cliente.put(curl, json={"forma_id": tipo}, headers=_compras()).status_code == 200
    # La compra se empezó ayer; hoy rigen valores nuevos.
    ayer = HOY - timedelta(days=1)
    viejo = {"tope": "1.000.000", "norma": "PRUEBA-Norma vieja"}
    nuevo = {"tope": "3.000.000", "norma": "PRUEBA-Norma nueva", "impide_adjudicar": True}
    for fecha, valores in ((ayer, viejo), (HOY, nuevo)):
        r = cliente.put(f"{API}/tipos/{tipo}/valores/{fecha}", json=valores, headers=_admin())
        assert r.status_code == 200, r.text
    _sql(
        [("UPDATE compras.contratacion SET fecha = :f WHERE forma_id = :t", {"f": ayer, "t": tipo})]
    )
    d = cliente.get(curl, headers=_compras()).json()
    assert d["elegida"]["regla"]["norma"] == "PRUEBA-Norma vieja"
    assert d["elegida"]["regla"]["impide_adjudicar"] is False
    opcion = next(o for o in d["opciones"] if o["id"] == tipo)
    assert opcion["regla"]["norma"] == "PRUEBA-Norma nueva"


def test_pliego_y_garantias(cliente: TestClient) -> None:  # noqa: F811
    exp, url, (azucar, cafe) = _en_compras(cliente)
    *_, licitacion = _tres_tipos(cliente)
    curl = f"{url}/contratacion"
    r = cliente.put(curl, json={"forma_id": licitacion, "motivo": MOTIVO}, headers=_compras())
    assert r.status_code == 200, r.text
    alfa, beta = _proveedor("Alfa"), _proveedor("Beta")

    # Sin pliego no se piden precios.
    r = _pedir(cliente, url, [alfa, beta])
    assert r.status_code == 422 and "pliego" in r.json()["mensaje"]
    pliego = {"descripcion": "PRUEBA-Pliego de condiciones", "archivo": _archivo()}
    malo = {**pliego, "archivo": _archivo(b"no es un pdf")}
    assert cliente.post(f"{curl}/pliegos", json=pliego, headers=_pide()).status_code == 403
    assert cliente.post(f"{curl}/pliegos", json=malo, headers=_compras()).status_code == 422
    for _ in range(2):
        r = cliente.post(f"{curl}/pliegos", json=pliego, headers=_compras())
        assert r.status_code == 201, r.text
    uno, dos = (p["id"] for p in r.json()["pliegos"])
    assert cliente.delete(f"{curl}/pliegos/{dos}", headers=_compras()).status_code == 204
    r = cliente.get(f"{curl}/pliegos/{uno}", headers=_pide())
    assert r.status_code == 200 and r.content == PDF
    assert cliente.get(f"{curl}/pliegos/{dos}", headers=_pide()).status_code == 404

    r = _pedir(cliente, url, [alfa, beta])
    assert r.status_code == 200, r.text
    assert cliente.delete(f"{curl}/pliegos/{uno}", headers=_compras()).status_code == 422
    inv = {i["proveedor_id"]: i["id"] for i in r.json()["invitados"]}
    token = _token_de(cliente, url, inv[alfa])
    r = cliente.get(f"{PUBLICO}/{token}")
    assert [p["id"] for p in r.json()["pliegos"]] == [uno]
    r = cliente.get(f"{PUBLICO}/{token}/pliegos/{uno}")
    assert r.status_code == 200 and r.content == PDF
    assert cliente.get(f"{PUBLICO}/no-existe/pliegos/{uno}").status_code == 404
    assert cliente.get(f"{PUBLICO}/{token}/pliegos/{dos}").status_code == 404
    assert cliente.get(f"{url}/cotizacion/pdf", headers=_compras()).status_code == 200

    # Alfa ofrece 10 × 1.000 × 2 = 20.000: garantía de oferta de 200.
    r = cliente.put(f"{PUBLICO}/{token}", json={"precios": {azucar: "1.000", cafe: "1.000"}})
    assert r.status_code == 200, r.text
    r = cliente.get(curl, headers=_compras())
    assert "1000.0000" not in r.text and "20000" not in r.text  # precios cerrados
    _vencer(url)
    r = cliente.post(f"{url}/adjudicar", json={"fojas": 1}, headers=_compras())
    assert r.status_code == 422 and "$ 200,00" in r.json()["mensaje"]

    garantia = {
        "clase": "oferta",
        "proveedor_id": alfa,
        "instrumento": "PRUEBA-Póliza 123",
        "importe": "200",
        "recibida_el": HOY.isoformat(),
        "vence_el": HOY.isoformat(),
    }
    gurl = f"{curl}/garantias"
    for cambio in (
        {"clase": "otra"},
        {"clase": "cumplimiento"},
        {"importe": "0"},
        {"instrumento": ""},
        {"recibida_el": (HOY + timedelta(days=1)).isoformat()},
        {"vence_el": (HOY - timedelta(days=1)).isoformat()},
        {"proveedor_id": _proveedor("Gama")},
    ):
        r = cliente.post(gurl, json={**garantia, **cambio}, headers=_compras())
        assert r.status_code == 422, (cambio, r.text)
    assert cliente.post(gurl, json=garantia, headers=_pide()).status_code == 403
    r = cliente.post(gurl, json=garantia, headers=_compras())
    assert r.status_code == 201, r.text
    oferta = r.json()["garantias"][0]["id"]
    r = cliente.post(f"{url}/adjudicar", json={"fojas": 1}, headers=_compras())
    assert r.status_code == 200, r.text
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert "Garantías de oferta: PRUEBA-Compras Alfa, $ 200,00." in texto

    # Falta la de cumplimiento (10 % de lo adjudicado); solo avisa.
    avisos = cliente.get(curl, headers=_compras()).json()["avisos"]
    assert avisos == ["Falta la garantía de cumplimiento de PRUEBA-Compras Alfa ($ 2.000,00)."]
    # Compras la registra y la devuelve aunque el expediente esté en otra oficina.
    _pase(cliente, exp, _compras(), "PRBA", _pide())
    cumple = {**garantia, "clase": "cumplimiento", "importe": "2.000", "vence_el": None}
    r = cliente.post(gurl, json=cumple, headers=_compras())
    assert r.status_code == 201 and r.json()["avisos"] == []
    ayer = (HOY - timedelta(days=1)).isoformat()
    devolver = f"{gurl}/{oferta}/devolver"
    assert cliente.post(devolver, json={"fecha": ayer}, headers=_compras()).status_code == 422
    r = cliente.post(devolver, json={"fecha": HOY.isoformat()}, headers=_compras())
    assert r.status_code == 200, r.text
    assert cliente.delete(f"{gurl}/{oferta}", headers=_compras()).status_code == 422
    otra = next(g["id"] for g in r.json()["garantias"] if g["clase"] == "cumplimiento")
    # Devuelta al terminar no vuelve a figurar como faltante; vencida sin devolver, avisa.
    _sql(
        [
            (
                "UPDATE compras.garantia SET recibida_el = recibida_el - 5, "
                "vence_el = recibida_el - 1 WHERE id = :g",
                {"g": otra},
            )
        ]
    )
    assert "venció" in cliente.get(curl, headers=_compras()).json()["avisos"][0]
    r = cliente.post(f"{gurl}/{otra}/devolver", json={"fecha": HOY.isoformat()}, headers=_compras())
    assert r.status_code == 200 and r.json()["avisos"] == []


def test_aviso_de_pedidos_repetidos(cliente: TestClient) -> None:  # noqa: F811
    exp, url, (azucar, cafe) = _en_compras(cliente)
    _tipo(cliente, "Directa", tope="1.000.000")
    curl = f"{url}/contratacion"
    assert cliente.get(curl, headers=_pide()).json()["repetidos"] == []

    # Otro pedido de la misma oficina con un artículo igual, escrito distinto.
    r = cliente.post(
        EXP,
        json={
            "numero": 99982,
            "letra": "ZZZ",
            "anio": ANIO,
            "asunto": "PRUEBA-Otra compra ficticia",
            "fecha_caratula": f"{ANIO}-01-02",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    otro_exp = r.json()["id"]
    r = cliente.post(
        f"{API}/pedidos",
        json={
            "expediente_id": otro_exp,
            "oficina_destino": "PRBA",
            "justificacion": "PRUEBA",
            "valor_estimado": "50.000",
        },
        headers=_pide(),
    )
    otro = f"{API}/pedidos/{r.json()['id']}"
    item = {"descripcion": "prueba AZUCAR", "cantidad": "1", "unidad": "Kilogramo"}
    assert cliente.post(f"{otro}/items", json=item, headers=_pide()).status_code == 201
    # El que se está armando ya ve el anterior; el anterior no ve borradores.
    d = cliente.get(f"{otro}/contratacion", headers=_pide()).json()
    assert [x["articulos"] for x in d["repetidos"]] == [["prueba AZUCAR"]]
    assert cliente.get(curl, headers=_pide()).json()["repetidos"] == []
    assert cliente.post(f"{otro}/confirmar", json={"fojas": 1}, headers=_pide()).is_success

    d = cliente.get(curl, headers=_pide()).json()
    assert len(d["repetidos"]) == 1 and d["total_repetidos"] == "1037654.00"
    assert d["pasan_juntos"] is True  # cada uno entra en el tope; juntos, no
    # Compras no ve un expediente que nunca pasó por su oficina.
    assert cliente.get(curl, headers=_compras()).json()["repetidos"] == []
    _pase(cliente, otro_exp, _pide(), "COMP", _compras())
    assert len(cliente.get(curl, headers=_compras()).json()["repetidos"]) == 1

    tipo = cliente.get(curl, headers=_compras()).json()["sugerido"]["id"]
    assert cliente.put(curl, json={"forma_id": tipo}, headers=_compras()).is_success
    assert _presupuesto(cliente, url, _proveedor("Alfa"), {azucar: "1", cafe: "1"}).is_success
    assert cliente.post(f"{url}/adjudicar", json={"fojas": 1}, headers=_compras()).is_success
    texto = cliente.get(f"{EXP}/{exp}", headers=_compras()).json()["actuaciones"][-1]["texto"]
    assert "Aviso: la misma oficina pidió algo similar" in texto

    # Se cambia la ventana o se apaga en la configuración; sin el dato, no cambia.
    cfg = {"oficina_compras": "COMP", "max_presupuestos": 6}
    r = cliente.put(f"{API}/configuracion", json=cfg, headers=_admin())
    assert r.json()["dias_repetidos"] == 30
    r = cliente.put(f"{API}/configuracion", json={**cfg, "dias_repetidos": 0}, headers=_admin())
    assert r.status_code == 422
    r = cliente.put(f"{API}/configuracion", json={**cfg, "dias_repetidos": None}, headers=_admin())
    assert r.json()["dias_repetidos"] is None
    assert cliente.get(curl, headers=_compras()).json()["repetidos"] == []
