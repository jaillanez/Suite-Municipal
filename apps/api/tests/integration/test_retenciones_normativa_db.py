"""Las retenciones que carga la migración 0022 calculan lo que dicen sus normas."""

from __future__ import annotations

from decimal import Decimal

from municipal.modules.tesoreria.domain.reglas import BaseCalculo
from municipal.modules.tesoreria.domain.reglas_retencion import Modo, Regla, Tramo, calcular
from tests.integration.test_gasto_db import _sql

D = Decimal


def _regla(tipo: str, concepto: str, condicion: str) -> Regla:
    filas = _sql(
        [
            (
                "SELECT r.id, r.modo, r.alicuota, r.minimo_no_sujeto, r.minimo_retencion, r.tope, "
                "r.acumula, r.base_minima, r.umbral_mensual, r.base "
                "FROM tesoreria.retencion_regla r "
                "JOIN tesoreria.retencion_version v ON v.id = r.version_id "
                "JOIN tesoreria.tipo_retencion t ON t.id = v.tipo_id "
                "JOIN tesoreria.retencion_concepto cp ON cp.id = r.concepto_id "
                "JOIN tesoreria.retencion_condicion cd ON cd.id = r.condicion_id "
                "WHERE t.nombre = :t AND cp.nombre LIKE :cp AND cd.nombre LIKE :cd",
                {"t": tipo, "cp": concepto + "%", "cd": condicion + "%"},
            )
        ]
    )[0]
    assert len(filas) == 1, (tipo, concepto, condicion, filas)
    f = filas[0]
    tramos = _sql(
        [
            (
                "SELECT desde, hasta, fijo, porcentaje FROM tesoreria.retencion_tramo "
                "WHERE regla_id = :r ORDER BY desde",
                {"r": f[0]},
            )
        ]
    )[0]
    return Regla(
        modo=Modo(f[1]),
        alicuota=f[2],
        minimo_no_sujeto=f[3],
        minimo_retencion=f[4],
        tope=f[5],
        acumula=f[6],
        base_minima=f[7],
        umbral_mensual=f[8],
        base=BaseCalculo(f[9]),
        tramos=[Tramo(*t) for t in tramos],
    )


def _ret(regla: Regla, base: str, previo: str = "0", retenido: str = "0") -> Decimal:
    return calcular(
        regla, base=D(base), acumulado_previo=D(previo), retenido_previo=D(retenido)
    ).importe


IIBB = "Ingresos Brutos (DGR San Juan)"
GAN = "Ganancias (ARCA)"
SUSS = "SUSS (ARCA)"


def test_ingresos_brutos_san_juan() -> None:
    local = _regla(IIBB, "General", "Contribuyente local")
    assert local.base == BaseCalculo.SIN_IVA and not local.acumula
    assert _ret(local, "169999.99") == 0  # no llega a 1.700 UT
    assert _ret(local, "200000", previo="900000") == D("5000.00")  # 2,5 %, pago por pago
    assert _ret(_regla(IIBB, "General", "Convenio"), "200000") == D("2000.00")  # 1 %
    assert _ret(_regla(IIBB, "General", "Sin constancia"), "200000") == D("15000.00")  # triple
    assert _ret(_regla(IIBB, "Construcción", "Contribuyente local"), "200000") == D("3000.00")
    assert _ret(_regla(IIBB, "Medicamentos", "Contribuyente local"), "200000") == D("800.00")
    assert _regla(IIBB, "General", "Exento").modo == Modo.NO_RETIENE
    assert _regla(IIBB, "Excluido", "Convenio").modo == Modo.NO_RETIENE


def test_ganancias_rg_830() -> None:
    servicios = _regla(GAN, "Locaciones de obra", "Inscripto")
    # (100.000 − 67.170) × 2 % = 656,60
    assert _ret(servicios, "100000") == D("656.60")
    # Con lo pagado antes en el mes y lo ya retenido.
    assert _ret(servicios, "50000", previo="100000", retenido="656.60") == D("1000.00")
    # Por debajo del mínimo de retención de $ 240: nada.
    assert _ret(servicios, "70000") == 0
    assert _ret(_regla(GAN, "Locaciones de obra", "No inscripto: persona"), "10000") == D("2800.00")
    assert _ret(_regla(GAN, "Locaciones de obra", "No inscripto: otros"), "10000") == D("2500.00")
    bienes = _regla(GAN, "Enajenación de bienes muebles", "Inscripto")
    assert _ret(bienes, "224000") == 0 and _ret(bienes, "324000") == D("2000.00")
    # Honorarios: (300.000 − 160.000) = 140.000 → 3.550 + 9 % × 69.000 = 9.760
    assert _ret(_regla(GAN, "Profesiones liberales", "Inscripto"), "300000") == D("9760.00")
    assert _regla(GAN, "Enajenación", "Monotributista").modo == Modo.NO_RETIENE


def test_suss() -> None:
    assert _ret(_regla(SUSS, "Construcción: obras de ingeniería", "Empleador"), "1000000") == D(
        "12000.00"
    )
    assert _ret(_regla(SUSS, "Limpieza", "Empleador"), "100000") == D("6000.00")
    seguridad = _regla(SUSS, "Investigación y seguridad", "Empleador")
    assert _ret(seguridad, "50000", previo="20000") == 0  # el mes no supera $ 80.000
    assert _ret(seguridad, "50000", previo="40000") == D("3000.00")
    assert _regla(SUSS, "Limpieza", "Sin personal").modo == Modo.NO_RETIENE
