"""Where each decision came from, and what each AI call really used.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_decisions", sa.Column("source", sa.String(length=120), nullable=False, server_default="mock"))
    op.execute(
        "update agent_decisions set source = case when used_fallback then 'fallback' when provider = 'mock' then 'mock' else 'ai' end"
    )
    op.alter_column("agent_decisions", "source", server_default=None)
    op.create_check_constraint(op.f("ck_agent_decisions_source"), "agent_decisions", "source in ('ai','mock','cached','fallback')")
    for name in ("cache_read_tokens", "cache_write_tokens"):
        op.add_column("ai_calls", sa.Column(name, sa.BigInteger(), nullable=False, server_default="0"))
        op.alter_column("ai_calls", name, server_default=None)
    op.add_column("ai_calls", sa.Column("usage_estimated", sa.Boolean(), nullable=False, server_default=sa.false()))
    # Until now a call whose answer never arrived was booked at its worst case without saying so.
    op.execute("update ai_calls set usage_estimated = true where not ok and input_tokens > 0 and (error like 'timed out%' or error like 'no connection%')")
    op.alter_column("ai_calls", "usage_estimated", server_default=None)


def downgrade() -> None:
    op.drop_column("ai_calls", "usage_estimated")
    op.drop_column("ai_calls", "cache_write_tokens")
    op.drop_column("ai_calls", "cache_read_tokens")
    op.drop_constraint(op.f("ck_agent_decisions_source"), "agent_decisions")
    op.drop_column("agent_decisions", "source")
