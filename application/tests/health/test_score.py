"""The health score: counted from stored facts, never asked of a model."""

import pytest

from app.health.score import Targets, score
from tests.health.facts import NOW, email, facts, loop, message


def history(replied_after=0.5, recent=8, past=24, scores=(0.5, 0.5, 0.5)):
    """A client writing steadily, whom we answer `replied_after` days later."""
    messages = [message(150, thread="<old>")]
    for number in range(recent // 2):
        day = 2 + number * 3
        messages += [message(day + replied_after, "in", f"<n{number}>"), message(day, "out", f"<n{number}>")]
    messages += [message(35 + number * (80 / past), "in", f"<p{number}>") for number in range(past)]
    return facts([email(5 + n, value) for n, value in enumerate(scores)], sorted(messages, key=lambda m: m.sent_at))


def values(found):
    return {d.key: d.value for d in found.dimensions}


def test_each_measured_dimension_and_the_two_without_promises_or_asks():
    found = score(history(recent=10, past=30), NOW)
    assert values(found) == {"sentiment": 75, "responsiveness": 100, "commitment": None, "engagement": 100,
                             "resolution": None}
    assert found.score == round((25 * 75 + 15 * 100 + 15 * 100) / 55) and found.band == "Healthy"
    assert all("3 or more" in d.reason for d in found.dimensions if d.key in ("commitment", "resolution"))


def test_late_replies_fewer_messages_and_low_feeling_lower_it():
    found = score(history(replied_after=2, recent=10, past=60, scores=(-0.5, -0.5, -0.5)), NOW)
    assert values(found)["responsiveness"] == 0 and values(found)["sentiment"] == 25
    assert values(found)["engagement"] == 50 and found.band == "At risk"
    sentiment = found.dimensions[0]
    assert sentiment.evidence and sentiment.evidence[0].quote.startswith("said")
    later = score(history(replied_after=2, recent=10), NOW, Targets(reply_hours=72))
    assert values(later)["responsiveness"] == 100


def test_the_bands_follow_the_thresholds():
    client = history(recent=10, past=30)  # 89
    assert score(client, NOW).band == "Healthy"
    assert score(client, NOW, Targets(healthy=95, attention=60)).band == "Needs attention"
    assert score(client, NOW, Targets(healthy=99, attention=95)).band == "At risk"


def test_a_dimension_without_enough_data_is_left_out_and_the_rest_rescaled():
    found = score(history(recent=10, scores=(0.5, 0.5)), NOW)
    assert values(found)["sentiment"] is None and found.score is not None
    assert "3 or more" in found.dimensions[0].reason
    assert values(score(history(recent=8, past=24), NOW))["responsiveness"] is None  # four replies


@pytest.mark.parametrize("client, why", [
    (facts([email(1, 0.9)], [message(1)]), "15 messages"),
    (facts([], [message(n) for n in range(1, 21)]), "two of"),
])
def test_too_little_data_gives_no_score(client, why):
    found = score(client, NOW)
    assert found.score is None and found.band == "" and why in found.why_not


def test_a_past_date_is_scored_from_what_was_known_then():
    client = history(recent=10, past=30)
    client.emails += [email(1, -1.0), email(2, -1.0), email(3, -1.0)]
    assert values(score(client, NOW))["sentiment"] < values(score(client, ago_four_days()))["sentiment"]


def ago_four_days():
    from tests.health.facts import ago

    return ago(4)


def with_loops(*loops):
    client = history(recent=10, past=30)
    client.loops.extend(loops)
    return score(client, NOW)


def test_commitments_count_only_what_is_confirmed_kept_or_clearly_not():
    found = with_loops(loop("promise", "fulfilled", 5), loop("promise", "overdue", 6), loop("promise", "lapsed", 120),
                       loop("promise", "fulfilled", 7), loop("promise", "unconfirmed", 8),
                       loop("promise", "awaiting", 9))
    assert values(found)["commitment"] == 50
    commitment = found.dimensions[2]
    assert "2 of 4" in commitment.reason and [e.quote for e in commitment.evidence] == ["overdue promise",
                                                                                      "lapsed promise"]


def test_issues_resolved_counts_done_against_came_back_or_lapsed():
    found = with_loops(loop("escalation", "done", 5), loop("question", "came back", 6),
                       loop("question", "lapsed", 100), loop("question", "done", 7), loop("question", "done", 8),
                       loop("question", "replied", 9), loop("escalation", "waiting", 10))
    assert values(found)["resolution"] == 60


def test_too_few_decided_or_too_old_leaves_the_part_out():
    found = with_loops(loop("promise", "fulfilled", 5), loop("promise", "fulfilled", 6),
                       loop("promise", "fulfilled", 200), loop("promise", "unconfirmed", 7))
    assert values(found)["commitment"] is None
