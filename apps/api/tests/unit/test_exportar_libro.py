"""Descarga del libro banco: filtros (los mismos de la pantalla), Excel y PDF. Datos ficticios."""

from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal

from pypdf import PdfReader

from municipal.modules.bancos.domain.exportar_libro import (
    Filtro,
    LibroParaDescargar,
    Renglon,
    filtrar,
    leer_importe_buscado,
    libro_pdf,
    libro_xlsx,
    nombre_archivo,
)
from municipal.modules.bancos.domain.planilla import leer_xlsx


def _r(n: int, **kw: object) -> Renglon:
    base: dict[str, object] = {
        "fecha": date(2026, 10, 1),
        "concepto": f"PRUEBA {n}",
        "comprobante": str(n),
        "tipo_etiqueta": "Ingreso",
        "ingreso": True,
        "importe": Decimal("100.00"),
        "saldo": Decimal("1000.00"),
        "conciliado": False,
        "anulado": False,
        "motivo_anulacion": "",
    }
    base.update(kw)
    return Renglon(**base)  # type: ignore[arg-type]


RENGLONES = [
    _r(
        1,
        concepto="PRUEBA RECAUD. RED LINK",
        comprobante="10000864653",
        importe=Decimal("543149.50"),
    ),
    _r(
        2,
        concepto="PRUEBA Área Género",
        tipo_etiqueta="Comisión",
        ingreso=False,
        conciliado=True,
        importe=Decimal("12000.00"),
    ),
    _r(
        3,
        concepto="PRUEBA Pago Fácil",
        importe=Decimal("12000.00"),
        anulado=True,
        saldo=None,
        motivo_anulacion="Cargado dos veces",
    ),
]


def _ids(**kw: str) -> list[str]:
    return [r.comprobante for r in filtrar(RENGLONES, Filtro(**kw))]


def test_filtra_igual_que_la_pantalla() -> None:
    assert _ids() == ["10000864653", "2", "3"]
    assert _ids(texto="red link") == ["10000864653"]
    assert _ids(texto="genero") == ["2"]
    assert _ids(texto="8646") == ["10000864653"]
    assert _ids(tipo="Ingreso") == ["10000864653", "3"]
    assert _ids(estado="sin_conciliar") == ["10000864653"]
    assert _ids(estado="conciliado") == ["2"]
    assert _ids(estado="anulado") == ["3"]
    assert _ids(importe="543.149,50") == ["10000864653"]
    assert _ids(importe="$ 12.000") == ["2", "3"]
    assert _ids(importe="abc") == ["10000864653", "2", "3"]
    assert leer_importe_buscado("1,234.50") == Decimal("1234.50")


def _libro(filtro: Filtro) -> LibroParaDescargar:
    return LibroParaDescargar(
        cuenta="PRUEBA Banco n.º 640/4-018",
        denominacion="Rentas Generales",
        desde=date(2026, 10, 1),
        hasta=date(2026, 10, 31),
        saldo_anterior=Decimal("900.00"),
        ingresos=Decimal("543149.50"),
        egresos=Decimal("12000.00"),
        saldo_final=Decimal("532049.50"),
        renglones=filtrar(RENGLONES, filtro),
        filtro=filtro,
        generado=datetime(2026, 12, 18, 5, 0),
    )


def test_excel_se_lee_con_fechas_importes_y_totales() -> None:
    filas = leer_xlsx(libro_xlsx(_libro(Filtro(estado="sin_conciliar"))))
    assert filas[0][0] == "Libro banco: PRUEBA Banco n.º 640/4-018"
    assert any("Filtro: sin conciliar" in f[0] for f in filas if f)
    encabezado = next(i for i, f in enumerate(filas) if f and f[0] == "Fecha")
    assert filas[encabezado][:7] == [
        "Fecha",
        "Concepto",
        "Comprobante",
        "Ingreso",
        "Egreso",
        "Saldo",
        "Conciliación",
    ]
    dato = filas[encabezado + 1]
    assert (
        dato[1] == "PRUEBA RECAUD. RED LINK"
        and dato[3] == "543149.50"
        and dato[6] == "Sin conciliar"
    )
    assert filas[encabezado + 2][0] == "Total de lo listado"


def test_pdf_tiene_el_periodo_y_los_movimientos() -> None:
    contenido = libro_pdf(_libro(Filtro()))
    texto = "".join(p.extract_text() for p in PdfReader(io.BytesIO(contenido)).pages)
    assert "Libro banco: PRUEBA Banco n.º 640/4-018" in texto
    assert "Del 01/10/2026 al 31/10/2026" in texto
    assert "$ 543.149,50" in texto and "Anulado: Cargado dos veces" in texto
    assert (
        nombre_archivo(_libro(Filtro()), "pdf")
        == "libro-banco-prueba-banco-n-640-4-018-20261001-20261031.pdf"
    )
