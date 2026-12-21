"""Base service abstractions for application business logic."""

from __future__ import annotations

import logging

from app.core.config import Settings, get_settings


class BaseService[RepoT]:
    """Shared base class for domain services with settings and structured logger."""

    def __init__(
        self,
        repository: RepoT | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.repository = repository
        self.settings = settings or get_settings()
        self.logger = logging.getLogger(self.__class__.__name__)
