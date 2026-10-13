"""Track verified historical Binance candle imports without rewriting existing rows.

Revision ID: 20261013_0010
Revises: 20261012_0009
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261013_0010"
down_revision: str | None = "20261012_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "historical_candle_imports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source_url", sa.String(300), nullable=False),
        sa.Column("checksum_url", sa.String(320), nullable=True),
        sa.Column("archive_sha256", sa.String(64), nullable=False),
        sa.Column("checksum_verified", sa.Boolean, nullable=False),
        sa.Column("exchange", sa.String(32), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("interval", sa.String(8), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("candle_count", sa.Integer, nullable=False),
        sa.Column("first_open", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_close", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "imported_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("source_url", name="uq_historical_import_source"),
    )


def downgrade() -> None:
    op.drop_table("historical_candle_imports")
