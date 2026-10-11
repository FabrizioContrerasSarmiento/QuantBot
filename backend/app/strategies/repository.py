"""Idempotent strategy-signal persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import and_, desc, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import StrategySignal, StrategySignalRevision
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
        """Retain the previous interface for callers with actionable-only input."""
        return self.persist_evaluation(session, signals)

    def persist_evaluation(self, session: Session, signals: list[Signal]) -> int:
        """Revise current signals while retaining the versions they replace."""
        changed_count = 0
        dialect = session.bind.dialect.name if session.bind is not None else "postgresql"
        insert = sqlite_insert if dialect == "sqlite" else postgresql_insert
        for signal in signals:
            key = dict(
                strategy_id=signal.strategy_id,
                config_hash=signal.config_hash,
                exchange=signal.exchange,
                symbol=signal.symbol,
                interval=signal.interval,
                candle_open_time=signal.candle_open_time,
            )
            current = session.scalar(
                select(StrategySignal)
                .where(*(getattr(StrategySignal, field) == value for field, value in key.items()))
                .with_for_update()
            )
            if signal.action is SignalAction.HOLD:
                if current is not None and current.is_active:
                    self._archive(session, current)
                    current.is_active = False
                continue
            values = signal.model_dump()
            json_values = signal.model_dump(mode="json")
            values["action"] = signal.action.value
            values["strategy_config"] = json_values["strategy_config"]
            values.pop("metadata")
            values["signal_metadata"] = json_values["metadata"]
            values["is_active"] = True
            if current is None:
                statement = (
                    insert(StrategySignal)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=self.conflict_columns)
                    .returning(StrategySignal.id)
                )
                if session.execute(statement).scalar_one_or_none() is not None:
                    changed_count += 1
                    continue
                current = session.scalar(
                    select(StrategySignal)
                    .where(
                        *(getattr(StrategySignal, field) == value for field, value in key.items())
                    )
                    .with_for_update()
                )
                if current is None:
                    raise RuntimeError("signal disappeared during evaluation")
            if (
                current.action != signal.action.value
                or current.signal_metadata != json_values["metadata"]
                or not current.is_active
            ):
                if current.is_active:
                    self._archive(session, current)
                current.action = signal.action.value
                current.signal_metadata = json_values["metadata"]
                current.evaluated_at = signal.evaluated_at
                current.is_active = True
                changed_count += 1
        session.commit()
        return changed_count

    @staticmethod
    def _archive(session: Session, current: StrategySignal) -> None:
        session.add(
            StrategySignalRevision(
                signal_id=current.id,
                action=current.action,
                signal_metadata=current.signal_metadata,
                evaluated_at=current.evaluated_at,
                replaced_at=datetime.now(tz=UTC),
            )
        )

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
        include_inactive: bool = False,
    ) -> list[StrategySignal]:
        conditions = [StrategySignal.exchange == exchange]
        if not include_inactive:
            conditions.append(StrategySignal.is_active.is_(True))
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

    @staticmethod
    def list_revisions(session: Session, signal_id: int) -> list[StrategySignalRevision]:
        return list(
            session.scalars(
                select(StrategySignalRevision)
                .where(StrategySignalRevision.signal_id == signal_id)
                .order_by(StrategySignalRevision.id)
            )
        )
