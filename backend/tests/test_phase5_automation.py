"""Phase 5 contracts expose observation and persist audit records without execution."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from app.automation.contracts import (
    BotConfiguration,
    DecisionRecord,
    ErrorRecord,
    MarketScope,
    RiskDecision,
    RiskLimits,
    SignalReference,
)
from app.automation.repository import AutomationJournal
from app.db.base import Base
from app.db.models import AutomationEvent, StrategySignal
from app.main import create_app


@pytest.mark.parametrize("live_enabled", [False, True])
@pytest.mark.parametrize("database_available", [False, True])
def test_health_exposes_live_flag_even_if_database_is_unavailable(
    test_settings, live_enabled: bool, database_available: bool
) -> None:
    database_url = (
        test_settings.database_url
        if database_available
        else "postgresql+psycopg://quantbot:quantbot@127.0.0.1:1/unavailable?connect_timeout=1"
    )
    application = create_app(
        test_settings.model_copy(
            update={
                "database_url": database_url,
                "live_trading_enabled": live_enabled,
                "log_level": "CRITICAL",
            }
        )
    )
    if database_available:
        Base.metadata.create_all(application.state.engine)
    with TestClient(application) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok" if database_available else "degraded",
        "database": database_available,
        "live_trading_enabled": live_enabled,
    }
    application.state.engine.dispose()


def test_status_is_honestly_stopped_and_read_only(client) -> None:
    response = client.get("/api/automation/status")
    assert response.status_code == 200
    status = response.json()
    assert status["state"] == "stopped"
    assert status["market"] == {"exchange": "binance", "symbol": "BTCUSDT", "interval": "1m"}
    assert status["configuration"] is None
    assert status["connection"]["state"] == "unknown"
    assert status["last_activity_at"] is None
    assert status["last_error"] is None
    assert client.post("/api/automation/status").status_code == 405
    assert client.get("/api/automation/events").status_code == 404


def test_configuration_and_decision_cannot_claim_execution() -> None:
    market = MarketScope(exchange="binance", symbol="BTCUSDT", interval="1m")
    limits = RiskLimits(
        max_exposure_fraction=Decimal("0.25"),
        max_order_notional=Decimal("100"),
        max_daily_loss=Decimal("20"),
    )
    config = BotConfiguration(
        market=market,
        strategy_id="donchian_breakout",
        strategy_parameters={"lookback_period": 20},
        risk_limits=limits,
    )
    assert config.market.symbol == "BTCUSDT"
    with pytest.raises(ValidationError):
        RiskLimits(max_exposure_fraction=Decimal("1.01"), max_order_notional=100, max_daily_loss=20)
    signal = SignalReference(
        signal_id=1,
        strategy_id="donchian_breakout",
        candle_open_time=datetime.now(tz=UTC),
        action="BUY",
    )
    decision = RiskDecision(
        signal=signal, verdict="block", reason="risk limit", decided_at=datetime.now(tz=UTC)
    )
    with pytest.raises(ValidationError):
        DecisionRecord(risk=decision, execution_state="filled")


def test_journal_links_decision_to_signal_and_keeps_error_internal(client, app) -> None:
    now = datetime.now(tz=UTC)
    with app.state.session_factory() as session:
        signal = StrategySignal(
            strategy_id="donchian_breakout",
            strategy_name="Donchian",
            strategy_config={"lookback_period": 1},
            config_hash="phase5",
            exchange="binance",
            symbol="BTCUSDT",
            interval="1m",
            candle_open_time=now,
            evaluated_at=now,
            action="BUY",
            is_active=True,
            signal_metadata={"reason": "test"},
        )
        session.add(signal)
        session.flush()
        record = DecisionRecord(
            risk=RiskDecision(
                signal=SignalReference(
                    signal_id=signal.id,
                    strategy_id=signal.strategy_id,
                    candle_open_time=now,
                    action="BUY",
                ),
                verdict="block",
                reason="max exposure",
                decided_at=now,
            )
        )
        journal = AutomationJournal()
        journal.record_decision(session, record)
        journal.record_error(
            session,
            ErrorRecord(
                occurred_at=now,
                component="risk",
                message="private internal detail",
            ),
        )
        rows = journal.list_recent(session, 10)
        assert [row.kind for row in rows] == ["error", "decision"]
        assert rows[1].signal_id == signal.id
        assert rows[1].payload["execution_state"] == "not_requested"
        assert session.scalars(select(AutomationEvent)).all() == list(reversed(rows))
    response = client.get("/api/automation/status")
    assert response.status_code == 200
    assert response.json()["state"] == "stopped"
    assert response.json()["last_error"] == "Automation error recorded"
    assert "private internal detail" not in response.text

    with app.state.session_factory() as session:
        journal.record_decision(session, record)
        assert journal.latest(session).kind == "decision"
        assert journal.latest_error(session).kind == "error"
        journal.record_error(
            session,
            ErrorRecord(
                occurred_at=now,
                component="collector",
                message="second private detail",
            ),
        )
        journal.record_decision(session, record)
        assert journal.latest(session).kind == "decision"
        assert journal.latest_error(session).payload["message"] == "second private detail"

    response = client.get("/api/automation/status")
    assert response.json()["last_error"] == "Automation error recorded"
    assert response.json()["state"] == "stopped"
    assert "second private detail" not in response.text
