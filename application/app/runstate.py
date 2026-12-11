"""What a mailbox's `last_status` says while a run is waiting or working; shared by the mailbox and pipeline features."""

from datetime import UTC, datetime
from typing import Protocol

from ai_kit.jobs import STALE_AFTER

QUEUED = "Queued…"
RUNNING = "Running…"


def in_progress(status: str, at: datetime | None) -> bool:
    """A run is waiting or working. A status left behind by a lost job stops counting after STALE_AFTER."""
    if status not in (QUEUED, RUNNING) or at is None:
        return False
    return datetime.now(UTC) - (at if at.tzinfo else at.replace(tzinfo=UTC)) < STALE_AFTER


# The boxes of the pipeline picture, in order. The middle four work on each email, so they report counts.
NODES = (("connect", "Connect"), ("fetch", "Fetch"), ("filter", "Filter"), ("dedupe", "Skip known"),
         ("read", "Read"), ("sentiment", "Sentiment"), ("classify", "Category"),
         ("summary", "Summary"), ("signals", "Signals"), ("store", "Store"))
PER_EMAIL = ("read", "sentiment", "classify", "summary", "signals")
RUN = "run"  # the node name of lines about the run as a whole
KIND_MAILBOX, KIND_EMAIL, KIND_BACKFILL = "mailbox", "email", "backfill"


class RunTracker(Protocol):
    """Where a run reports what it is doing. The pipeline only knows this shape."""

    async def meta(self, run_id: str) -> dict | None: ...
    async def begin(self, run_id: str, *, owner: str, mailbox_id: str, mailbox_name: str, kind: str,
                    target: str = "") -> None: ...
    async def event(self, run_id: str, node: str, state: str, text: str = "", item: str = "",
                    total: int | None = None, progress: tuple[str, int, int] | None = None,
                    batch: str = "", failure: dict | None = None, key: str = "") -> None: ...
    async def finish(self, run_id: str, status: str, summary: str) -> list[tuple[str, int]]: ...
