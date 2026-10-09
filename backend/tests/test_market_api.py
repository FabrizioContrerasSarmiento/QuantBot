from app.market_data.repository import CandleRepository, CollectorStatusRepository
from app.market_data.schemas import CollectorStatusData
from tests.market_fixtures import candle


def seed_market(app) -> None:
    with app.state.session_factory() as session:
        CandleRepository().upsert(session, candle())
        CollectorStatusRepository().upsert(
            session,
            CollectorStatusData(
                exchange="binance",
                symbol="BTCUSDT",
                interval="1m",
                state="connected",
                reconnect_attempt=0,
            ),
        )


def test_market_endpoints_return_normalized_data(client, app) -> None:
    seed_market(app)

    symbols = client.get("/api/market/symbols")
    candles = client.get("/api/market/candles?symbol=BTCUSDT&interval=1m&limit=10")
    status = client.get("/api/market/status")

    assert symbols.status_code == 200
    assert symbols.json()["symbols"] == ["BTCUSDT"]
    assert candles.status_code == 200
    assert candles.json()["candles"][0]["close"] == "101.1234567890"
    assert candles.json()["candles"][0]["is_closed"] is True
    assert status.json()["streams"][0]["state"] == "connected"


def test_market_endpoint_rejects_invalid_range(client) -> None:
    response = client.get(
        "/api/market/candles?interval=1m&start=2026-01-02T00:00:00Z&end=2026-01-01T00:00:00Z"
    )

    assert response.status_code == 422


def test_market_websocket_pushes_normalized_candle(client, app) -> None:
    seed_market(app)

    with client.websocket_connect("/ws/market?symbol=BTCUSDT&interval=1m") as websocket:
        message = websocket.receive_json()

    assert message["type"] == "candle"
    assert message["data"]["symbol"] == "BTCUSDT"
    assert message["data"]["is_closed"] is True
