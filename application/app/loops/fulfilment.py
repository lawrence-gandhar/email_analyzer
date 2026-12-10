"""How a promise or an ask stands, worked out from its loop. Nothing is stored, so the queue behaves as before."""

from datetime import date

from app.loops.models import ARCHIVED, DONE, OPEN, OpenLoop
from app.replies import aware

BY_HAND = "manual"  # closed_reason when somebody pressed Done or Mark fulfilled


def fulfilment(loop: OpenLoop, today: date) -> str | None:
    """awaiting | overdue | fulfilled | unconfirmed | lapsed, or None for one marked not real.

    A reply is not proof that a promise was kept: closed by our reply reads "unconfirmed"."""
    if loop.status == OPEN:
        return "overdue" if loop.due and loop.due < today.isoformat() else "awaiting"
    if loop.status == DONE:
        return "fulfilled" if loop.closed_reason == BY_HAND else "unconfirmed"
    return "lapsed" if loop.status == ARCHIVED else None


def late(loop: OpenLoop) -> bool:
    return bool(loop.due and loop.closed_at) and aware(loop.closed_at).date().isoformat() > loop.due
