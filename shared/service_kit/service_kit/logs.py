"""Structured JSON logging with a request ID and masking of sensitive keys."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from uuid import uuid4

from litestar.datastructures import MutableScopeHeaders
from litestar.middleware import ASGIMiddleware

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_SENSITIVE = ("password", "secret", "token", "key", "authorization", "cookie")


def redact(value):
    if isinstance(value, dict):
        return {
            k: "***" if any(word in str(k).lower() for word in _SENSITIVE) else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        if context := getattr(record, "context", None):
            line["context"] = redact(context)
        if record.exc_info:
            line["error_type"] = record.exc_info[0].__name__
        return json.dumps(line, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        server_logger = logging.getLogger(name)
        server_logger.handlers, server_logger.propagate = [], True


class RequestIdMiddleware(ASGIMiddleware):
    async def handle(self, scope, receive, send, next_app) -> None:
        request_id = uuid4().hex
        # Not reset afterwards: exception handlers outside this layer still need it,
        # and every request runs in its own context.
        request_id_var.set(request_id)

        async def send_with_id(message) -> None:
            if message["type"] == "http.response.start":
                MutableScopeHeaders.from_message(message)["x-request-id"] = request_id
            await send(message)

        await next_app(scope, receive, send_with_id)
