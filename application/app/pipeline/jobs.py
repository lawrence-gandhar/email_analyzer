"""The queued work: one mailbox run, and the check that finds mailboxes whose turn has come."""

from collections.abc import Awaitable, Callable

from ai_kit.jobs import JobQueue

from app.pipeline.service import PipelineService

KIND = "pipeline.run_mailbox"
KIND_TRACK = "pipeline.track"  # the item is a run id: its details say which mailbox, and which email if one
SCHEDULE_TASK = "pipeline.schedule_due"
SCHEDULE_EVERY_SECONDS = 60
ACTIONS_TASK = "actions.refresh_all"  # time alone changes what is due: a silence grows without any new mail
ACTIONS_HOUR = 1  # UTC
CLIENTS_TASK = "clients.purge_due"  # removed clients whose retention has ended
CLIENTS_EVERY_SECONDS = 60  # a period may be as short as a minute


async def handle(service: PipelineService, kind: str, item_id: str) -> None:
    """Run the job `kind` for `item_id` (a mailbox id). An unknown kind is a programming error, so it is loud."""
    if kind == KIND_TRACK:
        await service.run_tracked(item_id)
    elif kind == KIND:
        await service.run_mailbox(item_id)
    else:
        raise ValueError(f"unknown job kind {kind!r}")


async def schedule_due(service: PipelineService, queue: JobQueue) -> int:
    async def enqueue(mailbox_id: str) -> None:
        await queue.enqueue(KIND, mailbox_id)

    return await service.run_due(enqueue)
