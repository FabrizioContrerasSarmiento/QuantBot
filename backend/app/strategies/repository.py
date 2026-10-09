"""Idempotent strategy-signal persistence."""

from datetime import datetime

from sqlalchemy import and_, desc, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import StrategySignal
from app.strategies.schemas import Signal, SignalAction


class SignalRepository:
    conflict_columns = [
        "strategy_id",
        "config_hash",
        "exchange",
        "symbol",
        "interval",
        "candle_open_time",
    ]

    def persist_actionable(self, session: Session, signals: list[Signal]) -> int:
        """Insert BUY/SELL signals once; HOLD signals remain transient."""

        inserted = 0
        dialect = session.bind.dialect.name if session.bind is not None else "postgresql"
        insert = sqlite_insert if dialect == "sqlite" else postgresql_insert
        for signal in signals:
            if signal.action is SignalAction.HOLD:
                continue
            values = signal.model_dump()
            json_values = signal.model_dump(mode="json")
            values["action"] = signal.action.value
            values["strategy_config"] = json_values["strategy_config"]
            values.pop("metadata")
            values["signal_metadata"] = json_values["metadata"]
            statement = (
                insert(StrategySignal)
                .values(**values)
                .on_conflict_do_nothing(index_elements=self.conflict_columns)
                .returning(StrategySignal.id)
            )
            result = session.execute(statement)
            inserted += int(result.scalar_one_or_none() is not None)
        session.commit()
        return inserted

    def list(
        self,
        session: Session,
        *,
        exchange: str,
        strategy_id: str | None = None,
        symbol: str | None = None,
        interval: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 500,
    ) -> list[StrategySignal]:
        conditions = [StrategySignal.exchange == exchange]
        if strategy_id is not None:
            conditions.append(StrategySignal.strategy_id == strategy_id)
        if symbol is not None:
            conditions.append(StrategySignal.symbol == symbol.upper())
        if interval is not None:
            conditions.append(StrategySignal.interval == interval)
        if start is not None:
            conditions.append(StrategySignal.candle_open_time >= start)
        if end is not None:
            conditions.append(StrategySignal.candle_open_time <= end)
        statement = (
            select(StrategySignal)
            .where(and_(*conditions))
            .order_by(desc(StrategySignal.candle_open_time))
            .limit(limit)
        )
        return list(reversed(list(session.scalars(statement))))
