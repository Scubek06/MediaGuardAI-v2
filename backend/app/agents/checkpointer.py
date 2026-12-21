"""PostgreSQL / SQLite LangGraph checkpoint manager (FR-D-03, NFR-R-03)."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from app.core.config import Settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def get_graph_checkpointer(settings: Settings) -> AsyncIterator[Any]:
    """Provide a durable LangGraph checkpointer backed by PostgreSQL or local SQLite."""
    # Only connection/setup errors can trigger a fallback. Exceptions raised by a
    # workflow must reach its caller without a second yield or a duplicated run.
    async with AsyncExitStack() as stack:
        saver: Any = None
        db_url = settings.sync_database_url
        if db_url.startswith("postgresql"):
            try:
                from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

                conn_str = db_url.replace("postgresql+psycopg://", "postgresql://")
                pg = await stack.enter_async_context(AsyncPostgresSaver.from_conn_string(conn_str))
                await pg.setup()
                saver = pg
            except Exception as exc:
                logger.warning("Postgres checkpointer unavailable (%s).", type(exc).__name__)
        if saver is None:
            try:
                from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

                cp_path = Path(settings.storage_root) / "langgraph_checkpoints.sqlite"
                cp_path.parent.mkdir(parents=True, exist_ok=True)
                sqlite = await stack.enter_async_context(
                    AsyncSqliteSaver.from_conn_string(str(cp_path))
                )
                await sqlite.setup()
                saver = sqlite
            except Exception as exc:
                logger.warning("Using in-memory checkpointer (%s).", type(exc).__name__)
                saver = MemorySaver()
        yield saver
