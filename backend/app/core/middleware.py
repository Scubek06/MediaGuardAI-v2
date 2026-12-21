"""HTTP middleware for request correlation IDs, API versioning headers, and access timing."""

from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import request_id_ctx_var

logger = logging.getLogger("mediaguard.http")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a unique X-Request-ID and API version header to every HTTP request/response."""

    def __init__(self, app: object, *, api_version: str = "0.1.0") -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self.api_version = api_version

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming_id = request.headers.get("X-Request-ID")
        cleaned_id = incoming_id.strip() if incoming_id else ""
        request_id = cleaned_id or str(uuid.uuid4())
        token = request_id_ctx_var.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            logger.info(
                "%s %s completed in %.2fms",
                request.method,
                request.url.path,
                elapsed_ms,
            )
            request_id_ctx_var.reset(token)

        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Request-ID"] = request_id
        response.headers["X-API-Version"] = self.api_version
        return response
