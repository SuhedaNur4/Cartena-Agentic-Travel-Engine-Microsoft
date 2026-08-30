"""
Correlation ID ASGI Middleware for FastAPI.

Extracts or generates X-Correlation-ID / X-Request-ID, binds it to
the async contextvars context, and attaches headers to the HTTP response.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from backend.core.logging import set_correlation_id, reset_correlation_id


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """
    Middleware that ensures every incoming request has a unique correlation ID
    accessible throughout loggers, use cases, and background tasks.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        # Check for client-provided correlation/request ID header
        incoming_cid = (
            request.headers.get("X-Correlation-ID")
            or request.headers.get("X-Request-ID")
        )

        cid, token = set_correlation_id(incoming_cid)
        request.state.correlation_id = cid

        try:
            response: Response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            response.headers["X-Request-ID"] = cid
            return response
        finally:
            reset_correlation_id(token)
