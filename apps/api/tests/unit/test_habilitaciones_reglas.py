"""Reglas de habilitaciones comerciales: formulario, pasos de la solicitud, plazos de la
provisoria, prórroga, definitiva, alertas de la bandeja, código de verificación y decreto."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from municipal.modules.habilitaciones.domain.reglas import (
    PLANTILLA_DECRETO,
    Alerta,
    DatoInvalido,
    DatosSolicitud,
    EstadoHabilitacion,
    EstadoSolicitud,
    HabilitacionInvalida,
    Parametros,
    alerta,
    codigo_valido,
    estado_efectivo,
    exigir_paso_solicitud,
    generar_codigo,
    nombre_archivo,
    normalizar_codigo,
    puede_definitiva,
    puede_prorrogar,
    texto_decreto,
    tipo_por_contenido,
    validar_parametros,
    validar_plantilla,
    validar_solicitud,
    vencimiento_definitiva,
    vencimiento_prorroga,
    vencimiento_provisoria,
    vigente,
)

P = Parametros(
    provisoria_dias=15,
    permite_prorroga=True,
    prorroga_dias=15,
    max_prorrogas=1,
    al_vencer_caduca=False,
    inspeccion_obligatoria=True,
    dias_subsanar=30,
    definitiva_vence=False,
    definitiva_vigencia_dias=0,
    aviso_previo_dias=5,
)
HOY = date(2026, 12, 8)
PROV = EstadoHabilitacion.PROVISORIA
OBS = EstadoHabilitacion.CON_OBSERVACIONES
DEF = EstadoHabilitacion.DEFINITIVA

BUENA = DatosSolicitud(
    titular_nombre="  PRUEBA   Ana ",
    titular_apellido="Pérez",
    dni="30.123.456",
    razon_social="PRUEBA SRL",
    nombre_fantasia="",
    calle="Av. Libertador",
    numero="123",
    nomenclatura_catastral="04-12-345678-90",
    rubro="Almacén",
    telefono="264 400-0000",
    email=" Ana@Prueba.TEST ",
)


def test_formulario_normaliza() -> None:
    d = validar_solicitud(BUENA)
    assert d.titular_nombre == "PRUEBA Ana"
    assert d.dni == "30123456"
    assert d.nomenclatura_catastral == "041234567890"
    assert d.email == "ana@prueba.test"


@pytest.mark.parametrize(
    ("cambio", "campo"),
    [
        ({"titular_nombre": " "}, "titular_nombre"),
        ({"dni": "123"}, "dni"),
        ({"dni": "123456789"}, "dni"),
        ({"nomenclatura_catastral": "12345"}, "nomenclatura_catastral"),
        ({"telefono": "4000"}, "telefono"),
        ({"email": "sin-arroba"}, "email"),
        ({"calle": ""}, "calle"),
        ({"rubro": ""}, "rubro"),
    ],
)
def test_formulario_rechaza(cambio: dict[str, str], campo: str) -> None:
    with pytest.raises(DatoInvalido) as e:
        validar_solicitud(replace(BUENA, **cambio))
    assert e.value.campo == campo


def test_pasos_de_la_solicitud() -> None:
    exigir_paso_solicitud(EstadoSolicitud.RECIBIDA, EstadoSolicitud.EN_REVISION)
    exigir_paso_solicitud(EstadoSolicitud.FALTA_DOCUMENTACION, EstadoSolicitud.APROBADA)
    # Recibida no salta a aprobada; aprobada y rechazada son finales.
    with pytest.raises(HabilitacionInvalida):
        exigir_paso_solicitud(EstadoSolicitud.RECIBIDA, EstadoSolicitud.APROBADA)
    with pytest.raises(HabilitacionInvalida):
        exigir_paso_solicitud(EstadoSolicitud.APROBADA, EstadoSolicitud.EN_REVISION)
    with pytest.raises(HabilitacionInvalida):
        exigir_paso_solicitud(EstadoSolicitud.RECHAZADA, EstadoSolicitud.EN_REVISION)


def test_tipo_por_contenido_no_confia_en_la_extension() -> None:
    assert tipo_por_contenido(b"%PDF-1.4 x") == "application/pdf"
    assert tipo_por_contenido(b"\xff\xd8\xff\xe0abc") == "image/jpeg"
    assert tipo_por_contenido(b"\x89PNG\r\n\x1a\nabc") == "image/png"
    assert tipo_por_contenido(b"RIFF1234WEBPxxx") == "image/webp"
    assert tipo_por_contenido(b"MZ ejecutable") is None
    assert nombre_archivo("../../etc/passwd") == ".._.._etc_passwd"
    assert nombre_archivo("") == "archivo"


def test_parametros() -> None:
    validar_parametros(P)
    with pytest.raises(HabilitacionInvalida):
        validar_parametros(replace(P, provisoria_dias=0))
    with pytest.raises(HabilitacionInvalida):
        validar_parametros(replace(P, definitiva_vence=True, definitiva_vigencia_dias=0))


def test_vencimiento_y_estado_efectivo() -> None:
    vence = vencimiento_provisoria(date(2026, 12, 1), P)
    assert vence == date(2026, 12, 16)
    assert estado_efectivo(PROV, vence, HOY, P) == "PROVISORIA"
    assert vigente(PROV, vence, HOY, P)
    # El día del vencimiento todavía vale; al día siguiente figura vencida.
    assert estado_efectivo(PROV, vence, vence, P) == "PROVISORIA"
    assert estado_efectivo(PROV, vence, date(2026, 12, 17), P) == "VENCIDA"
    assert estado_efectivo(PROV, vence, date(2026, 12, 17), replace(P, al_vencer_caduca=True)) == (
        "CADUCADA"
    )
    assert not vigente(PROV, vence, date(2026, 12, 17), P)
    # La definitiva sin vencimiento no vence nunca; la dada de baja no está vigente.
    assert vigente(DEF, None, date(2040, 1, 1), P)
    assert not vigente(EstadoHabilitacion.SIN_EFECTO, None, HOY, P)


def test_prorroga() -> None:
    vence = date(2026, 12, 10)
    assert puede_prorrogar(PROV, 0, vence, HOY, P) is None
    assert puede_prorrogar(PROV, 1, vence, HOY, P) is not None  # ya usó la única
    assert puede_prorrogar(DEF, 0, vence, HOY, P) is not None
    assert puede_prorrogar(PROV, 0, vence, HOY, replace(P, permite_prorroga=False)) is not None
    # Vencida y con «caduca al vencer»: no se prorroga.
    vieja = date(2026, 11, 1)
    assert puede_prorrogar(PROV, 0, vieja, HOY, replace(P, al_vencer_caduca=True)) is not None
    # Se suma desde el vencimiento; si ya pasó, desde hoy.
    assert vencimiento_prorroga(vence, HOY, P) == date(2026, 12, 25)
    assert vencimiento_prorroga(vieja, HOY, P) == date(2026, 12, 23)


def test_definitiva() -> None:
    assert puede_definitiva(PROV, False, None, HOY, P) == "Falta una inspección conforme."
    assert puede_definitiva(PROV, True, None, HOY, P) is None
    assert puede_definitiva(OBS, True, None, HOY, P) is None
    assert (
        puede_definitiva(PROV, False, None, HOY, replace(P, inspeccion_obligatoria=False)) is None
    )
    assert puede_definitiva(DEF, True, None, HOY, P) is not None
    assert vencimiento_definitiva(HOY, P) is None
    con_vencimiento = replace(P, definitiva_vence=True, definitiva_vigencia_dias=365)
    assert vencimiento_definitiva(HOY, con_vencimiento) == date(2027, 12, 8)


def test_alertas_de_la_bandeja() -> None:
    lejos = date(2026, 12, 30)
    assert alerta(PROV, lejos, None, False, HOY, P) is Alerta.INSPECCION_PENDIENTE
    assert alerta(PROV, lejos, None, True, HOY, P) is Alerta.LISTA_DEFINITIVA
    assert alerta(PROV, date(2026, 12, 12), None, True, HOY, P) is Alerta.POR_VENCER
    assert alerta(PROV, date(2026, 12, 1), None, True, HOY, P) is Alerta.VENCIDA
    assert alerta(OBS, lejos, date(2026, 12, 1), False, HOY, P) is Alerta.SUBSANAR_VENCIDO
    assert alerta(DEF, None, None, True, HOY, P) is None
    assert alerta(DEF, date(2026, 12, 10), None, True, HOY, P) is Alerta.POR_VENCER
    assert alerta(EstadoHabilitacion.SIN_EFECTO, None, None, False, HOY, P) is None


def test_codigo_de_verificacion() -> None:
    for _ in range(50):
        c = generar_codigo()
        assert codigo_valido(c), c
    c = generar_codigo()
    sin_guiones = c.replace("-", "").lower()
    assert normalizar_codigo(sin_guiones) == c
    assert normalizar_codigo(sin_guiones[3:]) == c
    assert not codigo_valido("HAB-IIII-0000")  # letras y números que se confunden: no se usan


def test_plantilla_del_decreto() -> None:
    assert validar_plantilla(PLANTILLA_DECRETO) == PLANTILLA_DECRETO
    with pytest.raises(HabilitacionInvalida):
        validar_plantilla("corta")
    with pytest.raises(HabilitacionInvalida, match="cuit"):
        validar_plantilla("Decreto {numero}/{anio} del comercio con CUIT {cuit}")
    texto = texto_decreto(
        PLANTILLA_DECRETO,
        {
            "numero": "1234",
            "anio": "2026",
            "fecha": "8 de diciembre de 2026",
            "nombre": "PRUEBA Almacén",
            "rubro": "Almacén",
            "domicilio": "Av. Libertador 123",
            "firmante": "PRUEBA Intendente",
        },
    )
    assert texto.startswith("DECRETO N.º 1234/2026")
    assert "RIVADAVIA" in texto and "PRUEBA Intendente" in texto and "{" not in texto
