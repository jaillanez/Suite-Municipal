"""Reglas puras de Flota (traídas de las pruebas de suite-tarjeta y adaptadas)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from municipal.modules.flota.domain.catalogo import (
    ClaseCatalogo,
    codigo_desde_nombre,
    mismo_nombre,
    sigla_libre,
    sigla_sugerida,
    validar_sigla,
)
from municipal.modules.flota.domain.importacion import (
    CAMPOS_PATRIMONIAL,
    CAMPOS_POLIZA,
    fecha,
    fila_mapeada,
    sugerir_mapeo,
    tipo_unidad,
)
from municipal.modules.flota.domain.reglas import (
    Documento,
    EstadoDocumento,
    FlotaInvalida,
    OrigenDato,
    Procedencia,
    TipoDocumento,
    campo_vacio,
    codigo_interno,
    codigo_qr_valido,
    convertir,
    estado_documento,
    generar_codigo_qr,
    limpiar,
    mostrar_dominio,
    no_debe_salir,
    normalizar_dominio,
    prefijo_codigo,
    puede_escribir,
    resumir,
    semaforo,
    telefono_chofer,
    tipo_por_contenido,
    validar_archivo,
    vigente_por_tipo,
)

HOY = date(2026, 10, 3)


@pytest.mark.parametrize("texto", ["AB123CD", "ab 123 cd", "AB 123 CD", "ab-123-cd", " Ab123Cd "])
def test_dominio_mercosur_normalizado_es_la_misma_clave(texto: str) -> None:
    assert normalizar_dominio(texto) == "AB123CD"


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [("ABC123", "ABC123"), ("abc 123", "ABC123"), ("A123BCD", "A123BCD"), ("123ABC", "123ABC")],
)
def test_formatos_viejo_y_motos_tambien_validos(texto: str, esperado: str) -> None:
    assert normalizar_dominio(texto) == esperado


@pytest.mark.parametrize("texto", ["", None, "AB12CD", "1234567", "ABCDEFG", "AB123C", "ÑA123BC"])
def test_dominio_invalido_es_none(texto: str | None) -> None:
    assert normalizar_dominio(texto) is None


def test_mostrar_y_limpiar() -> None:
    assert mostrar_dominio("AB123CD") == "AB 123 CD"
    assert mostrar_dominio("ABC123") == "ABC 123"
    assert mostrar_dominio("A123BCD") == "A123BCD"
    assert mostrar_dominio(None) == ""
    assert limpiar("ab-1 2") == "AB12"


def test_lo_confirmado_a_mano_no_lo_pisa_nada_automatico() -> None:
    confirmado = Procedencia(OrigenDato.MANUAL, True)
    for origen in (OrigenDato.FUENTE_EXTERNA, OrigenDato.IMPORTACION, OrigenDato.OCR_CEDULA):
        assert not puede_escribir(confirmado, origen=origen, vacio=False)
        assert not puede_escribir(confirmado, origen=origen, vacio=True)
    assert puede_escribir(confirmado, origen=OrigenDato.MANUAL, vacio=False)


def test_fuente_externa_solo_completa_vacios_e_importacion_mejora_no_confirmados() -> None:
    importado = Procedencia(OrigenDato.IMPORTACION, False)
    assert not puede_escribir(importado, origen=OrigenDato.FUENTE_EXTERNA, vacio=False)
    assert puede_escribir(None, origen=OrigenDato.FUENTE_EXTERNA, vacio=True)
    assert puede_escribir(importado, origen=OrigenDato.IMPORTACION, vacio=False)


def test_campo_vacio() -> None:
    assert campo_vacio("marca", "") and campo_vacio("tipo", "OTRO") and campo_vacio("anio", None)
    assert not campo_vacio("criticidad", "MEDIA")
    assert not campo_vacio("tipo", "CAMION")


def _doc(tipo: TipoDocumento, vence: date | None) -> Documento:
    return Documento(str(vence), tipo, vence)


def test_estado_del_documento_respeta_dias_de_aviso() -> None:
    assert estado_documento(None, hoy=HOY, dias_aviso=30) is EstadoDocumento.SIN_FECHA
    vencido = estado_documento(HOY - timedelta(days=1), hoy=HOY, dias_aviso=30)
    assert vencido is EstadoDocumento.VENCIDO
    en_20 = HOY + timedelta(days=20)
    assert estado_documento(en_20, hoy=HOY, dias_aviso=30) is EstadoDocumento.POR_VENCER
    assert estado_documento(en_20, hoy=HOY, dias_aviso=10) is EstadoDocumento.VIGENTE


def test_documento_critico_vencido_activa_no_debe_salir() -> None:
    vencida = _doc(TipoDocumento.VTV, HOY - timedelta(days=3))
    cedula_vencida = _doc(TipoDocumento.CEDULA, HOY - timedelta(days=3))
    criticos = {TipoDocumento.VTV, TipoDocumento.SEGURO}
    assert no_debe_salir([vencida, cedula_vencida], criticos=criticos, hoy=HOY) == [
        TipoDocumento.VTV
    ]
    # Una VTV renovada manda sobre la vieja (la vieja queda en el legajo, no bloquea).
    renovada = _doc(TipoDocumento.VTV, HOY + timedelta(days=300))
    assert no_debe_salir([vencida, renovada], criticos=criticos, hoy=HOY) == []
    assert vigente_por_tipo([vencida, renovada])[TipoDocumento.VTV] is renovada
    # Si la VTV deja de ser crítica en la configuración, no bloquea.
    assert no_debe_salir([vencida], criticos={TipoDocumento.SEGURO}, hoy=HOY) == []


def test_semaforo_y_resumen() -> None:
    assert semaforo([EstadoDocumento.VIGENTE], no_sale=True) == "ROJO"
    assert semaforo([EstadoDocumento.VENCIDO], no_sale=False) == "ROJO"
    assert semaforo([EstadoDocumento.VIGENTE, EstadoDocumento.POR_VENCER], no_sale=False) == (
        "AMARILLO"
    )
    assert semaforo([EstadoDocumento.VIGENTE], no_sale=False) == "VERDE"
    assert semaforo([], no_sale=False) == "GRIS"
    r = resumir(
        [_doc(TipoDocumento.SEGURO, HOY - timedelta(days=1)), _doc(TipoDocumento.VTV, None)],
        hoy=HOY,
        dias_aviso={"VTV": 30},
        criticos={TipoDocumento.SEGURO},
    )
    assert r.semaforo == "ROJO" and r.no_debe_salir == [TipoDocumento.SEGURO]
    assert r.estados[TipoDocumento.VTV] is EstadoDocumento.SIN_FECHA


def test_codigo_qr_no_es_secuencial_ni_adivinable() -> None:
    codigos = [generar_codigo_qr() for _ in range(2000)]
    assert len(set(codigos)) == 2000
    assert all(len(c) == 10 and codigo_qr_valido(c) for c in codigos)
    assert not any(set(c) & set("01ILOUVAEI") for c in codigos)  # sin ambiguos ni vocales
    assert sum(1 for a, b in zip(codigos, codigos[1:], strict=False) if a[:5] == b[:5]) < 5
    assert not codigo_qr_valido("../../etc") and not codigo_qr_valido("AAAAAAAAAA")


def test_codigo_interno_sede_tipo_correlativo() -> None:
    assert sigla_sugerida(ClaseCatalogo.SEDE, "Corralón Norte") == "COR"
    assert sigla_sugerida(ClaseCatalogo.SEDE, "") == "GEN"
    assert sigla_sugerida(ClaseCatalogo.SEDE, "Al") == "ALX"
    assert sigla_sugerida(ClaseCatalogo.TIPO, "Camión regador") == "CA"
    assert sigla_sugerida(ClaseCatalogo.AREA, "Obras") == ""
    assert sigla_libre(ClaseCatalogo.SEDE, "Corralón Sur", {"COR"}) == "CSU"
    assert sigla_libre(ClaseCatalogo.SEDE, "Corralón Sur", {"COR", "CSU"}) == "CO2"
    assert sigla_libre(ClaseCatalogo.SEDE, "Norte", {"NOR"}) == "NO2"
    assert sigla_libre(ClaseCatalogo.AREA, "Obras", {"x"}) == ""
    pref = prefijo_codigo("COR", "CA")
    assert pref == "FL-COR-CA-"
    assert codigo_interno(pref, 7) == "FL-COR-CA-007"
    assert validar_sigla(ClaseCatalogo.SEDE, "cor") == "COR"
    with pytest.raises(FlotaInvalida):
        validar_sigla(ClaseCatalogo.TIPO, "ABC")


def test_nombres_del_catalogo() -> None:
    assert codigo_desde_nombre("Camión regador") == "CAMION_REGADOR"
    assert mismo_nombre("Corralón  norte", "corralon NORTE")
    with pytest.raises(FlotaInvalida):
        codigo_desde_nombre("¡¡!!")


def test_mapeo_de_columnas_asistido() -> None:
    enc = ["Nro Patrimonio", "Patente", "Marca", "Modelo", "Año", "Nº Motor", "Chasis", "Área"]
    m = sugerir_mapeo(enc, CAMPOS_PATRIMONIAL)
    assert m["dominio"] == "Patente"
    assert m["anio"] == "Año"
    assert m["nro_motor"] == "Nº Motor"
    assert m["nro_chasis"] == "Chasis"
    assert m["area_asignada"] == "Área"
    assert m["codigo_patrimonial"] == "Nro Patrimonio"
    assert len(set(m.values())) == len(m)  # una columna, un campo
    pol = sugerir_mapeo(["Dominio", "Compañía", "Póliza", "Vto"], CAMPOS_POLIZA)
    assert pol == {
        "dominio": "Dominio",
        "aseguradora": "Compañía",
        "poliza": "Póliza",
        "vigencia_hasta": "Vto",
    }
    assert fila_mapeada({"Patente": "AB123CD", "Otro": "1"}, {"dominio": "Patente"}) == {
        "dominio": "AB123CD"
    }


def test_fechas_de_planilla() -> None:
    assert fecha("31/12/2026") == date(2026, 12, 31)
    assert fecha("2026-12-31") == date(2026, 12, 31)
    assert fecha("46387") == date(2026, 12, 31)  # número de serie de Excel
    assert fecha(datetime(2026, 1, 2, 10)) == date(2026, 1, 2)
    assert fecha("") is None
    with pytest.raises(ValueError):
        fecha("mañana")


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Camión", "CAMION"),
        ("CAMIONETA", "LIVIANO"),
        ("Pick-up", "LIVIANO"),
        ("Retroexcavadora", "MAQUINARIA"),
        ("Camión volcador", "CAMION"),
        ("Nave espacial", None),
    ],
)
def test_tipo_de_unidad_desde_texto_de_planilla(texto: str, esperado: str | None) -> None:
    assert tipo_unidad(texto) == esperado


def test_convertir() -> None:
    assert convertir("dominio", "ab 123 cd") == "AB123CD"
    assert convertir("anio", "2015.0") == 2015
    assert convertir("anio", "") is None
    assert convertir("criticidad", "alta") == "ALTA"
    for campo, valor in (("dominio", "XX"), ("anio", "1800"), ("criticidad", "urgente")):
        with pytest.raises(FlotaInvalida):
            convertir(campo, valor)


def test_chofer_y_archivos() -> None:
    assert telefono_chofer(" Juan Pérez ", "(264) 555-1234") == ("Juan Pérez", "2645551234")
    with pytest.raises(FlotaInvalida):
        telefono_chofer("Juan", "123")
    assert tipo_por_contenido(b"\xff\xd8\xff\xe0resto") == "image/jpeg"
    assert tipo_por_contenido(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert tipo_por_contenido(b"MZ\x90\x00") is None
    assert validar_archivo(b"%PDF-1.7 ...", 1024) == "application/pdf"
    with pytest.raises(FlotaInvalida):
        validar_archivo(b"%PDF-" + b"x" * 2000, 1024)
    with pytest.raises(FlotaInvalida):
        validar_archivo(b"<script>", 1024)
