"""Add auditable backtest runs, orders, fills and equity.

Revision ID: 20260104_0004
Revises: 20260103_0003
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260104_0004"
down_revision: str | None = "20260103_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backtest_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("strategy_id", sa.String(length=64), nullable=False),
        sa.Column("strategy_code_version", sa.String(length=32), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("dataset_hash", sa.String(length=64), nullable=True),
        sa.Column("exchange", sa.String(length=32), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("interval", sa.String(length=8), nullable=False),
        sa.Column("dataset_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dataset_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("candle_count", sa.Integer(), nullable=True),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("segment_metrics", sa.JSON(), nullable=True),
        sa.Column("error", sa.String(length=1000), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_backtest_runs_created", "backtest_runs", ["created_at"])
    op.create_table(
        "backtest_orders",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("backtest_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=4), nullable=False),
        sa.Column("signal_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("order_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("execution_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.ForeignKeyConstraint(["backtest_id"], ["backtest_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_backtest_orders_run_time", "backtest_orders", ["backtest_id", "signal_time"]
    )
    op.create_table(
        "backtest_fills",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("backtest_id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=4), nullable=False),
        sa.Column("signal_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("order_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("execution_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reference_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("execution_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("notional", sa.Numeric(38, 18), nullable=False),
        sa.Column("commission", sa.Numeric(38, 18), nullable=False),
        sa.Column("estimated_execution_cost", sa.Numeric(38, 18), nullable=False),
        sa.Column("cash_before", sa.Numeric(38, 18), nullable=False),
        sa.Column("cash_after", sa.Numeric(38, 18), nullable=False),
        sa.Column("position_before", sa.Numeric(38, 18), nullable=False),
        sa.Column("position_after", sa.Numeric(38, 18), nullable=False),
        sa.Column("realized_pnl", sa.Numeric(38, 18), nullable=True),
        sa.ForeignKeyConstraint(["backtest_id"], ["backtest_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["backtest_orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id"),
    )
    op.create_index(
        "ix_backtest_fills_run_time", "backtest_fills", ["backtest_id", "execution_time"]
    )
    op.create_table(
        "backtest_equity_points",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("backtest_id", sa.String(length=36), nullable=False),
        sa.Column("time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cash", sa.Numeric(38, 18), nullable=False),
        sa.Column("asset_quantity", sa.Numeric(38, 18), nullable=False),
        sa.Column("close_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("equity", sa.Numeric(38, 18), nullable=False),
        sa.Column("drawdown", sa.Numeric(38, 18), nullable=False),
        sa.Column("buy_hold_equity", sa.Numeric(38, 18), nullable=False),
        sa.ForeignKeyConstraint(["backtest_id"], ["backtest_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("backtest_id", "time", name="uq_backtest_equity_run_time"),
    )
    op.create_index(
        "ix_backtest_equity_run_time", "backtest_equity_points", ["backtest_id", "time"]
    )


def downgrade() -> None:
    op.drop_index("ix_backtest_equity_run_time", table_name="backtest_equity_points")
    op.drop_table("backtest_equity_points")
    op.drop_index("ix_backtest_fills_run_time", table_name="backtest_fills")
    op.drop_table("backtest_fills")
    op.drop_index("ix_backtest_orders_run_time", table_name="backtest_orders")
    op.drop_table("backtest_orders")
    op.drop_index("ix_backtest_runs_created", table_name="backtest_runs")
    op.drop_table("backtest_runs")
