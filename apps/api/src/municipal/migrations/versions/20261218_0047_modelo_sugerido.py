"""Modelo de nota sugerido solo: cuándo corresponde cada modelo.

Pedido de Jorgeilla del 18/12/2026: al escribir una nota, el sistema tiene que poner enseguida el
modelo que corresponde (nota de inicio, tipo de trámite, oficina) y dejar cambiarlo o buscar otro.
Cada modelo de nota guarda cuándo se sugiere: si es la nota que inicia el expediente, el tipo de
trámite, la oficina que lo escribe y palabras del asunto. Se configuran en Configuración.

Los datos de los 24 modelos salen de los expedientes de los que se sacaron (4121-T-2026 y
8192-D-2026). «Rentas», «Inspectores» y «Área Social» no son oficinas del sistema: esos modelos
quedan sin oficina.

Revision ID: 0047_modelo_sugerido
Revises: 0046_membrete_logos
Create Date: 2026-12-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047_modelo_sugerido"
down_revision: str | None = "0046_membrete_logos"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

A = "asistente"
ROL_APP = "municipal_app"

EXIM = "eximición, exención, eximir, tasas, discapacidad"
COMPRA = "compra, contratación, adquisición, servicio, insumos, provisión"

# clave: (inicio, tipo de trámite, oficina, palabras del asunto)
DATOS: dict[str, tuple[bool, str | None, str | None, str | None]] = {
    "exim_pedido": (True, None, None, EXIM),
    "exim_pase_inspectores": (False, None, None, EXIM + ", inspección"),
    "exim_informe_inspectores": (False, None, None, EXIM + ", inspección"),
    "exim_pedido_social": (False, None, None, EXIM + ", socioeconómico"),
    "exim_eleva_informe_social": (False, None, None, EXIM + ", socioeconómico"),
    "pase_cumplido": (False, None, None, EXIM),
    "exim_pase_asesoria": (False, None, None, EXIM),
    "exim_dictamen": (False, None, "LEG", EXIM),
    "exim_informe_auditoria": (False, None, "AUD", EXIM),
    "exim_decreto": (False, None, "INT", EXIM),
    "eleva_concejo": (False, None, "INT", "ratificar, concejo, ordenanza"),
    "pase_despacho": (False, None, "INT", "despacho, ordenanza"),
    "decreto_promulga": (False, None, "INT", "ordenanza, promulgar, promulga"),
    "constancia_desglose": (False, None, None, "desglose, folios"),
    "compra_nota_pedido": (True, "COMPRA", None, COMPRA),
    "compra_intendencia_hacienda": (False, "COMPRA", "INT", COMPRA),
    "compra_hacienda_compras": (False, "COMPRA", "SHAC", COMPRA + ", presupuestos"),
    "compra_hacienda_imputacion": (False, "COMPRA", "SHAC", COMPRA + ", imputación"),
    "compra_auditoria_preventiva": (False, "COMPRA", "AUD", COMPRA + ", preventiva"),
    "compra_dictamen": (False, "COMPRA", "LEG", COMPRA),
    "compra_decreto": (False, "COMPRA", "INT", COMPRA),
    "compra_hacienda_suministro": (False, "COMPRA", "SHAC", COMPRA + ", remito, factura"),
    "compra_suministro_compras": (False, "COMPRA", "SUM", COMPRA + ", remito"),
    "compra_auditoria_concomitante": (False, "COMPRA", "AUD", COMPRA + ", pago, concomitante"),
}


def upgrade() -> None:
    op.add_column(
        "modelo_texto",
        sa.Column("inicio", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=A,
    )
    op.add_column("modelo_texto", sa.Column("tipo_codigo", sa.String(20)), schema=A)
    op.add_column("modelo_texto", sa.Column("oficina_codigo", sa.String(10)), schema=A)
    op.add_column("modelo_texto", sa.Column("palabras", sa.String(300)), schema=A)
    tabla = sa.table(
        "modelo_texto",
        sa.column("clave", sa.String),
        sa.column("inicio", sa.Boolean),
        sa.column("tipo_codigo", sa.String),
        sa.column("oficina_codigo", sa.String),
        sa.column("palabras", sa.String),
        schema=A,
    )
    for clave, (inicio, tipo, oficina, palabras) in DATOS.items():
        op.execute(
            tabla.update()
            .where(tabla.c.clave == clave)
            .values(inicio=inicio, tipo_codigo=tipo, oficina_codigo=oficina, palabras=palabras)
        )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT UPDATE (inicio, tipo_codigo, oficina_codigo, palabras)
                    ON {A}.modelo_texto TO {ROL_APP};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for columna in ("palabras", "oficina_codigo", "tipo_codigo", "inicio"):
        op.drop_column("modelo_texto", columna, schema=A)
