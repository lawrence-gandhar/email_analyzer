"""What a mailbox's `last_status` says while a run is waiting or working; shared by the mailbox and pipeline features."""

from datetime import UTC, datetime, timedelta
from typing import Protocol

from ai_kit.jobs import STALE_AFTER

QUEUED = "Queued…"
RUNNING = "Running…"


def in_progress(status: str, at: datetime | None) -> bool:
    """A run is waiting or working. A status left behind by a lost job stops counting after STALE_AFTER."""
    if status not in (QUEUED, RUNNING) or at is None:
        return False
    return datetime.now(UTC) - (at if at.tzinfo else at.replace(tzinfo=UTC)) < STALE_AFTER


STUCK_AFTER = timedelta(minutes=5)  # this long without progress and an email is not moving


def live_state(item: dict, run_at: str, now: datetime) -> str:
    """Where an email of a run in progress stands: waiting, running, stuck or failed. `run_at` is when the run last
    said anything: a run gone silent has lost its worker, so nothing in it is moving."""
    if item["state"] == "failed":
        return "failed"
    silent = now - datetime.fromisoformat(run_at) > STUCK_AFTER
    if silent or (item["state"] == "running" and now - datetime.fromisoformat(item["at"]) > STUCK_AFTER):
        return "stuck"
    return "waiting" if item["state"] == "waiting" else "running"  # analyzed but not saved is still in hand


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
    async def queued(self, run_id: str, emails: list[dict]) -> None: ...
    async def begin(self, run_id: str, *, owner: str, mailbox_id: str, mailbox_name: str, kind: str,
                    target: str = "") -> None: ...
    async def event(self, run_id: str, node: str, state: str, text: str = "", item: str = "",
                    total: int | None = None, progress: tuple[str, int, int] | None = None,
                    batch: str = "", failure: dict | None = None, key: str = "") -> None: ...
    async def finish(self, run_id: str, status: str, summary: str) -> list[tuple[str, int]]: ...
