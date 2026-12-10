"""How a promise or an ask stands, worked out from its loop. Nothing is stored, so the queue behaves as before."""

from datetime import date, datetime

from app.loops.models import ARCHIVED, DISMISSED, DONE, OPEN, OpenLoop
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


def resolution(loop: OpenLoop, escalations: list[OpenLoop], replies: list[datetime]) -> str | None:
    """came back | done | replied | lapsed | waiting for an escalation or question, None for one marked not real.
    "replied" means answered by us and confirmed by nobody.

    `escalations` are those of the same mailboxes, `replies` when we wrote in this conversation."""
    if loop.status == DISMISSED:
        return None
    opened = aware(loop.opened_at)
    ours = [aware(moment) for moment in replies]
    if any(other.thread_key == loop.thread_key and other.status != DISMISSED
           and any(opened < moment < aware(other.opened_at) for moment in ours) for other in escalations):
        return "came back"
    if loop.status == DONE:
        return "done" if loop.closed_reason == BY_HAND else "replied"
    return "lapsed" if loop.status == ARCHIVED else "waiting"


def gap(state: str | None, was_late: bool) -> str:
    """How far delivery is from what a client expected, from the state of our promise in that conversation (None when
    we made none). Empty while it is not due yet."""
    if state in (None, "overdue", "lapsed"):
        return "High"
    if state == "unconfirmed" or was_late:
        return "Medium"
    return "" if state == "awaiting" else "Low"
