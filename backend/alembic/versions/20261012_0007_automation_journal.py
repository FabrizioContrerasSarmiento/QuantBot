"""Add append-only automation journal without enabling a trading worker.

Revision ID: 20261012_0007
Revises: 20261011_0006
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261012_0007"
down_revision: str | None = "20261011_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "automation_events",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("signal_id", sa.Integer, sa.ForeignKey("strategy_signals.id"), nullable=True),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_automation_events_created", "automation_events", ["created_at"])
    op.create_index("ix_automation_events_signal", "automation_events", ["signal_id"])


def downgrade() -> None:
    op.drop_index("ix_automation_events_signal", table_name="automation_events")
    op.drop_index("ix_automation_events_created", table_name="automation_events")
    op.drop_table("automation_events")
