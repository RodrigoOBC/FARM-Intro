"""Stable API error contract and exception helpers."""

import logging
import re
from typing import Any, Optional

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ErrorDetail(BaseModel):
    field: str
    message: str
    type: str


class ErrorResponse(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = Field(...)


ERROR_MESSAGES = {
    400: "Invalid request",
    401: "Authentication required",
    403: "Access forbidden",
    404: "Resource not found",
    409: "Business rule conflict",
    422: "Request validation failed",
    500: "Internal server error",
}
ERROR_CODES = {
    400: "INVALID_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "RESOURCE_NOT_FOUND",
    409: "BUSINESS_RULE_CONFLICT",
    422: "VALIDATION_ERROR",
    500: "INTERNAL_SERVER_ERROR",
}


def error_response(
    status_code: int, details: Optional[list[ErrorDetail]] = None, message=None
):
    return JSONResponse(
        status_code=status_code,
        content=ErrorResponse(
            code=ERROR_CODES.get(status_code, ERROR_CODES[500]),
            message=message or ERROR_MESSAGES.get(status_code, ERROR_MESSAGES[500]),
            details=details or [],
        ).model_dump(),
    )


def _field_name(location: Any) -> str:
    values = [
        str(value) for value in location if value not in {"body", "query", "path"}
    ]
    return ".".join(values) or "request"


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    details = [
        ErrorDetail(
            field=_field_name(error.get("loc", [])),
            message=error.get("msg", "Invalid value"),
            type=error.get("type", "validation_error"),
        )
        for error in exc.errors()
    ]
    return error_response(422, details)


async def http_exception_handler(request: Request, exc: HTTPException):
    detail = (
        exc.detail
        if isinstance(exc.detail, str)
        else ERROR_MESSAGES.get(exc.status_code)
    )
    return error_response(exc.status_code, message=detail)


async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled API exception", exc_info=exc)
    return error_response(500)


def valid_task_id(task_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}", task_id))
