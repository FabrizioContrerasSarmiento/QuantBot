"""Append-only journal for future automation decisions and errors."""

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.automation.contracts import DecisionRecord, ErrorRecord
from app.db.models import AutomationEvent


class AutomationJournal:
    def record_decision(self, session: Session, record: DecisionRecord) -> AutomationEvent:
        event = AutomationEvent(
            kind="decision",
            signal_id=record.risk.signal.signal_id,
            payload=record.model_dump(mode="json"),
        )
        session.add(event)
        session.commit()
        session.refresh(event)
        return event

    def record_error(self, session: Session, record: ErrorRecord) -> AutomationEvent:
        event = AutomationEvent(kind="error", payload=record.model_dump(mode="json"))
        session.add(event)
        session.commit()
        session.refresh(event)
        return event

    @staticmethod
    def latest(session: Session) -> AutomationEvent | None:
        return session.scalar(select(AutomationEvent).order_by(desc(AutomationEvent.id)).limit(1))

    @staticmethod
    def latest_error(session: Session) -> AutomationEvent | None:
        return session.scalar(
            select(AutomationEvent)
            .where(AutomationEvent.kind == "error")
            .order_by(desc(AutomationEvent.id))
            .limit(1)
        )

    @staticmethod
    def list_recent(session: Session, limit: int) -> list[AutomationEvent]:
        return list(
            session.scalars(select(AutomationEvent).order_by(desc(AutomationEvent.id)).limit(limit))
        )
