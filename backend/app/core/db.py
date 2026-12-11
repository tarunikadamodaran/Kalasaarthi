"""Async SQLAlchemy 2.0 database engine, session management, and UUIDv7 helpers."""

from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from uuid6 import uuid7


def new_uuid7() -> UUID:
    """Generate a time-ordered UUIDv7 primary key."""
    return uuid7()


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


def create_engine_and_sessionmaker(
    database_url: str,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Build async SQLAlchemy engine and session factory."""
    engine = create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=10,
    )
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return engine, session_factory


async def get_db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Yield an async database session."""
    async with session_factory() as session:
        yield session
