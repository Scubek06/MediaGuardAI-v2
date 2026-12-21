"""SQLAlchemy 2.x DeclarativeBase and dialect-aware PostgreSQL/SQLite column types."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.types import TypeDecorator


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def new_uuid() -> str:
    """Generate a canonical string UUID4 identifier."""
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Base declarative class for all MediaGuard AI ORM models."""


class JSONDictType(TypeDecorator[Any]):
    """Uses PostgreSQL JSONB in production and JSON in SQLite tests."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(JSONB())
        return dialect.type_descriptor(JSON())


class Vector1024Type(TypeDecorator[list[float] | None]):
    """Uses pgvector Vector(1024) on PostgreSQL and JSON float list on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(1024))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: list[float] | None, dialect: Dialect) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return value
        return json.dumps(value)

    def process_result_value(self, value: Any, dialect: Dialect) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, list):
            return [float(x) for x in value]
        if isinstance(value, str):
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [float(x) for x in parsed]
        return [float(x) for x in value]


def utc_datetime_column() -> DateTime:
    """Timezone-aware DateTime column helper."""
    return DateTime(timezone=True)
