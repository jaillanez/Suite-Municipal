"""Tipos de columna comunes."""

from __future__ import annotations

from sqlalchemy import Numeric

# Importe en pesos: NUMERIC(18, 2), leído como Decimal (nunca float).
Importe = Numeric(18, 2, asdecimal=True)
