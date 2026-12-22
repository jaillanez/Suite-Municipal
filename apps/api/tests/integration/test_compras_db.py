"""Compras contra PostgreSQL real: pedido, presupuestos, cuadro comparativo y adjudicación.

Datos de prueba identificables y separados de los reales: oficina «PRBA» (pide), integrante de
prueba en la oficina de Compras (COMP), expedientes con letra «ZZZ», artículos «ZZ-…» y
proveedores «PRUEBA-Compras …». Se borran al terminar con el rol dueño del esquema; el contador
de pedidos del año vuelve a su valor. Los eventos de auditoría no se borran nunca.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from municipal.config import Settings, get_settings
from municipal.main import crear_app
from municipal.modules.identidad.api.deps import get_verificador
from municipal.modules.proveedores.domain.cuit import digito_verificador
from municipal.shared.domain.tiempo import hoy_local
from tests.tokens import emitir, verificador_de_prueba

pytestmark = pytest.mark.integration
CFG: Settings = get_settings()
EXP = "/api/v1/expedientes"
CONFIG = "/api/v1/expedientes-config"
API = "/api/v1/compras"
ANIO = hoy_local(CFG.municipio_timezone).year


def _token(roles: list[str], sub: str, email: str) -> dict[str, str]:
    t = emitir(CFG, roles, sub=sub, email=email, email_verified=True, name=f"PRUEBA {sub}")
    return {"Authorization": f"Bearer {t}"}


def _mesa() -> dict[str, str]:
    return _token(["expedientes"], "mesa-prueba", "mesa@prueba.test")


def _pide() -> dict[str, str]:  # integra PRBA, la oficina que pide
    return _token(["usuario"], "pide-prueba", "pide@prueba.test")


def _compras() -> dict[str, str]:  # integra COMP
    return _token(["usuario"], "compras-prueba", "compras@prueba.test")


def _admin() -> dict[str, str]:
    return _token(["administrador"], "admin-prueba", "admin@prueba.test")


def _sql(sentencias: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    engine = create_engine(str(CFG.database_migrator_url))
    salida: list[Any] = []
    with engine.begin() as c:
        for s, p in sentencias:
            r = c.execute(text(s), p)
            salida.append(r.fetchall() if r.returns_rows else None)
    engine.dispose()
    return salida


def _limpiar() -> None:
    exp = "SELECT id FROM expedientes.expediente WHERE letra = 'ZZZ'"
    ped = f"SELECT id FROM compras.pedido WHERE expediente_id IN ({exp})"
    pres = f"SELECT id FROM compras.presupuesto WHERE pedido_id IN ({ped})"
    formas = "SELECT id FROM gasto.forma_contratacion WHERE nombre LIKE 'PRUEBA-Compras%'"
    _sql(
        [
            (f"DELETE FROM compras.precio WHERE presupuesto_id IN ({pres})", {}),
            (
                f"UPDATE compras.pedido_item SET presupuesto_adjudicado_id = NULL "
                f"WHERE pedido_id IN ({ped})",
                {},
            ),
            (f"DELETE FROM compras.presupuesto_archivo WHERE presupuesto_id IN ({pres})", {}),
            (f"DELETE FROM compras.presupuesto WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.invitacion WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.solicitud WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.garantia WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.pliego WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.contratacion WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.tipo_regla WHERE forma_id IN ({formas})", {}),
            ("DELETE FROM gasto.forma_contratacion WHERE nombre LIKE 'PRUEBA-Compras%'", {}),
            (f"DELETE FROM compras.pedido_item WHERE pedido_id IN ({ped})", {}),
            (f"DELETE FROM compras.pedido WHERE expediente_id IN ({exp})", {}),
            (
                "UPDATE compras.numerador n SET ultimo = COALESCE("
                "(SELECT max(numero) FROM compras.pedido p WHERE p.anio = n.anio), 0)",
                {},
            ),
            ("DELETE FROM compras.articulo WHERE codigo LIKE 'ZZ-%'", {}),
            (
                "UPDATE compras.configuracion SET oficina_compras = 'COMP', max_presupuestos = 6, "
                "invitar_por_correo = false, dias_repetidos = 30",
                {},
            ),
            (
                "DELETE FROM proveedores.archivo WHERE proveedor_id IN (SELECT id FROM "
                "proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-Compras%')",
                {},
            ),
            (
                "DELETE FROM proveedores.proveedor_rubro WHERE rubro_id IN (SELECT id FROM "
                "proveedores.rubro WHERE nombre LIKE 'PRUEBA-Compras%')",
                {},
            ),
            ("DELETE FROM proveedores.proveedor WHERE razon_social LIKE 'PRUEBA-Compras%'", {}),
            (f"DELETE FROM expedientes.pase WHERE expediente_id IN ({exp})", {}),
            (f"DELETE FROM expedientes.adjunto WHERE expediente_id IN ({exp})", {}),
            (f"DELETE FROM expedientes.actuacion WHERE expediente_id IN ({exp})", {}),
            ("DELETE FROM expedientes.expediente WHERE letra = 'ZZZ'", {}),
            ("DELETE FROM proveedores.rubro WHERE nombre LIKE 'PRUEBA-Compras%'", {}),
            (
                "DELETE FROM proveedores.documento_requerido WHERE nombre LIKE 'PRUEBA-Compras%'",
                {},
            ),
            ("DELETE FROM expedientes.integrante WHERE email LIKE '%@prueba.test'", {}),
            ("DELETE FROM expedientes.oficina WHERE codigo LIKE 'PRB%'", {}),
        ]
    )


def _cuit() -> str:
    while True:
        base = "20" + f"{random.randrange(10**8):08d}"
        dv = digito_verificador(base)
        if dv >= 0:
            return f"{base}{dv}"


def _proveedor(nombre: str, estado: str = "inscripto") -> str:
    pid = str(uuid.uuid4())
    ahora = datetime.now(UTC)
    _sql(
        [
            (
                "INSERT INTO proveedores.proveedor (id, cuit, razon_social, nombre_fantasia, "
                "domicilio_fiscal, localidad, provincia, codigo_postal, telefono, email, "
                "condicion_iva, ingresos_brutos, estado, motivo_estado, presentada_en, "
                "actualizado_en, enlace_hash, enlace_vence_en) VALUES (:id, :cuit, :rs, '', "
                "'Calle Ficticia 1', 'Rivadavia', 'San Juan', '5400', '000', :email, "
                "'responsable_inscripto', '000', :estado, '', :ahora, :ahora, :hash, :vence)",
                {
                    "id": pid,
                    "cuit": _cuit(),
                    "rs": f"PRUEBA-Compras {nombre}",
                    "email": f"{nombre.lower()}@prueba.test",
                    "estado": estado,
                    "ahora": ahora,
                    "hash": uuid.uuid4().hex + uuid.uuid4().hex,
                    "vence": ahora + timedelta(days=1),
                },
            )
        ]
    )
    return pid


@pytest.fixture
def cliente() -> Iterator[TestClient]:
    _limpiar()
    app = crear_app(CFG)
    app.dependency_overrides[get_verificador] = lambda: verificador_de_prueba(CFG)
    with TestClient(app) as c:
        yield c
    _limpiar()


def _preparar(c: TestClient) -> dict[str, Any]:
    r = c.post(
        f"{CONFIG}/oficinas", json={"codigo": "PRBA", "nombre": "PRUEBA-Pide"}, headers=_mesa()
    )
    assert r.status_code == 201, r.text
    for oficina, email, nombre in [
        ("PRBA", "pide@prueba.test", "PRUEBA Pide"),
        ("COMP", "compras@prueba.test", "PRUEBA Compras"),
    ]:
        r = c.post(
            f"{CONFIG}/integrantes",
            json={"oficina_codigo": oficina, "email": email, "nombre": nombre},
            headers=_mesa(),
        )
        assert r.status_code == 201, r.text
    r = c.post(
        EXP,
        json={
            "numero": 99981,
            "letra": "ZZZ",
            "anio": ANIO,
            "asunto": "PRUEBA-Compra de insumos ficticios",
            "fecha_caratula": f"{ANIO}-01-02",
            "oficina_iniciadora": "PRBA",
        },
        headers=_mesa(),
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


def _pase(c: TestClient, exp_id: str, desde: dict[str, str], hacia: str, recibe: dict[str, str]):
    r = c.post(
        f"{EXP}/{exp_id}/pases",
        json={"hacia_oficina": hacia, "texto": "PRUEBA-Pasen a sus efectos.", "fojas": 1},
        headers=desde,
    )
    assert r.status_code == 201, r.text
    pase = r.json()["pase_pendiente"]["id"]
    r = c.post(f"{EXP}/{exp_id}/pases/{pase}/recibir", headers=recibe)
    assert r.status_code == 200, r.text


def test_circuito_pedido_cotizacion_adjudicacion(cliente: TestClient) -> None:
    exp = _preparar(cliente)
    p_a, p_b = _proveedor("Alfa"), _proveedor("Beta")
    p_susp = _proveedor("Suspendido", estado="suspendido")

    # La oficina que tiene el expediente arma el pedido; Compras todavía no puede.
    nuevo = {
        "expediente_id": exp["id"],
        "oficina_destino": "PRBA",
        "justificacion": "PRUEBA-Hace falta para el curso ficticio",
    }
    assert cliente.post(f"{API}/pedidos", json=nuevo, headers=_compras()).status_code == 403
    r = cliente.post(f"{API}/pedidos", json=nuevo, headers=_pide())
    assert r.status_code == 201, r.text
    ped = r.json()
    url = f"{API}/pedidos/{ped['id']}"
    assert ped["estado"] == "borrador"
    assert ped["anio"] == ANIO and ped["numero"] >= 1
    assert cliente.post(f"{API}/pedidos", json=nuevo, headers=_pide()).status_code == 409

    for desc, cant, unidad in [
        ("Azúcar", "50", "Kilogramo"),
        ("Harina 000", "50", "Kilogramo"),
        ("Dulce de leche repostero", "9", "Pote de 10 kg"),
    ]:
        r = cliente.post(
            f"{url}/items",
            json={"descripcion": desc, "cantidad": cant, "unidad": unidad},
            headers=_pide(),
        )
        assert r.status_code == 201, r.text
    items = r.json()["items"]
    azucar, harina, dulce = (i["id"] for i in items)
    r = cliente.post(
        f"{url}/items",
        json={"descripcion": "PRUEBA-quitar", "cantidad": "0", "unidad": "Unidad"},
        headers=_pide(),
    )
    assert r.status_code == 422

    assert cliente.post(f"{url}/confirmar", json={"fojas": 0}, headers=_pide()).status_code == 422
    # Confirmar agrega la actuación al expediente (2 fojas: 1 y 2).
    r = cliente.post(f"{url}/confirmar", json={"fojas": 2}, headers=_pide())
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "confirmado"
    d = cliente.get(f"{EXP}/{exp['id']}", headers=_pide()).json()
    assert d["actuaciones"][-1]["texto"].startswith(f"Pedido n.º {ped['numero']}/{ANIO}")
    assert (d["actuaciones"][-1]["folio_desde"], d["actuaciones"][-1]["folio_hasta"]) == (1, 2)
    # Confirmado, ya no se cambia.
    r = cliente.post(
        f"{url}/items",
        json={"descripcion": "Otra", "cantidad": "1", "unidad": "Unidad"},
        headers=_pide(),
    )
    assert r.status_code == 422

    # Compras cotiza solo cuando el expediente está en su oficina.
    pres = {"proveedor_id": p_a, "fecha": f"{ANIO}-01-03", "precios": {azucar: "1.772"}}
    assert cliente.post(f"{url}/presupuestos", json=pres, headers=_compras()).status_code == 403
    _pase(cliente, exp["id"], _pide(), "COMP", _compras())
    r = cliente.get(url, headers=_compras())
    assert r.json()["acciones"]["cotizar"] is True

    # Un proveedor no inscripto no cotiza.
    malo = {**pres, "proveedor_id": p_susp}
    r = cliente.post(f"{url}/presupuestos", json=malo, headers=_compras())
    assert r.status_code == 422 and "inscriptos" in r.json()["mensaje"]

    pres_a = {
        "proveedor_id": p_a,
        "fecha": f"{ANIO}-01-03",
        "precios": {azucar: "1.772", harina: "1.725", dulce: ""},
    }
    pres_b = {
        "proveedor_id": p_b,
        "fecha": f"{ANIO}-01-03",
        "precios": {azucar: "1.800", harina: "1.800", dulce: "38.532,2"},
    }
    assert cliente.post(f"{url}/presupuestos", json=pres_a, headers=_compras()).status_code == 201
    r = cliente.post(f"{url}/presupuestos", json=pres_b, headers=_compras())
    assert r.status_code == 201, r.text
    assert cliente.post(f"{url}/presupuestos", json=pres_b, headers=_compras()).status_code == 409
    c = r.json()
    por_item = {i["id"]: i for i in c["items"]}
    assert por_item[azucar]["menor_precio"] == "1772.0000"
    assert por_item[azucar]["importe_menor"] == "88600.00"
    assert por_item[dulce]["importe_menor"] == "346789.80"
    assert c["total_menor_precio"] == "521639.80"  # 88.600 + 86.250 + 346.789,80
    col = {p["columna"]: p for p in c["presupuestos"]}
    assert col[1]["total_cotizado"] == "174850.00"

    # Adjudicar la harina a Beta (no es el menor) exige motivo.
    elegir_b = {"elecciones": {harina: {"presupuesto_id": col[2]["id"]}}, "fojas": 1}
    r = cliente.post(f"{url}/adjudicar", json=elegir_b, headers=_compras())
    assert r.status_code == 422 and "menor precio" in r.json()["mensaje"]
    elegir_b["elecciones"][harina]["motivo"] = "PRUEBA-Mejor plazo de entrega"
    r = cliente.post(f"{url}/adjudicar", json=elegir_b, headers=_compras())
    assert r.status_code == 200, r.text
    fin = r.json()
    assert fin["estado"] == "adjudicado"
    col = {p["columna"]: p for p in fin["presupuestos"]}
    assert col[1]["total_adjudicado"] == "88600.00"  # azúcar
    assert col[2]["total_adjudicado"] == "436789.80"  # harina 90.000 + dulce
    assert fin["total_adjudicado"] == "525389.80"
    d = cliente.get(f"{EXP}/{exp['id']}", headers=_compras()).json()
    texto = d["actuaciones"][-1]["texto"]
    assert "Cuadro comparativo" in texto and "$ 525.389,80" in texto
    assert "PRUEBA-Mejor plazo de entrega" in texto

    # Adjudicado: no se cargan presupuestos; Compras puede reabrir con motivo.
    r = cliente.post(f"{url}/presupuestos", json=pres_a, headers=_compras())
    assert r.status_code == 422
    r = cliente.post(f"{url}/reabrir", json={"motivo": "corto"}, headers=_compras())
    assert r.status_code == 422
    r = cliente.post(
        f"{url}/reabrir", json={"motivo": "PRUEBA-Corregir un precio"}, headers=_compras()
    )
    assert r.status_code == 200 and r.json()["estado"] == "confirmado"
    assert r.json()["total_adjudicado"] == "0.00"


def test_visibilidad_articulos_y_configuracion(cliente: TestClient) -> None:
    exp = _preparar(cliente)
    r = cliente.post(
        f"{API}/pedidos",
        json={"expediente_id": exp["id"], "oficina_destino": "PRBA"},
        headers=_pide(),
    )
    url = f"{API}/pedidos/{r.json()['id']}"
    # Compras no lo ve hasta que el expediente pase por su oficina; Mesa y el admin, sí.
    assert cliente.get(url, headers=_compras()).status_code == 404
    assert cliente.get(url, headers=_mesa()).status_code == 200
    assert cliente.get(url, headers=_admin()).json()["acciones"]["editar"] is False
    ajeno = _token(["usuario"], "ajeno-prueba", "ajeno@prueba.test")
    assert cliente.get(f"{API}/pedidos", headers=ajeno).status_code == 403

    # Artículos: Compras y administradores; la oficina que pide, no.
    art = {"codigo": "zz-16047", "descripcion": "PRUEBA Azúcar de 1 kg", "unidad": "Kilogramo"}
    assert cliente.post(f"{API}/articulos", json=art, headers=_pide()).status_code == 403
    r = cliente.post(f"{API}/articulos", json=art, headers=_compras())
    assert r.status_code == 201 and r.json()["codigo"] == "ZZ-16047"
    assert cliente.post(f"{API}/articulos", json=art, headers=_admin()).status_code == 409
    lista = cliente.get(f"{API}/articulos", params={"q": "zz-160"}, headers=_pide()).json()
    assert [a["codigo"] for a in lista] == ["ZZ-16047"]

    # Configuración: solo administradores.
    cfg = {"oficina_compras": "PRBA", "max_presupuestos": 3}
    assert cliente.put(f"{API}/configuracion", json=cfg, headers=_compras()).status_code == 403
    r = cliente.put(f"{API}/configuracion", json=cfg, headers=_admin())
    assert r.status_code == 200 and r.json()["max_presupuestos"] == 3
    assert (
        cliente.put(
            f"{API}/configuracion", json={**cfg, "max_presupuestos": 13}, headers=_admin()
        ).status_code
        == 422
    )


def test_numeracion_correlativa_por_anio(cliente: TestClient) -> None:
    _preparar(cliente)
    numeros = []
    for n in (99982, 99983):
        r = cliente.post(
            EXP,
            json={
                "numero": n,
                "letra": "ZZZ",
                "anio": ANIO,
                "asunto": "PRUEBA-Otra compra ficticia",
                "fecha_caratula": f"{ANIO}-01-02",
                "oficina_iniciadora": "PRBA",
            },
            headers=_mesa(),
        )
        r = cliente.post(
            f"{API}/pedidos",
            json={"expediente_id": r.json()["id"], "oficina_destino": "PRBA"},
            headers=_pide(),
        )
        assert r.status_code == 201, r.text
        numeros.append(r.json()["numero"])
    assert numeros[1] == numeros[0] + 1
