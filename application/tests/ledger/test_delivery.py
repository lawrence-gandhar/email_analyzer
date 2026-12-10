"""Unanswered mail, late replies and repeated follow-ups, from dates and directions only."""

from datetime import UTC, datetime, timedelta

from app.ledger.delivery import delivery
from app.ledger.silence import Message

NOW = datetime(2026, 6, 10, tzinfo=UTC)


def msg(hours_ago, direction="in", thread="t1", client="acme.com", mailbox="m1", ident=""):
    return Message(mailbox, thread, direction, client, NOW - timedelta(hours=hours_ago), ident or f"<{hours_ago}>")


def answered_elsewhere(mailbox="m1"):
    """One reply of ours, so the mailbox is known to record what we send."""
    return msg(500, "out", "other", "other.com", mailbox)


def found(*messages, hours=lambda client: 24):
    return delivery([*messages, answered_elsewhere()], hours, NOW)


def test_client_mail_with_no_reply_past_the_target_is_unanswered():
    result = found(msg(30, thread="late"), msg(20, thread="recent"))
    assert [(t.thread_key, t.client, t.waited) for t in result.unanswered] == [
        ("late", "acme.com", timedelta(hours=30))]
    assert result.delayed == [] and result.repeated == []


def test_a_reply_after_the_target_is_delayed_and_a_quick_one_is_not():
    result = found(msg(100, thread="slow"), msg(40, "out", "slow"), msg(90, thread="quick"), msg(80, "out", "quick"))
    assert [(t.thread_key, t.waited) for t in result.delayed] == [("slow", timedelta(hours=60))]
    assert result.unanswered == []


def test_two_client_messages_before_we_answer_are_a_repeated_follow_up():
    result = found(msg(10, ident="<first>"), msg(8), msg(7, "out"), msg(6))
    [only] = result.repeated
    assert only.messages == 2 and only.message_id == "<8>" and only.answered


def test_a_client_has_its_own_target():
    messages = (msg(10, client="acme.com", thread="a"), msg(10, client="bolt.com", thread="b"))
    result = found(*messages, hours=lambda client: 4 if client == "acme.com" else 24)
    assert [t.client for t in result.unanswered] == ["acme.com"]


def test_a_mailbox_with_no_sent_mail_recorded_cannot_be_judged():
    result = delivery([msg(30, mailbox="pop"), msg(500, mailbox="pop", thread="x"), answered_elsewhere()],
                      lambda client: 24, NOW)
    assert result.unanswered == [] and result.unjudged == {"pop"}


def test_a_sender_nobody_answers_is_not_waiting():
    feed = [msg(30 + n, client="news.com", thread=f"n{n}") for n in range(20)]
    assert found(*feed).unanswered == []


def test_nothing_recorded_gives_empty_lists():
    result = delivery([], lambda client: 24, NOW)
    assert (result.unanswered, result.delayed, result.repeated, result.unjudged) == ([], [], [], set())


def test_only_the_last_ninety_days_are_listed():
    assert found(msg(24 * 91, thread="ancient")).unanswered == []
