"""Disclose code provenance, complete dataset period and snapshot availability.

Revision ID: 20261011_0006
Revises: 20261010_0005
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261011_0006"
down_revision: str | None = "20261010_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "strategy_signal_revisions",
        sa.Column("reason", sa.String(32), server_default="reevaluation", nullable=False),
    )
    op.add_column(
        "backtest_runs",
        sa.Column("code_provenance", sa.String(24), server_default="unknown", nullable=False),
    )
    op.add_column("backtest_runs", sa.Column("dataset_full_start", sa.DateTime(timezone=True)))
    op.add_column("backtest_runs", sa.Column("testing_start", sa.DateTime(timezone=True)))
    op.add_column(
        "backtest_runs",
        sa.Column("snapshot_status", sa.String(24), server_default="unavailable", nullable=False),
    )
    # Phase 4.1 completed runs have immutable snapshots, but earlier runs do not.
    op.execute(
        "UPDATE backtest_runs SET snapshot_status = 'available', "
        "dataset_full_start = (SELECT MIN(open_time) FROM backtest_candles "
        "WHERE backtest_id = backtest_runs.id) "
        "WHERE EXISTS (SELECT 1 FROM backtest_candles WHERE backtest_id = backtest_runs.id)"
    )
    op.execute(
        "UPDATE backtest_runs SET testing_start = dataset_start "
        "WHERE snapshot_status = 'available' AND config->>'split_mode' = '70_30'"
    )


def downgrade() -> None:
    op.drop_column("strategy_signal_revisions", "reason")
    op.drop_column("backtest_runs", "snapshot_status")
    op.drop_column("backtest_runs", "testing_start")
    op.drop_column("backtest_runs", "dataset_full_start")
    op.drop_column("backtest_runs", "code_provenance")
