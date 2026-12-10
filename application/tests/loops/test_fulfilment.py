"""How a promise stands, read from its loop: every row of the design table."""

from datetime import UTC, date, datetime

import pytest

from app.loops.fulfilment import fulfilment, late
from app.loops.models import OpenLoop

TODAY = date(2026, 3, 10)


def loop(status="open", closed_reason="", due="", closed_at=None):
    return OpenLoop(status=status, closed_reason=closed_reason, due=due, closed_at=closed_at)


@pytest.mark.parametrize("made, state", [
    (loop(), "awaiting"),
    (loop(due="2026-03-10"), "awaiting"),  # due today is not late yet
    (loop(due="2026-03-09"), "overdue"),
    (loop("done", "manual", "2026-03-01"), "fulfilled"),
    (loop("done", "replied", "2026-03-01"), "unconfirmed"),
    (loop("archived", "expired"), "lapsed"),
    (loop("dismissed", "not_real"), None),
])
def test_every_way_a_promise_can_stand(made, state):
    assert fulfilment(made, TODAY) == state


def test_late_means_closed_after_the_day_it_was_due():
    closed = datetime(2026, 3, 5, 9, tzinfo=UTC)
    assert late(loop("done", "manual", "2026-03-04", closed))
    assert not late(loop("done", "manual", "2026-03-05", closed))
    assert not late(loop("done", "manual", "", closed))
