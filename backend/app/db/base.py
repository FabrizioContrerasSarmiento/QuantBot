"""SQLAlchemy metadata and base model."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base for future QuantBot persistence models."""
