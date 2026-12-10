"""How a promise stands, read from its loop: every row of the design table."""

from datetime import UTC, date, datetime

import pytest

from app.loops.fulfilment import fulfilment, gap, late, resolution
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


def ask(day, status="open", closed_reason="", kind="escalation", thread="t1", ident=None):
    return OpenLoop(id=ident or day, loop_kind=kind, thread_key=thread, status=status, closed_reason=closed_reason,
                    opened_at=datetime(2026, 3, day, tzinfo=UTC))


def replied(day):
    return datetime(2026, 3, day, tzinfo=UTC)


def test_an_ask_the_client_escalates_again_after_our_reply_came_back():
    first, again = ask(1, "done", "replied"), ask(5)
    assert resolution(first, [first, again], [replied(3)]) == "came back"
    assert resolution(again, [first, again], [replied(3)]) == "waiting"
    question = ask(1, "done", "manual", kind="question")
    assert resolution(question, [again], [replied(3)]) == "came back"


def test_a_second_escalation_before_any_reply_is_the_same_complaint():
    first = ask(1, "done", "replied")
    assert resolution(first, [first, ask(2)], [replied(3)]) == "replied"
    assert resolution(first, [ask(5, thread="other")], [replied(3)]) == "replied"
    assert resolution(first, [ask(5, "dismissed")], [replied(3)]) == "replied"


def test_the_other_ways_an_ask_can_stand():
    assert resolution(ask(1, "done", "manual"), [], []) == "done"
    assert resolution(ask(1, "archived", "expired"), [], []) == "lapsed"
    assert resolution(ask(1, "dismissed", "not_real"), [], []) is None


@pytest.mark.parametrize("state, was_late, level", [
    (None, False, "High"),  # nothing was promised
    ("overdue", False, "High"),
    ("lapsed", False, "High"),
    ("unconfirmed", False, "Medium"),
    ("fulfilled", True, "Medium"),
    ("fulfilled", False, "Low"),
    ("awaiting", False, ""),  # not due yet
])
def test_how_far_delivery_is_from_an_expectation(state, was_late, level):
    assert gap(state, was_late) == level
