"""Persistence operations for normalized market data."""

from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy import Select, and_, desc, select, text
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import (
    MarketCandle,
    MarketCollectorStatus,
    StrategySignal,
    StrategySignalRevision,
)
from app.market_data.schemas import CandleData, CollectorStatusData


class CandleRepository:
    """Idempotent candle writes and historical queries."""

    conflict_columns = ["exchange", "symbol", "interval", "open_time"]

    @staticmethod
    def lock_market(session: Session, exchange: str, symbol: str, interval: str) -> None:
        """Serialize readers/publishers and corrections until their transaction commits.

        The same market always uses one lock, acquired before candle or signal rows.
        A PostgreSQL transaction advisory lock also covers insertion of a new candle.
        """
        if session.bind is not None and session.bind.dialect.name == "postgresql":
            key = "\0".join((exchange, symbol.upper(), interval)).encode()
            lock_id = int.from_bytes(sha256(key).digest()[:8], "big", signed=True)
            session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_id})

    def upsert(self, session: Session, candle: CandleData) -> None:
        """Upsert candle. A delayed open update never replaces a confirmed candle."""

        self.lock_market(session, candle.exchange, candle.symbol, candle.interval)
        values = candle.model_dump()
        existing = session.scalar(
            select(MarketCandle).where(
                MarketCandle.exchange == candle.exchange,
                MarketCandle.symbol == candle.symbol,
                MarketCandle.interval == candle.interval,
                MarketCandle.open_time == candle.open_time,
            )
        )
        accepted = existing is None or not existing.is_closed or candle.is_closed
        changed = (
            existing is None
            or any(
                getattr(existing, field) != getattr(candle, field)
                for field in ("open", "high", "low", "close", "volume", "is_closed")
            )
            or (
                existing is not None
                and (
                    existing.close_time.replace(tzinfo=UTC)
                    if existing.close_time.tzinfo is None
                    else existing.close_time.astimezone(UTC)
                )
                != candle.close_time
            )
        )
        dialect = session.bind.dialect.name if session.bind is not None else "postgresql"
        statement = (
            sqlite_insert(MarketCandle) if dialect == "sqlite" else postgresql_insert(MarketCandle)
        )
        statement = statement.values(**values)
        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=self.conflict_columns,
            set_={
                "close_time": excluded.close_time,
                "open": excluded.open,
                "high": excluded.high,
                "low": excluded.low,
                "close": excluded.close,
                "volume": excluded.volume,
                "is_closed": excluded.is_closed,
                "updated_at": datetime.now(tz=UTC),
            },
            where=(MarketCandle.is_closed.is_(False) | excluded.is_closed.is_(True)),
        )
        session.execute(statement)
        if accepted and changed:
            active = session.scalars(
                select(StrategySignal)
                .where(
                    StrategySignal.exchange == candle.exchange,
                    StrategySignal.symbol == candle.symbol,
                    StrategySignal.interval == candle.interval,
                    StrategySignal.candle_open_time >= candle.open_time,
                    StrategySignal.is_active.is_(True),
                )
                .order_by(StrategySignal.id)
                .with_for_update()
            ).all()
            for signal in active:
                session.add(
                    StrategySignalRevision(
                        signal_id=signal.id,
                        action=signal.action,
                        signal_metadata=signal.signal_metadata,
                        evaluated_at=signal.evaluated_at,
                        replaced_at=datetime.now(tz=UTC),
                        reason="candle_correction",
                    )
                )
                signal.is_active = False
        session.commit()

    def list_candles(
        self,
        session: Session,
        *,
        exchange: str,
        symbol: str,
        interval: str,
        limit: int,
        start: datetime | None = None,
        end: datetime | None = None,
        closed_only: bool = False,
    ) -> list[MarketCandle]:
        """Return chronological candles from bounded historical query."""

        conditions = [
            MarketCandle.exchange == exchange,
            MarketCandle.symbol == symbol.upper(),
            MarketCandle.interval == interval,
        ]
        if closed_only:
            conditions.append(MarketCandle.is_closed.is_(True))
        if start is not None:
            conditions.append(MarketCandle.open_time >= start)
        if end is not None:
            conditions.append(MarketCandle.close_time <= end)
        statement = (
            select(MarketCandle)
            .where(and_(*conditions))
            .order_by(desc(MarketCandle.open_time))
            .limit(limit)
        )
        return list(reversed(list(session.scalars(statement))))

    def latest_candle(
        self, session: Session, *, exchange: str, symbol: str, interval: str
    ) -> MarketCandle | None:
        statement: Select[tuple[MarketCandle]] = (
            select(MarketCandle)
            .where(
                MarketCandle.exchange == exchange,
                MarketCandle.symbol == symbol.upper(),
                MarketCandle.interval == interval,
            )
            .order_by(desc(MarketCandle.open_time))
            .limit(1)
        )
        return session.scalar(statement)

    def latest_closed(
        self, session: Session, *, exchange: str, symbol: str, interval: str
    ) -> MarketCandle | None:
        return session.scalar(
            select(MarketCandle)
            .where(
                MarketCandle.exchange == exchange,
                MarketCandle.symbol == symbol.upper(),
                MarketCandle.interval == interval,
                MarketCandle.is_closed.is_(True),
            )
            .order_by(desc(MarketCandle.open_time))
            .limit(1)
        )


class CollectorStatusRepository:
    """Persists status across independent backend and collector processes."""

    def upsert(self, session: Session, status: CollectorStatusData) -> None:
        values = status.model_dump(exclude={"updated_at"})
        dialect = session.bind.dialect.name if session.bind is not None else "postgresql"
        statement = (
            sqlite_insert(MarketCollectorStatus)
            if dialect == "sqlite"
            else postgresql_insert(MarketCollectorStatus)
        )
        statement = statement.values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=["exchange", "symbol", "interval"],
            set_={
                "state": statement.excluded.state,
                "reconnect_attempt": statement.excluded.reconnect_attempt,
                "last_message_at": statement.excluded.last_message_at,
                "last_error": statement.excluded.last_error,
                "updated_at": datetime.now(tz=UTC),
            },
        )
        session.execute(statement)
        session.commit()

    def list(
        self, session: Session, *, exchange: str, symbol: str | None = None
    ) -> list[MarketCollectorStatus]:
        statement = select(MarketCollectorStatus).where(MarketCollectorStatus.exchange == exchange)
        if symbol is not None:
            statement = statement.where(MarketCollectorStatus.symbol == symbol.upper())
        return list(session.scalars(statement.order_by(MarketCollectorStatus.interval)))
