"""CEOs have an inner life: needs, mood, feelings, a goal and a private life. An empty one fills itself on the next night.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("mind", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.alter_column("agents", "mind", server_default=None)


def downgrade() -> None:
    op.drop_column("agents", "mind")
