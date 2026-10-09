"""SQLAlchemy engine and session helpers."""

from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings


def build_session_factory(settings: Settings) -> tuple[object, sessionmaker[Session]]:
    """Build an engine and session factory for the configured database."""

    connect_args = {}
    engine_options = {}
    if settings.database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        engine_options["poolclass"] = StaticPool

    engine = create_engine(settings.database_url, connect_args=connect_args, **engine_options)
    if settings.database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return engine, session_factory


def get_db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield one database session and always close it."""

    session = session_factory()
    try:
        yield session
    finally:
        session.close()
