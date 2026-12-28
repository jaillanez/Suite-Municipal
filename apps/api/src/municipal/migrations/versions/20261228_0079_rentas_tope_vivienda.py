"""Rentas: el tope de las bonificaciones pasa a ser una opción, y los m² exentos de la vivienda.

- ``configuracion.aplica_tope``: si el descuento se corta en el tope del artículo 7 (40 %). Queda en
  «no», como lo definió el municipio el 2026-12-28.
- ``obra:vivienda_exenta``: metros exentos de la primera y única vivienda familiar (artículo 42).

Agrega el valor «80 m²» a las normas que ya tienen el de obra privada, para poder cambiarlo en
Rentas → Valores de la OTA, y corrige la nota de ese arancel.

Revision ID: 0079_rentas_tope_vivienda
Revises: 0078_baldio_mitad
Create Date: 2026-12-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0079_rentas_tope_vivienda"
down_revision: str | None = "0078_baldio_mitad"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "configuracion",
        sa.Column("aplica_tope", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema="rentas",
    )
    op.execute(
        "UPDATE rentas.concepto SET nota = "
        "'Se aplica solo si está activado en Rentas, Configuración.' WHERE codigo = 'bonif:tope'"
    )
    # En una base nueva ya lo trae el CSV que siembra la 0063.
    op.execute(
        """
        INSERT INTO rentas.concepto (codigo, grupo, nombre, tipo, multiplicadores, nota, orden)
        SELECT 'obra:vivienda_exenta', grupo,
               'Metros cuadrados exentos de la primera y única vivienda familiar', 'cantidad', '',
               'En una ampliación, lo ya construido se descuenta de estos metros.', orden
        FROM rentas.concepto WHERE codigo = 'obra:publica'
        ON CONFLICT (codigo) DO NOTHING
        """
    )
    op.execute(
        """
        INSERT INTO rentas.valor (norma_id, concepto_codigo, valor, articulo)
        SELECT norma_id, 'obra:vivienda_exenta', 80, '42'
        FROM rentas.valor WHERE concepto_codigo = 'obra:privada'
        ON CONFLICT (norma_id, concepto_codigo) DO NOTHING
        """
    )
    op.execute(
        """
        UPDATE rentas.concepto
        SET nota = 'La primera y única vivienda familiar no paga los primeros 80 m² (art. 42), '
                   'con la documentación acreditada ante Obras.'
        WHERE codigo = 'obra:privada'
        """
    )


def downgrade() -> None:
    op.drop_column("configuracion", "aplica_tope", schema="rentas")
    op.execute("UPDATE rentas.concepto SET nota = '' WHERE codigo = 'bonif:tope'")
    op.execute("DELETE FROM rentas.valor WHERE concepto_codigo = 'obra:vivienda_exenta'")
    op.execute("DELETE FROM rentas.concepto WHERE codigo = 'obra:vivienda_exenta'")
    op.execute(
        "UPDATE rentas.concepto SET nota = "
        "'Exenta la primera y única vivienda de hasta 80 m² (art. 42).' "
        "WHERE codigo = 'obra:privada'"
    )
