"""Centralized application exceptions and FastAPI exception handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import request_id_ctx_var

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base application error carrying a stable machine-readable code."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "APP_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    """Raised when a requested domain resource does not exist."""

    def __init__(self, message: str = "Resource not found", details: Any = None) -> None:
        super().__init__(
            message,
            error_code="NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
            details=details,
        )


class ValidationAppError(AppError):
    """Raised when domain or file validation fails."""

    def __init__(self, message: str = "Validation failed", details: Any = None) -> None:
        super().__init__(
            message,
            error_code="VALIDATION_ERROR",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=details,
        )


class UnauthorizedError(AppError):
    """Raised when authentication fails or is missing."""

    def __init__(self, message: str = "Authentication required", details: Any = None) -> None:
        super().__init__(
            message,
            error_code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
            details=details,
        )


class ForbiddenError(AppError):
    """Raised when an authenticated user lacks required role or project access."""

    def __init__(self, message: str = "Insufficient permissions", details: Any = None) -> None:
        super().__init__(
            message,
            error_code="FORBIDDEN",
            status_code=status.HTTP_403_FORBIDDEN,
            details=details,
        )


class ServiceUnavailableAppError(AppError):
    """Raised when an upstream provider or dependency is unavailable."""

    def __init__(
        self,
        message: str = "Service temporarily unavailable",
        details: Any = None,
    ) -> None:
        super().__init__(
            message,
            error_code="SERVICE_UNAVAILABLE",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details=details,
        )


def _error_payload(
    *,
    error_code: str,
    message: str,
    details: Any = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": error_code,
            "message": message,
            "details": details,
            "request_id": request_id_ctx_var.get("-"),
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register centralized exception handlers on the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        logger.warning("Application error [%s]: %s", exc.error_code, exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(
                error_code=exc.error_code,
                message=exc.message,
                details=exc.details,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        logger.warning(
            "Request validation error: %s",
            [{"loc": error.get("loc"), "msg": error.get("msg")} for error in errors],
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_error_payload(
                error_code="REQUEST_VALIDATION_ERROR",
                message="Request payload or parameters failed validation.",
                details=[
                    {
                        "loc": [str(part) for part in error.get("loc", ())],
                        "msg": str(error.get("msg", "Invalid value.")),
                    }
                    for error in errors
                ],
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_error_payload(
                error_code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred.",
                details=None,
            ),
        )
