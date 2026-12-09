"""The queued work: one mailbox run, and the check that finds mailboxes whose turn has come."""

from collections.abc import Awaitable, Callable

from ai_kit.jobs import JobQueue

from app.pipeline.service import PipelineService

KIND = "pipeline.run_mailbox"
SCHEDULE_TASK = "pipeline.schedule_due"
SCHEDULE_EVERY_SECONDS = 60


async def handle(service: PipelineService, kind: str, item_id: str) -> None:
    """Run the job `kind` for `item_id` (a mailbox id). An unknown kind is a programming error, so it is loud."""
    if kind != KIND:
        raise ValueError(f"unknown job kind {kind!r}")
    await service.run_mailbox(item_id)


async def schedule_due(service: PipelineService, queue: JobQueue) -> int:
    async def enqueue(mailbox_id: str) -> None:
        await queue.enqueue(KIND, mailbox_id)

    return await service.run_due(enqueue)
