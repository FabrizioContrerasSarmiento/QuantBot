"""Add independent edge experiments and immutable OHLCV snapshots.

Revision ID: 20261012_0008
Revises: 20261012_0007
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261012_0008"
down_revision: str | None = "20261012_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "edge_experiments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("strategy_id", sa.String(64), nullable=False),
        sa.Column("config", sa.JSON, nullable=False),
        sa.Column("config_hash", sa.String(64), nullable=False),
        sa.Column("dataset_hash", sa.String(64), nullable=True),
        sa.Column("candle_snapshot", sa.JSON, nullable=True),
        sa.Column("code_version", sa.String(64), nullable=False),
        sa.Column("code_provenance", sa.String(24), nullable=False),
        sa.Column("result", sa.JSON, nullable=True),
        sa.Column("error", sa.String(1000), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_edge_experiments_created", "edge_experiments", ["created_at"])
    op.create_index(
        "ix_edge_experiments_dataset", "edge_experiments", ["strategy_id", "dataset_hash"]
    )


def downgrade() -> None:
    op.drop_index("ix_edge_experiments_dataset", table_name="edge_experiments")
    op.drop_index("ix_edge_experiments_created", table_name="edge_experiments")
    op.drop_table("edge_experiments")
