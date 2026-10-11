"""Read-only status and journal endpoints for the future bot service."""

from datetime import UTC, datetime

from fastapi import APIRouter, Request

from app.automation.contracts import BotSnapshot, ConnectionSnapshot, MarketScope
from app.automation.repository import AutomationJournal
from app.market_data.repository import CollectorStatusRepository

router = APIRouter(prefix="/api/automation", tags=["automation"])
journal = AutomationJournal()
collector_status = CollectorStatusRepository()


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


@router.get("/status", response_model=BotSnapshot)
def status(request: Request) -> BotSnapshot:
    """No bot worker exists in Phase 5, so its state is always stopped."""

    settings = request.app.state.settings
    interval = next(
        (item for item in settings.normalized_market_intervals if item in {"1m", "5m"}), "1m"
    )
    market = MarketScope(
        exchange=settings.market_exchange, symbol=settings.market_symbol.upper(), interval=interval
    )
    with request.app.state.session_factory() as session:
        streams = collector_status.list(session, exchange=market.exchange, symbol=market.symbol)
        stream = next((item for item in streams if item.interval == interval), None)
        last_event = journal.latest(session)
        return BotSnapshot(
            market=market,
            connection=ConnectionSnapshot(
                state=stream.state if stream else "unknown",
                last_message_at=_utc(stream.last_message_at) if stream else None,
                last_error=stream.last_error if stream else None,
            ),
            last_activity_at=_utc(last_event.created_at) if last_event else None,
            last_error=(
                "Automation error recorded"
                if last_event is not None and last_event.kind == "error"
                else None
            ),
        )
