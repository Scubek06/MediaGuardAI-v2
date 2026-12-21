"""FastAPI dependency providers."""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings, get_settings
from app.core.gateway.router import LLMGateway
from app.db.session import DatabaseManager, get_db_session


def get_app_settings(request: Request) -> Settings:
    """Resolve active Settings from app.state when available, falling back to env."""
    settings = getattr(request.app.state, "settings", None)
    if isinstance(settings, Settings):
        return settings
    return get_settings()


def get_db_manager(request: Request) -> DatabaseManager:
    """Resolve active DatabaseManager from app.state."""
    manager = getattr(request.app.state, "db_manager", None)
    if isinstance(manager, DatabaseManager):
        return manager
    settings = get_app_settings(request)
    manager = DatabaseManager(settings.database_url)
    request.app.state.db_manager = manager
    return manager


def get_llm_gateway(request: Request) -> LLMGateway:
    """Resolve active LLMGateway singleton from app.state."""
    gateway = getattr(request.app.state, "llm_gateway", None)
    if isinstance(gateway, LLMGateway):
        return gateway
    settings = get_app_settings(request)
    gateway = LLMGateway(settings=settings)
    request.app.state.llm_gateway = gateway
    return gateway


__all__ = ["get_app_settings", "get_db_manager", "get_db_session", "get_llm_gateway"]
