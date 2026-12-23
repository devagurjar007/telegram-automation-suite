"""Safe error handlers ensuring raw tracebacks and secrets never reach API callers."""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import redact_secrets

logger = logging.getLogger(__name__)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        detail = exc.detail if isinstance(exc.detail, str) else exc.detail
        if isinstance(detail, str):
            detail = redact_secrets(detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": detail, "request_id": request_id},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        clean_errors = [
            {
                "field": ".".join(str(part) for part in err.get("loc", [])),
                "message": redact_secrets(str(err.get("msg", "Invalid value"))),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": "Validation failed",
                "details": clean_errors,
                "request_id": request_id,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
        logger.exception("Unhandled error request_id=%s path=%s", request_id, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "error": "An internal error occurred. Please check diagnostics logs with the request ID.",
                "request_id": request_id,
            },
        )
