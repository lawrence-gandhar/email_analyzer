"""Errors with stable codes, and the one place they become HTTP responses."""

import logging
from enum import StrEnum

from litestar import Request, Response
from litestar.exceptions import HTTPException

from service_kit.logs import request_id_var

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    PERMISSION_DENIED = "permission_denied"
    TOO_MANY_ATTEMPTS = "too_many_attempts"
    REQUEST_REJECTED = "request_rejected"
    NOT_FOUND = "not_found"
    INTERNAL = "internal_error"


class AppError(Exception):
    def __init__(self, code: ErrorCode, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def _respond(code: ErrorCode, message: str, status_code: int) -> Response:
    return Response(
        {"code": code.value, "message": message, "request_id": request_id_var.get()},
        status_code=status_code,
        media_type="application/json",
    )


def _app_error(_: Request, error: AppError) -> Response:
    return _respond(error.code, error.message, error.status_code)


def _http_error(_: Request, error: HTTPException) -> Response:
    if error.status_code >= 500:
        return _unexpected(_, error)
    return _respond(ErrorCode.REQUEST_REJECTED, error.detail, error.status_code)


def _unexpected(_: Request, error: Exception) -> Response:
    # Only the type is logged: messages and tracebacks can carry secrets.
    logger.error("Unhandled error", extra={"context": {"type": type(error).__name__}})
    return _respond(ErrorCode.INTERNAL, "Something went wrong", 500)


exception_handlers = {AppError: _app_error, HTTPException: _http_error, Exception: _unexpected}
