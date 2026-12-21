"""Async SQLAlchemy engine, session factory, and health check manager."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings
from app.db.base import Base

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Owns the async SQLAlchemy engine and session maker for an app lifecycle."""

    def __init__(self, database_url: str, *, echo: bool = False) -> None:
        self.database_url = database_url
        self.is_sqlite = database_url.startswith("sqlite")
        connect_args = {"check_same_thread": False} if self.is_sqlite else {}
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            echo=echo,
            pool_pre_ping=not self.is_sqlite,
            connect_args=connect_args,
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def init_models(self) -> None:
        """Create schema tables (and pgvector extension on PostgreSQL)."""
        import app.models.entities  # noqa: F401

        async with self.engine.begin() as conn:
            if not self.is_sqlite:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)

    async def check_health(self) -> tuple[bool, str]:
        """Verify database connectivity and pgvector availability when on PostgreSQL."""
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
                if not self.is_sqlite:
                    res = await conn.execute(
                        text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
                    )
                    has_vector = res.scalar_one_or_none() == "vector"
                    if not has_vector:
                        return False, "PostgreSQL reachable, but pgvector extension is missing"
                    return True, "PostgreSQL + pgvector operational"
                return True, "SQLite operational (test/local fallback)"
        except Exception as exc:
            logger.warning("Database health check failed: %s", exc)
            return False, f"Database unreachable: {exc.__class__.__name__}"

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an async session with rollback on unhandled exceptions."""
        async with self.session_factory() as db_session:
            try:
                yield db_session
            except Exception:
                await db_session.rollback()
                raise

    async def dispose(self) -> None:
        """Dispose connection pool."""
        await self.engine.dispose()


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a transactional AsyncSession."""
    db_manager: DatabaseManager | None = getattr(request.app.state, "db_manager", None)
    if db_manager is None:
        settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
        db_manager = DatabaseManager(settings.database_url)
        request.app.state.db_manager = db_manager
    async with db_manager.session() as session:
        yield session
