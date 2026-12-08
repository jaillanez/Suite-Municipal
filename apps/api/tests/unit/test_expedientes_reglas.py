from __future__ import annotations

from datetime import date

import pytest

from municipal.modules.expedientes.domain.reglas import (
    EstadoExpediente,
    ExpedienteInvalido,
    SinPermisoExpediente,
    Situacion,
    exigir_destino,
    exigir_en_oficina,
    foliar,
    identificacion,
    interpretar_identificacion,
    siguiente_libre,
    validar_adjunto,
    validar_caratula,
    validar_destino,
    validar_fojas,
    validar_integrante,
    validar_letra_oficina,
    validar_oficina,
    validar_proximo,
)

HOY = date(2026, 12, 2)


def _caratula(**cambios: object) -> dict[str, object]:
    datos: dict[str, object] = {
        "numero": 9001,
        "letra": "p",
        "anio": 2026,
        "asunto": "  Compra de   insumos de prueba ",
        "fecha": date(2026, 10, 20),
        "fojas_iniciales": 0,
        "hoy": HOY,
    }
    datos.update(cambios)
    return datos


def test_caratula_valida_normaliza() -> None:
    c = validar_caratula(**_caratula())  # type: ignore[arg-type]
    assert c.letra == "P"
    assert c.asunto == "Compra de insumos de prueba"
    assert identificacion(c.numero, c.letra, c.anio) == "9001-P-2026"


@pytest.mark.parametrize(
    "cambio",
    [
        {"numero": 0},
        {"letra": "D1"},
        {"letra": "ABCDEFG"},
        {"anio": 1999},
        {"anio": 2027, "fecha": date(2027, 1, 2)},
        {"fecha": date(2026, 12, 3)},
        {"fecha": date(2025, 12, 31)},
        {"asunto": "abc"},
        {"fojas_iniciales": -1},
    ],
)
def test_caratula_invalida(cambio: dict[str, object]) -> None:
    with pytest.raises(ExpedienteInvalido):
        validar_caratula(**_caratula(**cambio))  # type: ignore[arg-type]


def test_interpretar_identificacion() -> None:
    assert interpretar_identificacion("8192") == (8192, None, None)
    assert interpretar_identificacion("8192-d") == (8192, "D", None)
    assert interpretar_identificacion("8192 D 2026") == (8192, "D", 2026)
    assert interpretar_identificacion("8192/2026") == (8192, None, 2026)
    assert interpretar_identificacion("insumos") is None
    assert interpretar_identificacion("8192-D-2026-1") is None


def test_foliar_consecutivo() -> None:
    assert foliar(0, 1) == (1, 1, 1)
    assert foliar(10, 3) == (11, 13, 13)
    # Archivar no consume folio.
    assert foliar(13, 0) == (None, None, 13)
    with pytest.raises(ExpedienteInvalido):
        validar_fojas(0)
    with pytest.raises(ExpedienteInvalido):
        validar_fojas(501)


def test_solo_la_oficina_que_lo_tiene_actua() -> None:
    en_compras = Situacion(EstadoExpediente.EN_OFICINA, "COMP", None)
    exigir_en_oficina(en_compras, frozenset({"COMP"}))
    with pytest.raises(SinPermisoExpediente):
        exigir_en_oficina(en_compras, frozenset({"CONT"}))
    with pytest.raises(ExpedienteInvalido):
        exigir_en_oficina(Situacion(EstadoExpediente.EN_PASE, "COMP", "CONT"), frozenset({"COMP"}))
    with pytest.raises(ExpedienteInvalido):
        exigir_en_oficina(Situacion(EstadoExpediente.ARCHIVADO, "COMP", None), frozenset({"COMP"}))


def test_solo_el_destino_recibe() -> None:
    en_pase = Situacion(EstadoExpediente.EN_PASE, "COMP", "CONT")
    exigir_destino(en_pase, frozenset({"CONT"}))
    with pytest.raises(SinPermisoExpediente):
        exigir_destino(en_pase, frozenset({"COMP"}))
    with pytest.raises(ExpedienteInvalido):
        exigir_destino(Situacion(EstadoExpediente.EN_OFICINA, "COMP", None), frozenset({"COMP"}))


def test_destino_del_pase() -> None:
    validar_destino("COMP", "CONT", True)
    with pytest.raises(ExpedienteInvalido):
        validar_destino("COMP", "COMP", True)
    with pytest.raises(ExpedienteInvalido):
        validar_destino("COMP", "CONT", False)


def test_oficina_e_integrante() -> None:
    assert validar_oficina(" mesa ", " Mesa de  Entradas") == ("MESA", "Mesa de Entradas")
    with pytest.raises(ExpedienteInvalido):
        validar_oficina("M", "Mesa")
    with pytest.raises(ExpedienteInvalido):
        validar_oficina("ME SA", "Mesa de Entradas")
    assert validar_integrante(" Ana@Prueba.TEST ", "Ana Prueba") == (
        "ana@prueba.test",
        "Ana Prueba",
    )
    with pytest.raises(ExpedienteInvalido):
        validar_integrante("sin-arroba", "Ana Prueba")
    assert validar_letra_oficina(" d ") == "D"
    assert validar_letra_oficina("") is None
    assert validar_letra_oficina(None) is None
    assert validar_letra_oficina("", "sgob") == "SGOB"
    assert validar_letra_oficina(" ", "OF1") is None
    assert validar_letra_oficina("cont") == "CONT"
    for mala in ("D1", "ABCDEFG", "D-"):
        with pytest.raises(ExpedienteInvalido):
            validar_letra_oficina(mala)


def test_adjunto_por_contenido() -> None:
    pdf = validar_adjunto("nota firmada.pdf", b"%PDF-1.7 prueba", 1024)
    assert pdf.tipo == "application/pdf"
    assert validar_adjunto("foto.png", b"\x89PNG\r\n\x1a\nresto", 1024).tipo == "image/png"
    assert validar_adjunto("../../x?.pdf", b"%PDF-1", 1024).nombre_archivo == ".._.._x_.pdf"
    with pytest.raises(ExpedienteInvalido):
        validar_adjunto("falso.pdf", b"MZ ejecutable", 1024)
    with pytest.raises(ExpedienteInvalido):
        validar_adjunto("vacio.pdf", b"", 1024)
    with pytest.raises(ExpedienteInvalido):
        validar_adjunto("grande.pdf", b"%PDF-" + b"0" * 2000, 1024)


def test_numero_automatico_sigue_al_ultimo_y_saltea_los_cargados_a_mano() -> None:
    assert siguiente_libre(0, set()) == 1  # primer expediente del año
    assert siguiente_libre(14, set()) == 15
    # 15 y 16 ya se cargaron a mano (venían del sistema anterior): no se repiten.
    assert siguiente_libre(14, {15, 16, 20}) == 17
    with pytest.raises(ExpedienteInvalido):
        siguiente_libre(9_999_999, set())


def test_proximo_numero_valido() -> None:
    assert validar_proximo(8193) == 8193
    for malo in (0, -1, 10_000_000, True):
        with pytest.raises(ExpedienteInvalido):
            validar_proximo(malo)
