"""Add persisted strategy signals.

Revision ID: 20260103_0003
Revises: 20260102_0002
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260103_0003"
down_revision: str | None = "20260102_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "strategy_signals",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("strategy_id", sa.String(length=64), nullable=False),
        sa.Column("strategy_name", sa.String(length=120), nullable=False),
        sa.Column("strategy_config", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("exchange", sa.String(length=32), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("interval", sa.String(length=8), nullable=False),
        sa.Column("candle_open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("action", sa.String(length=4), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "strategy_id",
            "config_hash",
            "exchange",
            "symbol",
            "interval",
            "candle_open_time",
            name="uq_strategy_signals_evaluation",
        ),
    )
    op.create_index(
        "ix_strategy_signals_query",
        "strategy_signals",
        ["strategy_id", "symbol", "interval", "candle_open_time"],
    )


def downgrade() -> None:
    op.drop_index("ix_strategy_signals_query", table_name="strategy_signals")
    op.drop_table("strategy_signals")
