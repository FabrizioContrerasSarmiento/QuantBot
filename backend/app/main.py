"""FastAPI application entry point."""

import logging
from collections.abc import Generator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.automation.api import router as automation_router
from app.backtesting.api import router as backtests_router
from app.config import Settings, get_settings
from app.db.session import build_session_factory, get_db_session
from app.edge.api import router as edge_router
from app.logging_config import configure_logging
from app.market_data.api import router as market_router
from app.market_data.api import websocket_router
from app.strategies.api import router as strategies_router

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create a configured FastAPI application."""

    runtime_settings = settings or get_settings()
    configure_logging(runtime_settings.log_level)
    engine, session_factory = build_session_factory(runtime_settings)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        yield
        application.state.engine.dispose()

    app = FastAPI(title=runtime_settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_settings.normalized_cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.state.settings = runtime_settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    def db_dependency(request: Request) -> Generator[Session, None, None]:
        yield from get_db_session(request.app.state.session_factory)

    @app.get("/health", tags=["system"])
    def health(db: Session = Depends(db_dependency)) -> dict[str, str | bool]:
        """Report API status and verify the database connection."""

        try:
            db.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.exception("health_check_database_failed")
            return {
                "status": "degraded",
                "database": False,
                "live_trading_enabled": runtime_settings.live_trading_enabled,
            }

        return {
            "status": "ok",
            "database": True,
            "live_trading_enabled": runtime_settings.live_trading_enabled,
        }

    app.include_router(market_router)
    app.include_router(strategies_router)
    app.include_router(backtests_router)
    app.include_router(edge_router)
    app.include_router(automation_router)
    app.include_router(websocket_router)
    return app


app = create_app()
