"""Established brands per market, and what each sells a day. Existing worlds keep their unnamed incumbents.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "brands",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("world_id", sa.BigInteger(), nullable=False),
        sa.Column("market_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("price_factor", sa.Double(), nullable=False),
        sa.Column("popularity", sa.Double(), nullable=False),
        sa.ForeignKeyConstraint(["market_id"], ["markets.id"], name=op.f("fk_brands_market_id_markets")),
        sa.ForeignKeyConstraint(["world_id"], ["worlds.id"], name=op.f("fk_brands_world_id_worlds")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brands")),
        sa.UniqueConstraint("market_id", "name", name=op.f("uq_brands_market_id_name")),
    )
    op.create_table(
        "brand_days",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("world_id", sa.BigInteger(), nullable=False),
        sa.Column("brand_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.BigInteger(), nullable=False),
        sa.Column("units_sold", sa.BigInteger(), nullable=False),
        sa.Column("revenue", sa.Numeric(precision=20, scale=2), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["brands.id"], name=op.f("fk_brand_days_brand_id_brands")),
        sa.ForeignKeyConstraint(["world_id"], ["worlds.id"], name=op.f("fk_brand_days_world_id_worlds")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_brand_days")),
        sa.UniqueConstraint("brand_id", "day", name=op.f("uq_brand_days_brand_id_day")),
    )
    op.create_index(op.f("ix_brands_market_id"), "brands", ["market_id"])
    op.create_index(op.f("ix_brands_world_id"), "brands", ["world_id"])
    op.create_index(op.f("ix_brand_days_brand_id"), "brand_days", ["brand_id"])
    op.create_index(op.f("ix_brand_days_world_id"), "brand_days", ["world_id"])


def downgrade() -> None:
    op.drop_table("brand_days")
    op.drop_table("brands")
