"""Background work: how it is queued, and the shared rules for running it."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Protocol

from ai_kit.graph.failures import failure_code

TASK_NAME = "jobs.run"
ACTIVE = ("queued", "processing")
# A job untouched this long is presumed lost and may be started again.
STALE_AFTER = timedelta(hours=1)
logger = logging.getLogger(__name__)


class JobQueue(Protocol):
    async def enqueue(self, kind: str, item_id: str) -> None: ...


class CeleryQueue:
    def __init__(self, celery_app) -> None:
        self._celery = celery_app

    async def enqueue(self, kind: str, item_id: str) -> None:
        await asyncio.to_thread(self._celery.send_task, TASK_NAME, args=[kind, item_id], retry=False)


def is_busy(row) -> bool:
    updated = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=UTC)
    return row.status in ACTIVE and datetime.now(UTC) - updated < STALE_AFTER


async def submit(queue: JobQueue, repository, row, kind: str) -> None:
    """Queue a saved row's job; if that fails, say so on the row."""
    try:
        await queue.enqueue(kind, row.id)
    except Exception as error:
        logger.error("Job could not be queued", extra={"context": {"kind": kind, "type": type(error).__name__}})
        await repository.change(type(row), row.id, status="failed", error_code="queue_unavailable")


async def guarded(repository, model, row_id: str, kind: str, work) -> None:
    """Run a job's work and record any failure on its row. Only error types are logged."""
    if not await repository.change(model, row_id, status="processing", error_code=""):
        return
    try:
        await work()
    except Exception as error:
        await repository.change(model, row_id, status="failed", error_code=failure_code(error, kind))
