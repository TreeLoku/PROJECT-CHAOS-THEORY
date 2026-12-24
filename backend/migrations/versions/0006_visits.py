"""Visits: where a CEO goes and what came of it. Premises remember who left. Running worlds simply start visiting.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("last_company_id", sa.BigInteger(), nullable=True))
    op.add_column("properties", sa.Column("vacated_day", sa.BigInteger(), nullable=True))
    op.create_foreign_key(op.f("fk_properties_last_company_id_companies"), "properties", "companies", ["last_company_id"], ["id"])
    op.create_table(
        "visits",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("world_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.BigInteger(), nullable=False),
        sa.Column("company_id", sa.BigInteger(), nullable=False),
        sa.Column("ceo_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=120), nullable=False),
        sa.Column("property_id", sa.BigInteger(), nullable=True),
        sa.Column("supplier_id", sa.BigInteger(), nullable=True),
        sa.Column("region_id", sa.BigInteger(), nullable=True),
        sa.Column("institution", sa.String(), nullable=True),
        sa.Column("start_tick", sa.BigInteger(), nullable=False),
        sa.Column("end_tick", sa.BigInteger(), nullable=False),
        sa.Column("other_company_id", sa.BigInteger(), nullable=True),
        sa.Column("decision_action_id", sa.BigInteger(), nullable=True),
        sa.Column("proposal_id", sa.BigInteger(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=120), nullable=False),
        sa.Column("result", sa.String(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=True),
        sa.CheckConstraint("status in ('planned','under_way','completed','cancelled')", name=op.f("ck_visits_status")),
        sa.CheckConstraint("num_nonnulls(property_id, supplier_id, region_id, institution) = 1", name=op.f("ck_visits_one_target")),
        sa.CheckConstraint("end_tick > start_tick", name=op.f("ck_visits_duration")),
        sa.ForeignKeyConstraint(["world_id"], ["worlds.id"], name=op.f("fk_visits_world_id_worlds")),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name=op.f("fk_visits_company_id_companies")),
        sa.ForeignKeyConstraint(["ceo_id"], ["ceos.id"], name=op.f("fk_visits_ceo_id_ceos")),
        sa.ForeignKeyConstraint(["property_id"], ["properties.id"], name=op.f("fk_visits_property_id_properties")),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], name=op.f("fk_visits_supplier_id_suppliers")),
        sa.ForeignKeyConstraint(["region_id"], ["regions.id"], name=op.f("fk_visits_region_id_regions")),
        sa.ForeignKeyConstraint(["other_company_id"], ["companies.id"], name=op.f("fk_visits_other_company_id_companies")),
        sa.ForeignKeyConstraint(["decision_action_id"], ["decision_actions.id"], name=op.f("fk_visits_decision_action_id_decision_actions")),
        sa.ForeignKeyConstraint(["proposal_id"], ["proposals.id"], name=op.f("fk_visits_proposal_id_proposals")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visits")),
    )
    op.create_index("ix_visits_world_day", "visits", ["world_id", "day"])
    op.create_index("ix_visits_company_day", "visits", ["company_id", "day"])
    op.create_index(op.f("ix_visits_other_company_id"), "visits", ["other_company_id"])
    op.create_index(op.f("ix_visits_decision_action_id"), "visits", ["decision_action_id"])


def downgrade() -> None:
    op.drop_table("visits")
    op.drop_constraint(op.f("fk_properties_last_company_id_companies"), "properties", type_="foreignkey")
    op.drop_column("properties", "vacated_day")
    op.drop_column("properties", "last_company_id")
