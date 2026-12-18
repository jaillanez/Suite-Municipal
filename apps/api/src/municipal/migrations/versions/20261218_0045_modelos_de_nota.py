"""Modelos de nota sacados de un expediente real, con formato, para elegir al escribir.

Los modelos se transcribieron de dos expedientes reales que Jorgeilla subió en fotos el
18/12/2026: 4121-T-2026 (eximición de tasas sobre inmueble) y 8192-D-2026 (compra
directa). NO llevan datos de personas: lo que el sistema no
sabe queda entre corchetes para completar ([nombre y apellido], [nomenclatura catastral]…) y lo
que sabe va en variables ({expediente}, {asunto}, {oficina}).

- `uso`: «sugerido» = los tres textos en gris de siempre (no se borran); «nota» = biblioteca de
  modelos que se eligen de una lista y que un administrador agrega, cambia o borra.
- `formato`: el HTML del editor (negrita, alineación, sangría…), como en las actuaciones.

Revision ID: 0045_modelos_de_nota
Revises: 0044_correo_liquidaciones
Create Date: 2026-12-18
"""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0045_modelos_de_nota"
down_revision: str | None = "0044_correo_liquidaciones"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

A = "asistente"
ROL_APP = "municipal_app"
ORIGEN = "modelo de un expediente real (migración)"

# Cada párrafo: (opciones, texto). Opciones: c = centrado, j = justificado, r = a la derecha,
# s = sangría de primera línea, l = ítem de lista con viñetas.
# **así** = negrita, __así__ = subrayado.
Parrafo = tuple[str, str]

MODELOS: tuple[tuple[str, str, tuple[Parrafo, ...]], ...] = (
    (
        "exim_pedido",
        "Eximición de tasas: pedido del vecino (nota de inicio)",
        (
            ("", "Señor"),
            ("", "Intendente Municipal"),
            ("", "S/D"),
            (
                "js",
                "Tengo el agrado de dirigirme a usted y por su digno intermedio ante quien "
                "corresponda, a fin de solicitarle **EXIMICIÓN DE TASA DE SERVICIOS MUNICIPALES** "
                "de acuerdo a lo establecido a través de la **ORDENANZA 3560-CD-2024**, en calidad "
                "de **[jubilado/pensionado, persona con discapacidad…]**, como propietario del "
                "inmueble de Nomenclatura Catastral N° [nomenclatura catastral].",
            ),
            (
                "js",
                "Asimismo, declaro a continuación bajo juramento cumplir con los requisitos allí "
                "establecidos.",
            ),
            ("", "Apellido y nombre: [apellido y nombre]"),
            ("", "Domicilio: [domicilio]"),
            ("", "Teléfono: [teléfono]"),
            ("", "D.N.I. N°: [DNI]"),
        ),
    ),
    (
        "exim_pase_inspectores",
        "Eximición de tasas: Rentas pasa a Inspectores para constatar",
        (
            ("", "Pase a Oficina de **INSPECTORES**"),
            ("r", "__Ref. a Exp. N° {expediente}__"),
            (
                "js",
                "Remitimos a usted las presentes actuaciones a fin que se verifique si en el "
                "domicilio ubicado en **[domicilio del inmueble]**, habita la vivienda "
                "**[apellido y nombre]** y si en el mismo se verifica la existencia de actividad "
                "comercial.",
            ),
            ("c", "Cumplido vuelva."),
        ),
    ),
    (
        "exim_informe_inspectores",
        "Eximición de tasas: informe de Inspectores (vuelve a Rentas)",
        (
            ("", "Expte. N° {expediente}"),
            (
                "js",
                "Pase a **Oficina de Rentas**, a sus efectos, informando que a través de "
                "Inspectores se confeccionó el acta de inspección **N° [número de acta]**, donde "
                "se constata que [no hay] actividad comercial en el domicilio [domicilio del "
                "inmueble], propiedad de [apellido y nombre]. La misma se realizó el día [fecha "
                "de la inspección].",
            ),
            ("", "Sin más, saludo a Ud."),
        ),
    ),
    (
        "exim_pedido_social",
        "Eximición de tasas: Rentas pide informe socioeconómico al Área Social",
        (
            ("", "Señora"),
            ("", "Encargada Área Social"),
            ("", "S/D"),
            ("r", "**REF. EXP. {expediente}**"),
            ("r", "As. __Eximición de Tasas sobre inmueble__"),
            (
                "js",
                "Tenemos el agrado de dirigirnos a usted y por su digno intermedio ante quien "
                "corresponda a los efectos de solicitar en carácter de **__urgente (s/ Ord. "
                "3560-CD-24 Art. 9°)__**, se lleve a cabo **INFORME SOCIO-ECONÓMICO** necesario "
                "para poder emitir dictamen sobre beneficio de **EXIMICIÓN** de tasas sobre "
                "inmueble de **[apellido y nombre]** con domicilio en **[domicilio del "
                "inmueble]**.",
            ),
            ("c", "**__Cumplido vuelva a esta Dirección.__**"),
        ),
    ),
    (
        "exim_eleva_informe_social",
        "Eximición de tasas: el Área Discapacidad eleva el informe social",
        (
            ("r", "__Expediente N°__: {expediente}"),
            ("", "Subsecretaría de Acción Social,"),
            ("", "de la Municipalidad de Rivadavia,"),
            ("", "[nombre de la subsecretaria]"),
            ("", "S/D"),
            (
                "js",
                "Quien suscribe, encargada del Área Discapacidad, tiene el agrado de dirigirse a "
                "usted a fin de informar las actuaciones profesionales teniendo en cuenta lo "
                "solicitado en el expediente.",
            ),
            ("", "Se adjunta informe social."),
            ("", "Sin otro particular, saluda atentamente."),
        ),
    ),
    (
        "pase_cumplido",
        "Pase: habiendo dado cumplimiento (Acción Social a Rentas)",
        (
            ("r", "__As. Expediente {expediente}__"),
            ("", "De nuestra mayor consideración:"),
            (
                "js",
                "Habiendo dado cumplimiento al Expediente N° {expediente}, pase a **[oficina de "
                "destino]**.",
            ),
            ("r", "Sin otro particular, saludo atentamente."),
        ),
    ),
    (
        "exim_pase_asesoria",
        "Eximición de tasas: Rentas pasa a Asesoría Letrada",
        (
            ("", "A"),
            ("", "Asesoría Letrada"),
            ("", "__PRESENTE__"),
            ("r", "__As. Expediente {expediente}__"),
            ("", "De nuestra mayor consideración:"),
            (
                "js",
                "Remito las presentes actuaciones a los efectos nos informe si corresponde el "
                "beneficio de **EXIMICIÓN** de tasas solicitado por **[apellido y nombre]** a "
                "fojas [foja], de acuerdo a la documentación obrante y a lo establecido a través "
                "de **Ordenanza 3560-CD-2024**.",
            ),
            ("c", "Sin más, saludo a usted muy atentamente."),
        ),
    ),
    (
        "exim_dictamen",
        "Eximición de tasas: dictamen de Asesoría Letrada",
        (
            ("r", "**EXP REF N° {expediente}**"),
            ("", "__Sr. Intendente.__"),
            (
                "js",
                "Venidas las presentes actuaciones a esta Asesoría Letrada a fin de expedirse "
                "sobre la eximición de Tasa de Servicios Municipales sobre Inmueble iniciada por "
                "[apellido y nombre], en su carácter de [propietario/adjudicatario] del inmueble "
                "ubicado en [domicilio del inmueble].",
            ),
            (
                "js",
                "Constan en las actuaciones [documentación presentada: DNI, informe de dominio, "
                "recibo de haberes, certificado de libre deuda, certificado único de "
                "discapacidad, acta de inspección N° …, informe social…].",
            ),
            (
                "js",
                "Por todo lo expuesto, esta Asesoría Letrada sugiere otorgar el beneficio "
                "solicitado, en cumplimiento de los requisitos descriptos en la Ordenanza N° "
                "3560, en su art. 8 inc. [inciso], el que dispone: “[texto del inciso]”, debiendo "
                "continuar las actuaciones para la intervención de las áreas competentes y el "
                "dictado del acto administrativo pertinente.",
            ),
        ),
    ),
    (
        "exim_informe_auditoria",
        "Eximición de tasas: informe de Auditoría General Municipal",
        (
            ("", "**__Informe N°__ [número]/[año] A.G.M.**"),
            ("", "**__Expediente N°__ {expediente}**"),
            ("", "**__Referencia:__** {asunto}"),
            ("", "Al"),
            ("", "Sr. Intendente Municipal"),
            ("", "S/D"),
            ("", "De mi mayor consideración:"),
            (
                "js",
                "Visto el contenido de las presentes actuaciones y teniendo en cuenta los "
                "informes aportados, esta Auditoría —en función de sus competencias— comparte el "
                "criterio del Dictamen elaborado por el Servicio Jurídico Municipal en la foja que "
                "antecede, según el cual la recurrente cumple con las exigencias previstas para "
                "acceder a lo solicitado.",
            ),
            ("s", "Pase al sector Despacho a sus efectos."),
            ("s", "Sin otro particular, le saludo atentamente."),
        ),
    ),
    (
        "exim_decreto",
        "Eximición de tasas: decreto que la otorga",
        (
            ("c", "**DECRETO N° [número] -D.E.-**"),
            ("", "**VISTO:** El Expediente N° {expediente}; y"),
            ("", "**CONSIDERANDO**"),
            (
                "j",
                "Que [apellido y nombre], DNI N° [DNI], solicita la eximición del pago de tasas "
                "de servicios municipales sobre inmueble ubicado en [domicilio del inmueble], NC "
                "N° [nomenclatura catastral].",
            ),
            ("j", "Dirección de Rentas emite los informes correspondientes."),
            (
                "j",
                "Que obra dictamen de Asesoría Letrada quien manifiesta que corresponde otorgar "
                "el beneficio solicitado, en virtud del cumplimiento de los requisitos de la "
                "Ordenanza N° 3560-CD-2024 art. 8, inciso [inciso], el que dispone: “[texto del "
                "inciso]”.",
            ),
            ("j", "Que Auditoría Municipal comparte el dictamen de Asesoría Letrada."),
            ("j", "Que corresponde emitir el pertinente acto administrativo."),
            ("s", "**Por ello**"),
            ("c", "**EL INTENDENTE MUNICIPAL DE RIVADAVIA**"),
            ("c", "**DECRETA**"),
            (
                "j",
                "**__ARTÍCULO 1°:__** Otórgase eximición del pago de tasas de inmueble a favor de "
                "**[apellido y nombre], DNI N° [DNI]**, ubicado en [domicilio del inmueble], **NC "
                "N° [nomenclatura catastral]**, conforme los considerandos de la presente norma "
                "legal.",
            ),
            (
                "j",
                "**__ARTÍCULO 2°:__** El beneficio de eximición tendrá una duración de dos (2) "
                "años, renovable previa presentación de la documentación actualizada y "
                "verificación de que se mantienen las condiciones que dieron lugar al "
                "otorgamiento inicial (art. 13, Ordenanza N° 3560).",
            ),
            (
                "j",
                "**__ARTÍCULO 3°:__** Remítase al Concejo Deliberante para su ratificación, "
                "conforme art. 9° de la Ordenanza N° 3560.",
            ),
            ("j", "**__ARTÍCULO 4°:__** Notifíquese, regístrese, cumplido archívese."),
        ),
    ),
    (
        "eleva_concejo",
        "Elevación al Concejo Deliberante para ratificar",
        (
            ("", "**Sra. Presidente del Concejo Deliberante**"),
            ("", "**de la Municipalidad de Rivadavia**"),
            ("", "**[nombre de la presidente]**"),
            ("", "S/D"),
            (
                "js",
                "Tenemos el agrado de dirigirnos a Ud., y por su intermedio a los demás "
                "integrantes del Cuerpo Deliberativo, a los fines de remitir Expediente N° "
                "{expediente} (Registro de Mesa de Entradas y Salidas del Departamento Ejecutivo "
                "Municipal), sobre [tema], para su ratificación.",
            ),
            ("s", "Saludamos, con atenta consideración."),
        ),
    ),
    (
        "pase_despacho",
        "Providencia de Intendencia: pasen a Despacho",
        (
            ("", "Exp. N° {expediente}."),
            ("", "Pasen las presentes actuaciones a **DESPACHO**."),
            (
                "",
                "Tomado conocimiento, se eleva para su continuidad administrativa y demás "
                "efectos.-",
            ),
        ),
    ),
    (
        "decreto_promulga",
        "Decreto que promulga una ordenanza",
        (
            ("c", "__**DECRETO N° [número] -D.E.-**__"),
            (
                "",
                "**VISTO:** El Expediente N° {expediente} (Registro de Mesa de Entradas y Salidas "
                "del Departamento Ejecutivo Municipal); y",
            ),
            ("", "**CONSIDERANDO**"),
            (
                "j",
                "Que conforme el visto de las presentes actuaciones el Concejo Deliberante de la "
                "Municipalidad de Rivadavia emite Ordenanza Municipal N° [número], de fecha "
                "[fecha de la ordenanza].",
            ),
            (
                "j",
                "Que conforme a las atribuciones que emanan de la Carta Orgánica Municipal, "
                "corresponde promulgar la presente Ordenanza Municipal.",
            ),
            ("", "**POR ELLO**"),
            ("c", "**EL INTENDENTE MUNICIPAL DE RIVADAVIA**"),
            ("c", "**DECRETA**"),
            (
                "j",
                "**__ARTÍCULO 1°:__** Se promulga en todas sus partes la Ordenanza Municipal N° "
                "[número], emitida por el Concejo Deliberante de la Municipalidad de Rivadavia, de "
                "fecha [fecha de la ordenanza].",
            ),
            ("j", "**__ARTÍCULO 2°:__** Publíquese, comuníquese, regístrese, cumplido archívese."),
        ),
    ),
    (
        "constancia_desglose",
        "Constancia de desglose de folios",
        (
            ("c", "**__Referencia Expediente N° {expediente}__**"),
            ("", "**__[OFICINA DE DESTINO]__**"),
            (
                "js",
                "Se deja constancia que se procedió al desglose de los folios [folios], "
                "correspondiente a la Ordenanza N° [número], para su archivo en Despacho.",
            ),
            ("s", "Pasen a los efectos de su conocimiento."),
        ),
    ),
    (
        "compra_nota_pedido",
        "Compra o contratación: nota de pedido de la oficina",
        (
            ("", "Señor"),
            ("", "Intendente de la Municipalidad de Rivadavia"),
            ("", "S/D"),
            (
                "js",
                "Quien suscribe, en su carácter de [cargo], refrendado por [secretaría], se "
                "dirige a "
                "usted con el objetivo de solicitar la compra de [qué se compra o contrata].",
            ),
            ("j", "Los insumos solicitados son:"),
            ("l", "[cantidad y descripción]"),
            ("l", "[cantidad y descripción]"),
            (
                "js",
                "Cabe aclarar que son necesarios para [para qué se usan y quiénes se benefician].",
            ),
            ("r", "Sin otro particular, saluda a Ud. atte."),
        ),
    ),
    (
        "compra_intendencia_hacienda",
        "Compra o contratación: Intendencia pasa a Secretaría de Hacienda",
        (
            ("", "Expediente {expediente}"),
            ("", "Pasen las presentes actuaciones a **SECRETARÍA DE HACIENDA**."),
            (
                "",
                "Tomado conocimiento, se eleva para su continuidad administrativa y demás "
                "efectos.-",
            ),
        ),
    ),
    (
        "compra_hacienda_compras",
        "Compra o contratación: Hacienda pide presupuestos a Compras",
        (
            ("", "SECRETARÍA DE HACIENDA"),
            ("", "__Compras:__"),
            (
                "js",
                "Visto las presentes actuaciones pasen a **Compras** a efectos de adjuntar "
                "presupuestos, constancias fiscales y pedido.",
            ),
        ),
    ),
    (
        "compra_hacienda_imputacion",
        "Compra o contratación: Hacienda pasa a Contaduría, Auditoría y Asesoría Letrada",
        (
            ("", "__Contaduría – Auditoría – Asesoría Letrada:__"),
            (
                "js",
                "Vistas las presentes actuaciones dar curso, pasen a **Contaduría** para su "
                "imputación, luego pasen a **Auditoría** para su intervención. Cumplido pasen a "
                "**Asesoría Letrada** a sus efectos.",
            ),
        ),
    ),
    (
        "compra_auditoria_preventiva",
        "Compra o contratación: intervención preventiva de Auditoría",
        (
            ("r", "**Intervención N° [número]**"),
            ("c", "**AUDITORÍA MUNICIPAL**"),
            ("", "**Expediente N°** {expediente}"),
            ("", "**Originante:** {oficina}"),
            ("", "**Concepto:** {asunto}"),
            ("", "**Importe:** $ [importe] (Pesos: [importe en letras])"),
            ("", "**Imputación contable:** [forma de contratación y partida]"),
            ("", "**Preventiva N°** [número] **Presupuesto:** [año]"),
            ("", "**Proveedor y/o contribuyente:** [proveedores]"),
            ("", "**__Alcance de la tarea realizada:__**"),
            (
                "j",
                "He realizado el control interno de la presente documentación aplicando "
                "procedimientos de auditoría generalmente aceptados y verificando su adecuación a "
                "las disposiciones legales vigentes. Mi intervención se configura en carácter de: "
                "**Preventiva.**",
            ),
            ("", "**__Observaciones Previas al Dictamen:__**"),
            (
                "j",
                "a) Secretaría de Hacienda debe emitir el informe de factibilidad financiera "
                "correspondiente y ajuste a las pautas de contención del gasto público (Ley de "
                "Responsabilidad Fiscal).",
            ),
            ("j", "b) Podrá emitirse el Acto Administrativo – Decreto de Autorización del Gasto."),
            (
                "j",
                "**DICTAMEN:** en consideración a lo apuntado precedentemente, emito mi dictamen "
                "con "
                "la siguiente caracterización: **FAVORABLE, con las salvedades indicadas "
                "anteriormente.**",
            ),
        ),
    ),
    (
        "compra_dictamen",
        "Compra o contratación: dictamen de Asesoría Letrada",
        (
            ("r", "Expte. N° {expediente}"),
            ("r", "Ref. [compra o contratación]"),
            (
                "j",
                "Vistas las presentes actuaciones refrendadas por [funcionario que refrenda], por "
                "las "
                "que se solicita [qué se solicita] detallado a fs. [foja], que habiendo "
                "compulsado la "
                "documentación acompañada, presupuestos de fs. [fojas], ARCA a fs. [fojas], "
                "imputación preventiva a fs. [foja], a fs. [foja] Intervención del Sr. Auditor, la "
                "misma se encuentra conforme la normativa vigente de compra directa 3322/2022.",
            ),
            (
                "j",
                "En consecuencia, esta Asesoría Legal entiende que corresponde hacer lugar a lo "
                "solicitado, debiendo continuarse con el procedimiento administrativo pertinente "
                "para su aprobación y posterior pago, conforme la normativa vigente.",
            ),
        ),
    ),
    (
        "compra_decreto",
        "Compra o contratación: decreto que autoriza el gasto",
        (
            ("c", "**DECRETO N° [número] -D.E.-**"),
            ("", "**VISTO:** El Expediente N° {expediente};"),
            ("", "**CONSIDERANDO**"),
            (
                "j",
                "Que en las actuaciones mencionadas en el visto del presente expediente {oficina}, "
                "refrendado por [funcionario que refrenda], solicita [qué se solicita] detallado a "
                "fs. [foja].",
            ),
            ("j", "Que se cuenta con factibilidad presupuestaria y financiera."),
            (
                "j",
                "Que obra Intervención preventiva favorable de Auditoría Municipal N° [número].",
            ),
            ("j", "Que corresponde emitir el pertinente acto administrativo."),
            ("", "**Por ello**"),
            ("c", "**EL INTENDENTE MUNICIPAL DE RIVADAVIA**"),
            ("c", "**DECRETA**"),
            (
                "j",
                "**__ARTÍCULO 1°:__** Autorízase gasto a favor de **[proveedor]** por la suma de "
                "**PESOS [importe en letras] ($[importe])**, destinado a [destino] detallado a fs. "
                "[foja].",
            ),
            (
                "j",
                "**__ARTÍCULO 2°:__** Autorízase a Contaduría Municipal a afectar el presente "
                "gasto "
                "a la correspondiente partida del Presupuesto General Vigente.",
            ),
            (
                "j",
                "**__ARTÍCULO 3°:__** Autorízase a Tesorería Municipal a efectuar el pago "
                "cumpliendo "
                "los procedimientos administrativos de aplicación.",
            ),
            ("j", "**__ARTÍCULO 4°:__** Comuníquese, regístrese, cumplido archívese."),
        ),
    ),
    (
        "compra_hacienda_suministro",
        "Compra o contratación: Hacienda pasa a Suministro (remito) y Compras (factura)",
        (
            ("", "__Oficina de Suministro – Compras:__"),
            (
                "js",
                "Pasen las presentes actuaciones a __Oficina de Suministro__ a efectos de "
                "solicitar "
                "y/o constatar y conformar remito de recepción de artículos adquiridos.",
            ),
            (
                "js",
                "Efectuado esto, pase a __Oficina de Compras__ a efectos de solicitar Factura "
                "respectiva.",
            ),
        ),
    ),
    (
        "compra_suministro_compras",
        "Compra o contratación: Suministro pasa a Compras con el remito",
        (
            ("", "**Pase a Dirección de Compras**"),
            (
                "js",
                "Habiéndose adjuntado la documentación requerida a fs. [foja], se giran las "
                "presentes actuaciones a los efectos que corresponda.",
            ),
        ),
    ),
    (
        "compra_auditoria_concomitante",
        "Compra o contratación: intervención concomitante de Auditoría (pago)",
        (
            ("r", "**Intervención N° [número]**"),
            ("c", "**AUDITORÍA MUNICIPAL**"),
            ("", "**Expediente N°** {expediente}"),
            ("", "**Originante:** {oficina}"),
            ("", "**Concepto:** {asunto}"),
            ("", "**Importe:** $ [importe] (Pesos: [importe en letras])"),
            ("", "**Factura N°** [números] obrante a fs. [foja]"),
            ("", "**Imputación contable:** [partida]"),
            ("", "**Orden de Pago N°** [número]"),
            ("", "**Proveedor y/o contribuyente:** [proveedores]"),
            ("", "**__Alcance de la tarea realizada:__**"),
            (
                "j",
                "He realizado el control interno de la presente documentación aplicando "
                "procedimientos de auditoría generalmente aceptados y verificando su adecuación a "
                "las disposiciones legales vigentes. Mi intervención se configura en carácter de: "
                "**Concomitante.**",
            ),
            ("", "**__Observaciones Previas al Dictamen:__**"),
            ("j", "a) La orden de pago deberá ser suscripta por las autoridades competentes."),
            (
                "j",
                "b) Tesorería Municipal procederá a la realización del pago al beneficiario "
                "indicado en la orden de pago, mediante la utilización de los medios de pago "
                "habilitados, comprometiéndose a su rendición documentada dentro de las 48 hs. de "
                "efectuado el mismo.",
            ),
            (
                "j",
                "c) En caso de corresponder se deberán realizar las retenciones de Ingresos Brutos "
                "Provinciales e Impuesto a las Ganancias teniendo en cuenta los pagos acumulados "
                "en "
                "el mes.",
            ),
            (
                "j",
                "**DICTAMEN:** en consideración a lo apuntado precedentemente, emito mi dictamen "
                "con "
                "la siguiente caracterización: **FAVORABLE, con las salvedades indicadas "
                "anteriormente.**",
            ),
        ),
    ),
)

_ESTILO = {
    "c": "text-align: center",
    "j": "text-align: justify",
    "r": "text-align: right",
}


def _inline(texto: str) -> str:
    """**negrita** y __subrayado__ a HTML (el texto se escapa antes)."""
    salida = html.escape(texto, quote=False)
    salida = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", salida)
    return re.sub(r"__(.+?)__", r"<u>\1</u>", salida)


def _plano(texto: str) -> str:
    return texto.replace("**", "").replace("__", "")


def _texto_plano(parrafos: tuple[Parrafo, ...]) -> str:
    """Como el texto plano de las actuaciones: párrafos separados por una línea en blanco y los
    ítems de una lista, uno por línea con «• »."""
    salida = ""
    anterior_lista = False
    for opciones, texto in parrafos:
        lista = "l" in opciones
        linea = f"• {_plano(texto)}" if lista else _plano(texto)
        if salida:
            salida += "\n" if (lista and anterior_lista) else "\n\n"
        salida += linea
        anterior_lista = lista
    return salida


def _html(parrafos: tuple[Parrafo, ...]) -> str:
    partes = []
    en_lista = False
    for opciones, texto in parrafos:
        if ("l" in opciones) != en_lista:
            partes.append("<ul>" if not en_lista else "</ul>")
            en_lista = not en_lista
        estilos = [_ESTILO[o] for o in opciones if o in _ESTILO]
        extra = ""
        if "s" in opciones:
            estilos.append("text-indent: 2.5em")
            extra = ' data-sangria="1"'
        estilo = f' style="{"; ".join(estilos)}"' if estilos else ""
        parrafo = f"<p{estilo}{extra}>{_inline(texto)}</p>"
        partes.append(f"<li>{parrafo}</li>" if en_lista else parrafo)
    if en_lista:
        partes.append("</ul>")
    return "".join(partes)


def upgrade() -> None:
    op.add_column(
        "modelo_texto",
        sa.Column("uso", sa.String(10), nullable=False, server_default="sugerido"),
        schema=A,
    )
    op.add_column("modelo_texto", sa.Column("formato", sa.Text(), nullable=True), schema=A)
    op.create_check_constraint(
        "uso_valido", "modelo_texto", "uso IN ('sugerido', 'nota')", schema=A
    )
    op.create_check_constraint(
        "formato_largo", "modelo_texto", "length(formato) <= 40000", schema=A
    )
    ahora = datetime.now(UTC)
    tabla = sa.table(
        "modelo_texto",
        sa.column("clave", sa.String),
        sa.column("titulo", sa.String),
        sa.column("texto", sa.Text),
        sa.column("formato", sa.Text),
        sa.column("uso", sa.String),
        sa.column("actualizado_en", sa.DateTime(timezone=True)),
        sa.column("actualizado_por", sa.String),
        schema=A,
    )
    op.bulk_insert(
        tabla,
        [
            {
                "clave": clave,
                "titulo": titulo,
                "texto": _texto_plano(parrafos),
                "formato": _html(parrafos),
                "uso": "nota",
                "actualizado_en": ahora,
                "actualizado_por": ORIGEN,
            }
            for clave, titulo, parrafos in MODELOS
        ],
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT INSERT, DELETE ON {A}.modelo_texto TO {ROL_APP};
                GRANT UPDATE (titulo, formato) ON {A}.modelo_texto TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                REVOKE INSERT, DELETE ON {A}.modelo_texto FROM {ROL_APP};
                REVOKE UPDATE (titulo, formato) ON {A}.modelo_texto FROM {ROL_APP};
            END IF;
        END
        $$;
        """
    )
    op.execute(f"DELETE FROM {A}.modelo_texto WHERE uso = 'nota'")
    op.drop_constraint("formato_largo", "modelo_texto", schema=A, type_="check")
    op.drop_constraint("uso_valido", "modelo_texto", schema=A, type_="check")
    op.drop_column("modelo_texto", "formato", schema=A)
    op.drop_column("modelo_texto", "uso", schema=A)
