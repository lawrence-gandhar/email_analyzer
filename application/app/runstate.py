"""What a mailbox's `last_status` says while a run is waiting or working; shared by the mailbox and pipeline features."""

from datetime import UTC, datetime

from ai_kit.jobs import STALE_AFTER

QUEUED = "Queued…"
RUNNING = "Running…"


def in_progress(status: str, at: datetime | None) -> bool:
    """A run is waiting or working. A status left behind by a lost job stops counting after STALE_AFTER."""
    if status not in (QUEUED, RUNNING) or at is None:
        return False
    return datetime.now(UTC) - (at if at.tzinfo else at.replace(tzinfo=UTC)) < STALE_AFTER
