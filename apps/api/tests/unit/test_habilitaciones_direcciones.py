"""Domicilios escritos a mano: calle, número y cardinal. Casos traídos de suite-tarjeta."""

from __future__ import annotations

from municipal.modules.habilitaciones.domain.direcciones import (
    AVENIDA,
    CALLE,
    CALLEJON,
    ESTE,
    NORTE,
    OESTE,
    PASAJE,
    RUTA,
    SIN,
    SUR,
    analizar,
    clave_calle,
    detectar_tipo_via,
    expandir_abreviaturas,
    extraer_cardinal,
    extraer_numero,
    similitud,
)

# ------------------------------------------------------------------ cardinal (22.1)


def test_cardinal_parentesis_palabra() -> None:
    card, resto = extraer_cardinal("Comandante Cabot 2556 (Oeste)")
    assert card == OESTE
    assert "oeste" not in resto


def test_cardinal_parentesis_letra() -> None:
    assert extraer_cardinal("Cabot 2556 (O)")[0] == OESTE
    assert extraer_cardinal("Mitre 100 (E)")[0] == ESTE


def test_cardinal_palabra_suelta() -> None:
    assert extraer_cardinal("Cabot 2556 Este")[0] == ESTE
    assert extraer_cardinal("Mendoza Sur 500")[0] == SUR
    assert extraer_cardinal("Rawson Norte 12")[0] == NORTE


def test_cardinal_letra_con_punto_al_final() -> None:
    assert extraer_cardinal("Cabot 2556 O.")[0] == OESTE


def test_cardinal_sin() -> None:
    assert extraer_cardinal("Comandante Cabot 2556")[0] == SIN


def test_san_no_es_sur() -> None:
    # "S. Martín" (San) no debe confundirse con Sur.
    assert extraer_cardinal("S. Martin 100")[0] == SIN
    assert extraer_cardinal("San Martin 340")[0] == SIN


# ------------------------------------------------------------------ número de puerta (22.3)


def test_numero_simple() -> None:
    assert extraer_numero("Comandante Cabot 2556")[0] == "2556"


def test_numero_no_toma_25_de_mayo() -> None:
    assert extraer_numero("25 de Mayo 340")[0] == "340"


def test_numero_no_toma_9_de_julio() -> None:
    assert extraer_numero("9 de Julio 150")[0] == "150"


def test_numero_no_toma_ruta() -> None:
    assert extraer_numero("Ruta 40")[0] is None
    assert extraer_numero("Ruta Nacional 20 1234")[0] == "1234"


def test_numero_ignora_km() -> None:
    assert extraer_numero("Ruta 40 Km 5")[0] is None


def test_numero_ignora_cp() -> None:
    assert extraer_numero("Proyectada y Yornet CP: 5407")[0] is None


def test_numero_conserva_alturas_reales_que_empiezan_en_cinco() -> None:
    assert extraer_numero("Avenida Libertador 5250 Oeste")[0] == "5250"


def test_numero_sin_numero() -> None:
    assert extraer_numero("Avda. Cmte. Cabot")[0] is None


# ------------------------------------------------------------------ abreviaturas / tipo (22.3)


def test_expande_abreviaturas() -> None:
    assert expandir_abreviaturas("Avda. Cmte. Cabot") == "avenida comandante cabot"
    assert expandir_abreviaturas("Dr. Ortega") == "doctor ortega"


def test_gral_y_general_convergen() -> None:
    assert expandir_abreviaturas("Libertador Gral San Martin") == expandir_abreviaturas(
        "Libertador General San Martin"
    )


def test_detecta_tipo_via() -> None:
    assert detectar_tipo_via("avenida comandante cabot") == (AVENIDA, "comandante cabot")
    assert detectar_tipo_via("pasaje del carmen") == (PASAJE, "del carmen")
    assert detectar_tipo_via("callejon los andes") == (CALLEJON, "los andes")
    assert detectar_tipo_via("ruta 40") == (RUTA, "40")
    assert detectar_tipo_via("comandante cabot") == (CALLE, "comandante cabot")


# ------------------------------------------------------------------ similitud (22.3)


def test_similitud_alta_para_casi_iguales() -> None:
    assert similitud("libertador general san martin", "libertador general san martn") > 0.9


def test_similitud_baja_para_distintas() -> None:
    assert similitud("comandante cabot", "libertador san martin") < 0.6


# ------------------------------------------------------------------ análisis completo (22.7)


def test_analiza_cabot_oeste() -> None:
    d = analizar("Comandante Cabot 2556 (Oeste)")
    assert d.tipo_via == CALLE
    assert d.cardinal == OESTE
    assert d.numero == "2556"
    assert d.nombre_calle == "comandante cabot"


def test_analiza_avda_cmte_cabot() -> None:
    d = analizar("Avda. Cmte. Cabot")
    assert d.tipo_via == AVENIDA
    assert d.nombre_calle == "comandante cabot"
    assert d.numero is None
    assert d.cardinal == SIN


def test_analiza_libertador_san_martin() -> None:
    d = analizar("Avenida Libertador Gral. San Martín 7179")
    assert d.tipo_via == AVENIDA
    assert d.numero == "7179"
    assert d.nombre_normalizado == "libertador general san martin"  # sin el tipo de vía
    assert "san martin" in d.nombre_calle


def test_analiza_25_de_mayo() -> None:
    d = analizar("25 de Mayo 340")
    assert d.numero == "340"  # crítico: no toma el 25
    assert d.nombre_normalizado == "25 de mayo"


def test_analiza_ruta() -> None:
    d = analizar("Ruta 40 Km 5")
    assert d.tipo_via == RUTA
    assert d.numero is None


# ---------------------------------------------------- casos reales del relevamiento (§22.8)
# Direcciones de Google/relevamiento que quedaban sucias en la base: cardinal como letra suelta
# (tras el número o al final), barrio/CP pegados sin coma, y el nombre de la calle repetido. Son
# las variantes de mayor impacto que se detectaron sin confirmar; quedan como test para que la
# normalización no vuelva a producir esas claves.


def test_real_cardinal_suelto_tras_numero_con_barrio_y_cp() -> None:
    d = analizar(
        "Libertador General San Martin 3308 O Barrio Avenida Libertador San Martin CP 5407"
    )
    assert d.cardinal == OESTE
    assert d.numero == "3308"
    assert d.nombre_normalizado == "libertador general san martin"


def test_real_cardinal_suelto_sin_numero() -> None:
    d = analizar("Ignacio de la Roza O Barrio Avenida Ignacio de la Roza CP 5407")
    assert d.cardinal == OESTE
    assert d.nombre_normalizado == "ignacio de la roza"


def test_real_calle_repetida_tras_barrio() -> None:
    d = analizar("Rastreador Calivar S Barrio Calle Rastreador Calivar CP 5407")
    assert d.cardinal == SUR
    assert d.nombre_normalizado == "rastreador calivar"


def test_real_abreviatura_lib_y_cardinal_letra_final() -> None:
    d = analizar("lib general san martin n")
    assert d.cardinal == NORTE
    assert d.nombre_normalizado == "libertador general san martin"


def test_real_benavidez_cardinal_o() -> None:
    d = analizar("benavidez o barrio calle benavidez cp 5407")
    assert d.cardinal == OESTE
    assert d.nombre_normalizado == "benavidez"


# ---------------------------------------------------- marcador de número "Nº/N°/Nro" (§25.4)
# El padrón municipal escribe la altura como "MEGLIOLI Nº 525 (SUR)". El marcador "Nº" NO es la
# calle ni el cardinal Norte: sin tratarlo, la calle quedaba "meglioli n" y una sola calle se
# partía en varios grupos, ensuciando el orden de las rutas de inspección.


def test_numero_marcado_no_contamina_la_calle() -> None:
    d = analizar("MEGLIOLI Nº 525 (SUR)")
    assert d.cardinal == SUR
    assert d.numero == "525"
    assert d.nombre_normalizado == "meglioli"  # no "meglioli n"


def test_numero_marcado_grado_y_letra_cardinal() -> None:
    d = analizar("MEGLIOLI N° 656 (SUR)")
    assert d.cardinal == SUR
    assert d.numero == "656"
    assert d.nombre_normalizado == "meglioli"


def test_numero_marcado_tiene_prioridad_sobre_casa() -> None:
    # "Nº 1637" es la altura, aunque después venga "CASA-11": el marcador desambigua.
    d = analizar("MEGLIOLI Nº 1637 (SUR) MNZA-6 / CASA-11")
    assert d.cardinal == SUR
    assert d.numero == "1637"  # crítico: no toma el 11 de CASA-11
    assert d.nombre_normalizado.startswith("meglioli")  # empieza por la calle, no por "n"


def test_nro_abreviatura_marca_numero() -> None:
    assert extraer_numero("Roza Nro 806")[0] == "806"
    assert extraer_numero("Roza Nro. 806")[0] == "806"


def test_n_sola_no_es_marcador_de_numero() -> None:
    # Solo "Nº/N°/Nro/Número" es marcador. La "n" sola (sin º/ro) NO lo es: no debe borrarse como
    # si fuera un marcador. El cardinal Norte al final del domicilio se sigue detectando aparte.
    assert extraer_numero("Cabot n 2556")[0] == "2556"  # altura por la vía genérica
    assert analizar("Cabot Nº 2556").nombre_normalizado == "cabot"  # marcador: se saca
    assert analizar("lib general san martin n").cardinal == NORTE  # "n" final = cardinal


def test_real_hipolito_irigoyen_cardinal_s() -> None:
    d = analizar("hipolito irigoyen s")
    assert d.cardinal == SUR
    assert d.nombre_normalizado == "hipolito irigoyen"


def test_real_manuel_zaballa_repetida() -> None:
    d = analizar("manuel zaballa n barrio calle manuel zaballa cp 5407")
    assert d.cardinal == NORTE
    assert d.nombre_normalizado == "manuel zaballa"


def test_real_abreviatura_nte() -> None:
    assert analizar("manuel zavalla nte").cardinal == NORTE
    palmas = analizar("las palmas nte")
    assert palmas.cardinal == NORTE
    assert palmas.nombre_normalizado == "las palmas"


def test_real_meglioli_es_calle_no_ruido() -> None:
    # "Meglioli" es una calle real (Meglioli Sur 713), no ruido: no debe borrarse del nombre.
    d = analizar("Meglioli Sur 713, J5406 Rivadavia, San Juan, Argentina")
    assert d.nombre_normalizado == "meglioli"
    assert d.cardinal == SUR
    assert d.numero == "713"


def test_real_nombre_repetido_se_colapsa() -> None:
    # Red de seguridad: si la segmentación no atrapa todo, el nombre repetido entero se colapsa.
    d = analizar("san martin san martin")
    assert d.nombre_normalizado == "san martin"


def test_clave_calle_incluye_cardinal() -> None:
    assert clave_calle("comandante cabot", OESTE) != clave_calle("comandante cabot", ESTE)


def test_nunca_lanza() -> None:
    for texto in ("", "   ", "?!.", "123", "(Oeste)", "s/n", "Barrio o Manzana 3"):
        d = analizar(texto)
        assert d.texto_original == texto
