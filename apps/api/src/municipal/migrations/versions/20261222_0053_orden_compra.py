"""Gasto: orden de compra, entregas por renglón y compromisos por entrega.

- ``orden_compra`` (con sus renglones y, si es un servicio mensual, sus vencimientos): el papel que
  recibe cada proveedor, sale del decreto.
- ``remito``: pasa a ser una entrega de la orden, con lo recibido y lo rechazado de cada renglón.
  Puede haber varios por proveedor.
- ``factura``: cubre una o más entregas y guarda lo que factura de cada renglón.
- ``compromiso``: puede haber uno por entrega facturada; una factura está en uno solo.
- Recorrido «Compra»: si después del decreto sigue el remito, agrega una versión con el paso de la
  orden de compra en el medio. Los expedientes en trámite siguen con la suya.

Los remitos y las facturas vigentes ya cargados reciben su orden de compra por el total adjudicado,
marcada con esta migración.

Revision ID: 0053_orden_compra
Revises: 0052_compras_cotizacion
Create Date: 2026-12-22
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0053_orden_compra"
down_revision: str | None = "0052_compras_cotizacion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROL_APP = "municipal_app"
G = "gasto"
E = "expedientes"
UUID = postgresql.UUID(as_uuid=True)
TS = sa.DateTime(timezone=True)
IMPORTE = sa.Numeric(18, 2)
CANTIDAD = sa.Numeric(14, 3)
PRECIO = sa.Numeric(18, 4)
MARCA = "Migración 0053 (22/12/2026)"
POR_FILA = 4
CELDA_W, CELDA_H = 290, 190
TAMANO = {"inicio": (150, 68), "fin": (150, 68), "paso": (230, 104), "decision": (200, 136)}


def _fk(tabla: str, columna: str, destino: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [columna], [destino], name=op.f(f"fk_{tabla}_{columna}_{destino.split('.')[1]}")
    )


def _numeradores(*tipos: str) -> None:
    op.drop_constraint(op.f("ck_numerador_tipo"), "numerador", schema=G)
    lista = ", ".join(f"'{t}'" for t in tipos)
    op.create_check_constraint(
        op.f("ck_numerador_tipo"), "numerador", f"tipo IN ({lista})", schema=G
    )


def _ordenes_de_lo_cargado(con: sa.Connection) -> None:
    """Una orden por cada proveedor que ya tiene remito vigente, con todo lo adjudicado recibido."""
    filas = con.execute(
        sa.text(
            f"SELECT r.id AS remito, r.preventiva_id, r.proveedor_id, r.proveedor_nombre, r.fecha, "
            f"p.pedido_id FROM {G}.remito r JOIN {G}.preventiva p ON p.id = r.preventiva_id "
            "WHERE NOT r.anulado ORDER BY r.fecha, r.creado_en"
        )
    ).mappings()
    for r in list(filas):
        items = list(
            con.execute(
                sa.text(
                    "SELECT i.id, i.orden, i.descripcion, i.unidad, i.cantidad, "
                    "x.precio_unitario, round(i.cantidad * x.precio_unitario, 2) AS importe, "
                    "b.proveedor_cuit, b.plazo_entrega, b.forma_pago, q.lugar_entrega "
                    "FROM compras.pedido_item i "
                    "JOIN compras.pedido q ON q.id = i.pedido_id "
                    "JOIN compras.presupuesto b ON b.id = i.presupuesto_adjudicado_id "
                    "JOIN compras.precio x ON x.item_id = i.id AND x.presupuesto_id = b.id "
                    "WHERE i.pedido_id = :p AND b.proveedor_id = :v ORDER BY i.orden"
                ),
                {"p": r["pedido_id"], "v": r["proveedor_id"]},
            ).mappings()
        )
        if not items:
            continue
        anio = r["fecha"].year
        numero = con.execute(
            sa.text(
                f"INSERT INTO {G}.numerador (tipo, anio, ultimo) VALUES ('orden_compra', :a, 1) "
                "ON CONFLICT (tipo, anio) DO UPDATE SET ultimo = numerador.ultimo + 1 "
                "RETURNING ultimo"
            ),
            {"a": anio},
        ).scalar_one()
        id_orden = uuid.uuid4()
        con.execute(
            sa.text(
                f"INSERT INTO {G}.orden_compra (id, anio, numero, fecha, preventiva_id, "
                "proveedor_id, proveedor_nombre, proveedor_cuit, importe, modalidad, "
                "plazo_entrega, lugar_entrega, forma_pago, observaciones, anulada, "
                "motivo_anulacion, cerrada, motivo_cierre, creada_por, creada_en) VALUES (:id, :a, "
                ":n, :f, :prev, :prov, :nombre, :cuit, :importe, 'entrega', :plazo, :lugar, "
                ":pago, '', false, '', false, '', :marca, now())"
            ),
            {
                "id": id_orden,
                "a": anio,
                "n": numero,
                "f": r["fecha"],
                "prev": r["preventiva_id"],
                "prov": r["proveedor_id"],
                "nombre": r["proveedor_nombre"],
                "cuit": items[0]["proveedor_cuit"],
                "importe": sum(i["importe"] for i in items),
                "plazo": items[0]["plazo_entrega"],
                "lugar": items[0]["lugar_entrega"],
                "pago": items[0]["forma_pago"],
                "marca": MARCA,
            },
        )
        factura = con.execute(
            sa.text(
                f"UPDATE {G}.factura SET orden_compra_id = :o WHERE preventiva_id = :p "
                "AND proveedor_id = :v AND NOT anulada RETURNING id"
            ),
            {"o": id_orden, "p": r["preventiva_id"], "v": r["proveedor_id"]},
        ).scalar_one_or_none()
        con.execute(
            sa.text(f"UPDATE {G}.remito SET orden_compra_id = :o, factura_id = :f WHERE id = :r"),
            {"o": id_orden, "f": factura, "r": r["remito"]},
        )
        for i in items:
            linea = uuid.uuid4()
            datos = {
                "id": linea,
                "o": id_orden,
                "item": i["id"],
                "n": i["orden"],
                "d": i["descripcion"],
                "u": i["unidad"],
                "c": i["cantidad"],
                "pu": i["precio_unitario"],
                "imp": i["importe"],
                "r": r["remito"],
                "f": factura,
            }
            con.execute(
                sa.text(
                    f"INSERT INTO {G}.orden_compra_linea (id, orden_id, item_id, orden, "
                    "descripcion, unidad, cantidad, precio_unitario, importe) "
                    "VALUES (:id, :o, :item, :n, :d, :u, :c, :pu, :imp)"
                ),
                datos,
            )
            con.execute(
                sa.text(
                    f"INSERT INTO {G}.remito_linea (remito_id, linea_id, cantidad, rechazada, "
                    "motivo_rechazo) VALUES (:r, :id, :c, 0, '')"
                ),
                datos,
            )
            if factura is not None:
                con.execute(
                    sa.text(
                        f"INSERT INTO {G}.factura_linea (factura_id, linea_id, cantidad, "
                        "precio_unitario, importe) VALUES (:f, :id, :c, :pu, :imp)"
                    ),
                    datos,
                )


def _paso_en_el_recorrido(con: sa.Connection) -> None:
    """Versión nueva de «Compra» con la orden de compra entre el decreto y el remito."""
    flujo = con.execute(
        sa.text(
            f"SELECT id, version FROM {E}.flujo WHERE tipo_codigo = 'COMPRA' "
            "ORDER BY version DESC LIMIT 1"
        )
    ).first()
    if flujo is None:
        return
    pasos = {
        p["orden"]: dict(p)
        for p in con.execute(
            sa.text(
                "SELECT orden, oficina_codigo, tarea, requisitos, plazo_dias, clase, pos_x, pos_y "
                f"FROM {E}.flujo_paso WHERE flujo_id = :f"
            ),
            {"f": flujo.id},
        ).mappings()
    }
    flechas = [
        (d, h, t)
        for d, h, t in con.execute(
            sa.text(f"SELECT desde, hacia, etiqueta FROM {E}.flujo_flecha WHERE flujo_id = :f"),
            {"f": flujo.id},
        ).tuples()
    ]

    def pide(orden: int, requisito: str) -> bool:
        return any(r.get("requisito") == requisito for r in pasos[orden]["requisitos"])

    corte = next((x for x in flechas if pide(x[0], "decreto") and pide(x[1], "remito")), None)
    if corte is None:  # Mesa de Entradas lo cambió: lo agrega desde el editor si lo quiere.
        return
    oficina = con.execute(sa.text("SELECT oficina_compras FROM compras.configuracion")).scalar()
    if oficina is None:
        return
    nuevo = max(pasos) + 1
    pasos[nuevo] = {
        "orden": nuevo,
        "oficina_codigo": oficina,
        "tarea": "Orden de compra",
        "requisitos": [{"requisito": "orden_compra"}],
        "plazo_dias": None,
        "clase": "paso",
        "pos_x": None,
        "pos_y": None,
    }
    flechas.remove(corte)
    flechas += [(corte[0], nuevo, corte[2]), (nuevo, corte[1], "")]
    # Se vuelven a acomodar de a cuatro por fila, en orden de lectura.
    orden: list[int] = []
    frente = [o for o, p in pasos.items() if p["clase"] == "inicio"]
    while frente:
        siguiente: list[int] = []
        for o in frente:
            if o not in orden:
                orden.append(o)
                siguiente += sorted(h for d, h, _ in flechas if d == o)
        frente = siguiente
    orden += [o for o in sorted(pasos) if o not in orden]
    for i, o in enumerate(orden):
        w, h = TAMANO.get(pasos[o]["clase"], TAMANO["paso"])
        pasos[o]["pos_x"] = (i % POR_FILA) * CELDA_W + (TAMANO["paso"][0] - w) // 2
        pasos[o]["pos_y"] = (i // POR_FILA) * CELDA_H + (TAMANO["decision"][1] - h) // 2
    id_nuevo = uuid.uuid4()
    con.execute(
        sa.text(
            f"INSERT INTO {E}.flujo (id, tipo_codigo, version, creado_en, creado_por) "
            "VALUES (:id, 'COMPRA', :v, now(), :m)"
        ),
        {"id": id_nuevo, "v": flujo.version + 1, "m": MARCA},
    )
    for p in pasos.values():
        con.execute(
            sa.text(
                f"INSERT INTO {E}.flujo_paso (flujo_id, orden, oficina_codigo, tarea, requisitos, "
                "plazo_dias, clase, pos_x, pos_y) VALUES (:f, :orden, :oficina_codigo, :tarea, "
                "CAST(:req AS jsonb), :plazo_dias, :clase, :pos_x, :pos_y)"
            ),
            {**p, "f": id_nuevo, "req": json.dumps(p["requisitos"], ensure_ascii=False)},
        )
    for d, h, t in flechas:
        con.execute(
            sa.text(
                f"INSERT INTO {E}.flujo_flecha (flujo_id, desde, hacia, etiqueta) "
                "VALUES (:f, :d, :h, :t)"
            ),
            {"f": id_nuevo, "d": d, "h": h, "t": t},
        )


def upgrade() -> None:
    _numeradores("preventiva", "intervencion", "compromiso", "orden_compra")

    op.create_table(
        "orden_compra",
        sa.Column("id", UUID, nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("preventiva_id", UUID, nullable=False),
        sa.Column("proveedor_id", UUID, nullable=False),
        sa.Column("proveedor_nombre", sa.String(200), nullable=False),
        sa.Column("proveedor_cuit", sa.String(11), nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.Column("modalidad", sa.String(10), nullable=False),
        sa.Column("plazo_entrega", sa.String(200), nullable=False),
        sa.Column("lugar_entrega", sa.String(200), nullable=False),
        sa.Column("forma_pago", sa.String(200), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=False),
        sa.Column("anulada", sa.Boolean(), nullable=False),
        sa.Column("motivo_anulacion", sa.Text(), nullable=False),
        sa.Column("anulada_por", sa.String(120), nullable=True),
        sa.Column("anulada_en", TS, nullable=True),
        sa.Column("cerrada", sa.Boolean(), nullable=False),
        sa.Column("motivo_cierre", sa.Text(), nullable=False),
        sa.Column("cerrada_por", sa.String(120), nullable=True),
        sa.Column("cerrada_en", TS, nullable=True),
        sa.Column("creada_por", sa.String(120), nullable=False),
        sa.Column("creada_en", TS, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orden_compra")),
        sa.UniqueConstraint("anio", "numero", name=op.f("uq_orden_compra_numero")),
        _fk("orden_compra", "preventiva_id", f"{G}.preventiva.id"),
        _fk("orden_compra", "proveedor_id", "proveedores.proveedor.id"),
        sa.CheckConstraint("numero > 0", name=op.f("ck_orden_compra_numero_positivo")),
        sa.CheckConstraint("importe > 0", name=op.f("ck_orden_compra_importe_positivo")),
        sa.CheckConstraint(
            "modalidad IN ('entrega', 'mensual')", name=op.f("ck_orden_compra_modalidad")
        ),
        schema=G,
    )
    op.create_index(
        "uq_orden_compra_vigente_por_proveedor",
        "orden_compra",
        ["preventiva_id", "proveedor_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulada"),
    )
    op.create_table(
        "orden_compra_linea",
        sa.Column("id", UUID, nullable=False),
        sa.Column("orden_id", UUID, nullable=False),
        sa.Column("item_id", UUID, nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("descripcion", sa.String(300), nullable=False),
        sa.Column("unidad", sa.String(40), nullable=False),
        sa.Column("cantidad", CANTIDAD, nullable=False),
        sa.Column("precio_unitario", PRECIO, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orden_compra_linea")),
        sa.UniqueConstraint("orden_id", "item_id", name=op.f("uq_orden_compra_linea_item")),
        _fk("orden_compra_linea", "orden_id", f"{G}.orden_compra.id"),
        _fk("orden_compra_linea", "item_id", "compras.pedido_item.id"),
        sa.CheckConstraint("cantidad > 0", name=op.f("ck_orden_compra_linea_cantidad")),
        schema=G,
    )
    op.create_table(
        "orden_compra_vencimiento",
        sa.Column("id", UUID, nullable=False),
        sa.Column("orden_id", UUID, nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orden_compra_vencimiento")),
        sa.UniqueConstraint("orden_id", "numero", name=op.f("uq_orden_compra_vencimiento_numero")),
        _fk("orden_compra_vencimiento", "orden_id", f"{G}.orden_compra.id"),
        schema=G,
    )

    op.add_column("factura", sa.Column("orden_compra_id", UUID, nullable=True), schema=G)
    op.create_foreign_key(
        op.f("fk_factura_orden_compra_id_orden_compra"),
        "factura",
        "orden_compra",
        ["orden_compra_id"],
        ["id"],
        source_schema=G,
        referent_schema=G,
    )
    for columna, destino in (
        ("orden_compra_id", "orden_compra"),
        ("vencimiento_id", "orden_compra_vencimiento"),
        ("factura_id", "factura"),
    ):
        op.add_column("remito", sa.Column(columna, UUID, nullable=True), schema=G)
        op.create_foreign_key(
            op.f(f"fk_remito_{columna}_{destino}"),
            "remito",
            destino,
            [columna],
            ["id"],
            source_schema=G,
            referent_schema=G,
        )
    op.drop_index("uq_remito_vigente_por_proveedor", table_name="remito", schema=G)
    op.create_index(
        "uq_remito_vigente_numero",
        "remito",
        ["preventiva_id", "proveedor_id", "numero"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulado"),
    )
    op.create_index(
        "uq_remito_vigente_por_vencimiento",
        "remito",
        ["vencimiento_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulado"),
    )
    op.drop_index("uq_factura_vigente_por_proveedor", table_name="factura", schema=G)
    op.create_index("ix_factura_preventiva_id", "factura", ["preventiva_id"], schema=G)
    op.create_table(
        "remito_linea",
        sa.Column("remito_id", UUID, nullable=False),
        sa.Column("linea_id", UUID, nullable=False),
        sa.Column("cantidad", CANTIDAD, nullable=False),
        sa.Column("rechazada", CANTIDAD, nullable=False),
        sa.Column("motivo_rechazo", sa.String(500), nullable=False),
        sa.PrimaryKeyConstraint("remito_id", "linea_id", name=op.f("pk_remito_linea")),
        _fk("remito_linea", "remito_id", f"{G}.remito.id"),
        _fk("remito_linea", "linea_id", f"{G}.orden_compra_linea.id"),
        sa.CheckConstraint(
            "cantidad >= 0 AND rechazada >= 0 AND cantidad + rechazada > 0",
            name=op.f("ck_remito_linea_cantidades"),
        ),
        schema=G,
    )
    op.create_table(
        "factura_linea",
        sa.Column("factura_id", UUID, nullable=False),
        sa.Column("linea_id", UUID, nullable=False),
        sa.Column("cantidad", CANTIDAD, nullable=False),
        sa.Column("precio_unitario", PRECIO, nullable=False),
        sa.Column("importe", IMPORTE, nullable=False),
        sa.PrimaryKeyConstraint("factura_id", "linea_id", name=op.f("pk_factura_linea")),
        _fk("factura_linea", "factura_id", f"{G}.factura.id"),
        _fk("factura_linea", "linea_id", f"{G}.orden_compra_linea.id"),
        sa.CheckConstraint("cantidad > 0", name=op.f("ck_factura_linea_cantidad")),
        schema=G,
    )

    op.drop_constraint(op.f("uq_compromiso_preventiva_id"), "compromiso", schema=G)
    op.create_index("ix_compromiso_preventiva_id", "compromiso", ["preventiva_id"], schema=G)
    op.create_unique_constraint(
        op.f("uq_compromiso_linea_factura_id"), "compromiso_linea", ["factura_id"], schema=G
    )

    con = op.get_bind()
    _ordenes_de_lo_cargado(con)
    _paso_en_el_recorrido(con)

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROL_APP}') THEN
                GRANT SELECT, INSERT, UPDATE ON {G}.orden_compra TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.orden_compra_linea TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.orden_compra_vencimiento TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.remito_linea TO {ROL_APP};
                GRANT SELECT, INSERT ON {G}.factura_linea TO {ROL_APP};
            END IF;
        END
        $$
        """
    )


def downgrade() -> None:
    # Vuelve a un remito, una factura y un compromiso por proveedor: si ya hay entregas en partes,
    # los índices únicos de antes no se pueden crear y la vuelta atrás se detiene sin tocar nada.
    op.drop_constraint(op.f("uq_compromiso_linea_factura_id"), "compromiso_linea", schema=G)
    op.drop_index("ix_compromiso_preventiva_id", table_name="compromiso", schema=G)
    op.create_unique_constraint(
        op.f("uq_compromiso_preventiva_id"), "compromiso", ["preventiva_id"], schema=G
    )
    op.drop_table("factura_linea", schema=G)
    op.drop_table("remito_linea", schema=G)
    op.drop_index("ix_factura_preventiva_id", table_name="factura", schema=G)
    op.create_index(
        "uq_factura_vigente_por_proveedor",
        "factura",
        ["preventiva_id", "proveedor_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulada"),
    )
    op.drop_index("uq_remito_vigente_por_vencimiento", table_name="remito", schema=G)
    op.drop_index("uq_remito_vigente_numero", table_name="remito", schema=G)
    op.create_index(
        "uq_remito_vigente_por_proveedor",
        "remito",
        ["preventiva_id", "proveedor_id"],
        unique=True,
        schema=G,
        postgresql_where=sa.text("NOT anulado"),
    )
    for columna in ("factura_id", "vencimiento_id", "orden_compra_id"):
        op.drop_column("remito", columna, schema=G)
    op.drop_column("factura", "orden_compra_id", schema=G)
    op.drop_table("orden_compra_vencimiento", schema=G)
    op.drop_table("orden_compra_linea", schema=G)
    op.drop_table("orden_compra", schema=G)
    op.execute(f"DELETE FROM {G}.numerador WHERE tipo = 'orden_compra'")
    _numeradores("preventiva", "intervencion", "compromiso")

    # El recorrido vuelve a la versión anterior solo si nadie usa la nueva.
    nuevo = (
        f"SELECT f.id FROM {E}.flujo f WHERE f.tipo_codigo = 'COMPRA' AND f.creado_por = '{MARCA}' "
        f"AND NOT EXISTS (SELECT 1 FROM {E}.expediente x WHERE x.flujo_id = f.id)"
    )
    op.execute(f"DELETE FROM {E}.flujo_flecha WHERE flujo_id IN ({nuevo})")
    op.execute(f"DELETE FROM {E}.flujo_paso WHERE flujo_id IN ({nuevo})")
    op.execute(f"DELETE FROM {E}.flujo WHERE id IN ({nuevo})")
    # Si algún expediente la usa, el paso queda sin el requisito que ya no existe.
    op.execute(
        f"UPDATE {E}.flujo_paso SET requisitos = CAST('[]' AS jsonb) "
        'WHERE requisitos = CAST(\'[{"requisito": "orden_compra"}]\' AS jsonb)'
    )
