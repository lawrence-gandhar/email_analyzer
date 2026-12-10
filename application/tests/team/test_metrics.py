"""One test for each figure: what one person did, from the mail and loops of their own mailboxes."""

from datetime import UTC, datetime, timedelta

from app.team.metrics import Loop, Mail, Person, figures, together

NOW = datetime(2026, 6, 30, tzinfo=UTC)


def ago(days):
    return NOW - timedelta(days=days)


def mail(days, direction="in", thread="t", here=True, box="m1"):
    return Mail(box, thread, direction, ago(days), direction == "out" and here)


def loop(kind="question", days=5, due="", open_=True):
    return Loop(kind, ago(days), due, open_)


def one(**values):
    return figures(Person("alice", **values), NOW)


def test_how_long_a_client_waits_for_our_reply():
    found = one(mails=[mail(10), mail(9.5, "out"), mail(5, thread="u"), mail(3, "out", "u")])
    assert found.reply == timedelta(days=1.25) and found.replies == 2


def test_writing_first_or_again_is_proactive_and_answering_is_reactive():
    found = one(mails=[mail(20, "out", "first"), mail(19, thread="first"), mail(18, "out", "first"),
                       mail(17, "out", "first")])
    assert (found.sent, found.proactive, found.reactive) == (3, 2, 1)


def test_what_a_colleague_sent_is_not_counted_as_ones_own():
    found = one(mails=[mail(10), mail(9, "out", here=False)])
    assert (found.sent, found.proactive, found.reactive, found.reply) == (None, None, None, None)


def test_older_mail_is_not_counted():
    assert one(mails=[mail(100, "out"), mail(1, "out", "u")]).sent == 1


def test_what_is_waiting_overdue_and_escalated():
    found = one(loops=[loop(), loop("promise", due="2026-06-01"), loop("promise", due="2026-07-30"),
                       loop("escalation", open_=False), loop("escalation", days=100)])
    assert (found.waiting, found.overdue, found.escalations) == (4, 1, 1)


def test_appreciation_in_the_last_90_days():
    assert one(appreciation=[ago(3), ago(95)]).appreciation == 1


def test_a_team_adds_up_what_its_people_did():
    alice = Person("alice", mails=[mail(10), mail(9, "out")], appreciation=[ago(1)])
    carl = Person("carl", mails=[mail(8, box="m2"), mail(5, "out", box="m2")], loops=[loop()])
    nobody = Person("dan")
    found = together([alice, carl, nobody], NOW)
    assert (found.sent, found.reactive, found.waiting, found.appreciation) == (2, 2, 1, 1)
    assert found.reply == timedelta(days=2)
