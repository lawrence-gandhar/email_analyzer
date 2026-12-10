from datetime import UTC, datetime, timedelta

from app.dashboards.facts import Opportunity
from app.dashboards.kpis import Ask, KpiFacts, Message, Promise, kpis

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def opportunity(days: float, stage: str = "identified", closed: float | None = None) -> Opportunity:
    return Opportunity("acme.com", ("m",), "Cloud", stage, "", ago(days), closed_at=None if closed is None
                       else ago(closed))


def found(facts: KpiFacts, days: int = 30) -> dict:
    return {k.key: k for k in kpis(facts, NOW, days)}


def test_there_are_nine_each_with_a_definition_and_nothing_to_count_reads_not_enough():
    result = kpis(KpiFacts(), NOW, 30)
    assert len(result) == 9 and all(k.name and k.definition for k in result)
    assert {k.value for k in result} == {"Not enough data"} == {k.previous for k in result}


def history() -> list[Message]:
    """Mail from before both periods, so each can be judged."""
    return [Message("m", "old", "in", ago(100))]


def test_opportunities_identified_converted_and_followed_up_in_each_period():
    facts = KpiFacts(messages=history(), opportunities=[
        opportunity(2), opportunity(3, "followed_up"), opportunity(40, "won", closed=5), opportunity(45)])
    got = found(facts)
    assert (got["identified"].value, got["identified"].previous) == ("2", "2")
    assert (got["converted"].value, got["converted"].previous) == ("1", "0")
    assert (got["followed_up"].value, got["followed_up"].previous) == ("50%", "50%")


def test_at_risk_recovery_counts_those_at_risk_at_the_start_and_no_longer_at_the_end():
    facts = KpiFacts(messages=history(), bands={
        0: {"a": "At risk", "b": "Healthy", "c": ""}, 30: {"a": "At risk", "b": "At risk", "c": "At risk"},
        60: {"a": "Healthy"}})
    got = found(facts)["recovery"]
    assert got.value == "1 of 2" and got.previous == "Not enough data"  # c cannot be scored now


def test_sentiment_change_is_the_move_in_the_mean_score_from_the_period_before():
    facts = KpiFacts(messages=history(), scores=[(ago(2), 0.5), (ago(3), 0.1), (ago(40), -0.2), (ago(70), -0.2)])
    got = found(facts)["sentiment"]
    assert (got.value, got.previous) == ("+0.50", "+0.00")


def test_promises_kept_on_time_among_those_decided_and_unresolved_among_asks():
    facts = KpiFacts(messages=history(),
                     promises=[Promise(ago(3).date(), True), Promise(ago(4).date(), False),
                               Promise(ago(5).date(), None), Promise(ago(35).date(), True)],
                     asks=[Ask(ago(2), True), Ask(ago(3), False), Ask(ago(40), False)])
    got = found(facts)
    assert (got["commitments"].value, got["commitments"].previous) == ("50%", "100%")
    assert (got["unresolved"].value, got["unresolved"].previous) == ("50%", "0%")


def test_response_time_is_the_mean_and_proactive_is_our_share_of_unprompted_mail():
    messages = history() + [
        Message("m", "t1", "in", ago(5)), Message("m", "t1", "out", ago(5) + timedelta(hours=2)),
        Message("m", "t2", "in", ago(4)), Message("m", "t2", "out", ago(4) + timedelta(hours=6)),
        Message("m", "t3", "out", ago(3)), Message("m", "t3", "out", ago(2))]
    got = found(KpiFacts(messages=messages))
    assert got["response"].value == "4 h" and got["proactive"].value == "50%"
    assert got["response"].previous == "Not enough data"


def test_a_period_the_mail_does_not_reach_back_to_is_not_compared():
    got = found(KpiFacts(messages=[Message("m", "t", "in", ago(40))], opportunities=[opportunity(2)]))
    assert got["identified"].value == "1" and got["identified"].previous == "Not enough data"
