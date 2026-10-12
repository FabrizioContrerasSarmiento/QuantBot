"""Index evaluated OOS periods for repeated-experiment warnings.

Revision ID: 20261012_0009
Revises: 20261012_0008
"""

import json
from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa

from alembic import op

revision: str = "20261012_0009"
down_revision: str | None = "20261012_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def upgrade() -> None:
    for name, column_type in (
        ("evaluated_dataset_hash", sa.String(64)),
        ("exchange", sa.String(32)),
        ("symbol", sa.String(32)),
        ("interval", sa.String(8)),
        ("oos_start", sa.DateTime(timezone=True)),
        ("oos_end", sa.DateTime(timezone=True)),
    ):
        op.add_column("edge_experiments", sa.Column(name, column_type, nullable=True))
    op.create_index(
        "ix_edge_experiments_oos_market",
        "edge_experiments",
        ["exchange", "symbol", "interval", "oos_start", "oos_end"],
    )
    # Preserve and index Phase 6 experiments created before this migration.
    connection = op.get_bind()
    rows = (
        connection.execute(
            sa.text("SELECT id, config, result, candle_snapshot FROM edge_experiments ")
        )
        .mappings()
        .all()
    )
    for row in rows:
        config = _json(row["config"])
        result = _json(row["result"])
        snapshot = _json(row["candle_snapshot"])
        windows = result.get("windows") if isinstance(result, dict) else None
        if not isinstance(config, dict) or not windows or not snapshot:
            continue
        market = config.get("backtest", {})
        connection.execute(
            sa.text(
                "UPDATE edge_experiments SET exchange=:exchange, symbol=:symbol, "
                "interval=:interval, oos_start=:oos_start, oos_end=:oos_end WHERE id=:id"
            ),
            {
                "id": row["id"],
                "exchange": snapshot[0]["exchange"],
                "symbol": str(market.get("symbol", snapshot[0]["symbol"])).upper(),
                "interval": market.get("interval", snapshot[0]["interval"]),
                "oos_start": datetime.fromisoformat(windows[0]["testing_start"]),
                "oos_end": datetime.fromisoformat(windows[-1]["testing_end"]),
            },
        )


def downgrade() -> None:
    op.drop_index("ix_edge_experiments_oos_market", table_name="edge_experiments")
    for name in (
        "oos_end",
        "oos_start",
        "interval",
        "symbol",
        "exchange",
        "evaluated_dataset_hash",
    ):
        op.drop_column("edge_experiments", name)
