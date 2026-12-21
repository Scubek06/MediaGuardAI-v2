"""Generic abstract base repository defining standard persistence contract."""

from __future__ import annotations

from abc import ABC, abstractmethod


class BaseRepository[ModelT, KeyT](ABC):
    """Abstract repository interface implemented by module persistence adapters."""

    @abstractmethod
    async def get_by_id(self, entity_id: KeyT) -> ModelT | None:
        """Retrieve a single entity by primary key."""

    @abstractmethod
    async def list_paginated(self, *, limit: int = 20, offset: int = 0) -> tuple[list[ModelT], int]:
        """Return a paginated slice of entities and total count."""

    @abstractmethod
    async def create(self, entity: ModelT) -> ModelT:
        """Persist a new entity."""

    @abstractmethod
    async def delete(self, entity_id: KeyT) -> bool:
        """Delete an entity by primary key."""
