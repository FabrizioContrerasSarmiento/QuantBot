"""Preserve backtest inputs/segments and signal revision history.

Revision ID: 20261010_0005
Revises: 20260104_0004
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261010_0005"
down_revision: str | None = "20260104_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "backtest_runs",
        "strategy_code_version",
        existing_type=sa.String(length=32),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
    for table in ("backtest_orders", "backtest_fills", "backtest_equity_points"):
        op.add_column(
            table, sa.Column("segment", sa.String(length=8), server_default="full", nullable=False)
        )

    runs = sa.table("backtest_runs", sa.column("id", sa.String), sa.column("config", sa.JSON))
    old_split_ids = (
        op.get_bind()
        .execute(sa.select(runs.c.id).where(runs.c.config["split_mode"].as_string() == "70_30"))
        .scalars()
        .all()
    )
    if old_split_ids:
        for table in ("backtest_orders", "backtest_fills", "backtest_equity_points"):
            rows = sa.table(
                table, sa.column("backtest_id", sa.String), sa.column("segment", sa.String)
            )
            op.execute(
                sa.update(rows)
                .where(rows.c.backtest_id.in_(old_split_ids))
                .values(segment="testing")
            )

    op.create_unique_constraint(
        "uq_backtest_order_run_id", "backtest_orders", ["backtest_id", "id"]
    )
    op.create_foreign_key(
        "fk_backtest_fill_order_same_run",
        "backtest_fills",
        "backtest_orders",
        ["backtest_id", "order_id"],
        ["backtest_id", "id"],
        ondelete="CASCADE",
    )

    op.create_table(
        "backtest_candles",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "backtest_id",
            sa.String(36),
            sa.ForeignKey("backtest_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("exchange", sa.String(32), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("interval", sa.String(8), nullable=False),
        sa.Column("open_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("close_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Numeric(28, 10), nullable=False),
        sa.Column("high", sa.Numeric(28, 10), nullable=False),
        sa.Column("low", sa.Numeric(28, 10), nullable=False),
        sa.Column("close", sa.Numeric(28, 10), nullable=False),
        sa.Column("volume", sa.Numeric(28, 10), nullable=False),
        sa.Column("is_closed", sa.Boolean, nullable=False),
        sa.UniqueConstraint("backtest_id", "sequence", name="uq_backtest_candle_sequence"),
    )

    op.add_column(
        "strategy_signals",
        sa.Column("is_active", sa.Boolean, server_default=sa.true(), nullable=False),
    )
    op.create_table(
        "strategy_signal_revisions",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "signal_id",
            sa.Integer,
            sa.ForeignKey("strategy_signals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(4), nullable=False),
        sa.Column("metadata", sa.JSON, nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "replaced_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_signal_revisions_signal", "strategy_signal_revisions", ["signal_id"])


def downgrade() -> None:
    op.drop_index("ix_signal_revisions_signal", table_name="strategy_signal_revisions")
    op.drop_table("strategy_signal_revisions")
    op.drop_column("strategy_signals", "is_active")
    op.drop_table("backtest_candles")
    op.drop_constraint("fk_backtest_fill_order_same_run", "backtest_fills", type_="foreignkey")
    op.drop_constraint("uq_backtest_order_run_id", "backtest_orders", type_="unique")
    for table in ("backtest_equity_points", "backtest_fills", "backtest_orders"):
        op.drop_column(table, "segment")
    op.alter_column(
        "backtest_runs",
        "strategy_code_version",
        existing_type=sa.String(length=64),
        type_=sa.String(length=32),
        existing_nullable=False,
    )
