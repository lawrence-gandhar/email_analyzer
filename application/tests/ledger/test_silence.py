"""Each client against their own rhythm, and nothing claimed from too little mail."""

from datetime import UTC, datetime, timedelta

from app.ledger.silence import Message, clients

NOW = datetime(2026, 6, 30, 12, tzinfo=UTC)


def message(days_ago, direction="in", thread="t", client="acme.com", hours=0):
    return Message("m1", thread, direction, client, NOW - timedelta(days=days_ago, hours=-hours))


def weekly(newest, count=8, **extra):
    """They write every week and we answer two hours later."""
    out = []
    for n in range(count):
        ago, thread = newest + 7 * n, f"t{n}"
        out += [message(ago, thread=thread, **extra), message(ago, "out", thread, hours=2, **extra)]
    return out


def only(messages):
    [client] = clients(messages, NOW)
    return client


def test_a_client_who_stops_writing_has_gone_quiet():
    client = only(weekly(newest=20))
    assert client.gone_quiet and client.days_quiet == 20 and client.usual_gap == 7
    assert not only(weekly(newest=5)).gone_quiet
    assert not only(weekly(newest=7)).gone_quiet  # their usual wait


def test_a_fast_writer_is_not_quiet_before_a_week():
    daily = [message(d, thread=f"t{d}") for d in range(5, 25)] + [message(10, "out", "t10", hours=1)]
    assert not only(daily).gone_quiet


def test_nothing_is_claimed_from_thin_mail_or_mail_we_never_answer():
    thin = only(weekly(newest=60, count=7))
    assert not thin.judged and not thin.gone_quiet
    ignored = only([message(40 + 7 * n, thread=f"t{n}") for n in range(20)])
    assert not ignored.judged and not ignored.gone_quiet


def test_slower_replies_are_compared_with_our_own_earlier_ones():
    messages = []
    for n, (ago, hours) in enumerate([(d, 2) for d in range(40, 90, 7)] + [(d, 5) for d in range(1, 28, 5)]):
        messages += [message(ago, thread=f"t{n}"), message(ago, "out", f"t{n}", hours=hours)]
    client = only(messages)
    assert client.slowing and client.our_reply == timedelta(hours=5) and client.our_reply_before == timedelta(hours=2)


def test_a_reply_time_runs_from_the_first_unanswered_message():
    client = only([message(3, hours=0), message(3, hours=4), message(3, "out", hours=6),
                   message(2, hours=6)])
    assert client.our_reply == timedelta(hours=6) and client.their_reply == timedelta(hours=24)


def test_those_gone_quiet_come_first():
    found = clients(weekly(newest=1, client="busy.com") + weekly(newest=30, client="quiet.com"), NOW)
    assert [c.name for c in found] == ["quiet.com", "busy.com"]
