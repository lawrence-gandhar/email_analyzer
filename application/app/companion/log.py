"""The companion log: sign-ins, batches, rejections and errors. Counts and codes only, in the table and in the
server's own log. Nothing from an email, and no secret, can be written: only listed kinds of value are kept."""

import json
import logging
import re
from datetime import datetime

from litestar import Request
from litestar.middleware import ASGIMiddleware
from service_kit.columns import now

from app.companion.models import CompanionLog
from app.companion.repository import CompanionRepository

logger = logging.getLogger("app.companion")

TEXT_KEYS = ("error", "version", "platform", "kind")
CODE = re.compile(r"[A-Za-z0-9_.:\-]{1,100}")  # a code, never a sentence out of an email
LEVELS = {"info": logging.INFO, "warning": logging.WARNING, "error": logging.ERROR}


def safe(detail: dict) -> dict:
    return {str(key)[:40]: value for key, value in detail.items()
            if isinstance(value, (bool, int, float))
            or (key in TEXT_KEYS and isinstance(value, str) and CODE.fullmatch(value))}


class CompanionLogger:
    def __init__(self, repository: CompanionRepository) -> None:
        self._repository = repository

    async def record(self, owner: str, device_id: str, level: str, event: str, detail: dict | None = None,
                     at: datetime | None = None) -> None:
        """Never fails the request it describes."""
        kept = safe(detail or {})
        logger.log(LEVELS.get(level, logging.INFO), "companion %s", event,
                   extra={"context": {"owner": owner, "device": device_id, **kept}})
        try:
            await self._repository.add(CompanionLog(owner_username=owner, device_id=device_id, level=level,
                                                    event=event, detail=json.dumps(kept), happened_at=at or now()))
        except Exception as error:  # noqa: BLE001
            logger.error("could not store a companion log entry", extra={"context": {"error": type(error).__name__}})

    async def recent(self, owner: str | None = None, limit: int = 50) -> list[CompanionLog]:
        """Newest first; every owner's when `owner` is None, which only the Admin's page asks for."""
        return await self._repository.recent_log(owner, limit)


class LogRefusals(ASGIMiddleware):
    """Records every API request that was refused or failed, whichever part refused it."""

    async def handle(self, scope, receive, send, next_app) -> None:
        status = 0

        async def watch(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        await next_app(scope, receive, watch)
        request = Request(scope)
        if status >= 400 and not getattr(request.state, "logged", False):
            owner, device_id = getattr(request.state, "companion", ("", ""))
            await request.app.state.companion_log.record(
                owner, device_id, "error" if status >= 500 else "warning", "failed" if status >= 500 else "rejected",
                {"status": status})
