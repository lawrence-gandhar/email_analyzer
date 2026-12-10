"""The pipeline worked out from what was noticed, what was said and what we sent."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from app.opportunities.pipeline import Decision, Detail, Mail, Signal, build, growth, merge

NOW = datetime(2026, 6, 30, tzinfo=UTC)


def ago(days):
    return NOW - timedelta(days=days)


def signal(service="Cloud migration", days=20, ident="<1>", thread="", kind="service_interest", box="m1", **extra):
    return Signal(box, "acme.com", service, kind, ident, thread or ident, f"r{ident}", f"words {ident}", ago(days),
                  **extra)


def detail(kind, value, ident="<1>", thread="", days=20, expected="", box="m1"):
    return Detail(box, "acme.com", kind, value, ident, thread or ident, ago(days), expected)


def sent(days, thread="<1>", quote=False, box="m1"):
    return Mail(box, thread, "out", "acme.com", ago(days), quote)


def heard(days, thread="<1>", box="m1"):
    return Mail(box, thread, "in", "acme.com", ago(days), False)


def found(signals, details=(), decisions=(), mails=(), days=14):
    return build(signals, details, decisions, mails, days, NOW)


def test_the_azure_example_gives_type_service_and_timeline():
    [only] = found([signal(sale_type="new_project", interest="high")],
                   [detail("timeline", "next quarter", expected="2026-07-01"), detail("budget", "40k"),
                    detail("budget", "99k", ident="<other>")])
    assert (only.service, only.sale_type, only.interest) == ("Cloud migration", "new_project", "high")
    assert (only.timeline, only.expected, only.budget, only.stage) == ("next quarter", "2026-07-01", "40k",
                                                                       "identified")


def test_one_per_client_and_service_however_often_it_comes_up():
    signals = [signal(days=30), signal("cloud MIGRATION", days=10, ident="<2>"), signal("Training", ident="<3>")]
    result = found(signals)
    assert sorted((o.service, len(o.signals)) for o in result) == [("Training", 1), ("cloud MIGRATION", 2)]
    assert len(found(signals + signals)) == 2  # the same evidence again adds nothing
    assert [len(o.signals) for o in found(signals[:1] * 2)] == [1]


def test_a_request_that_names_no_service_joins_the_one_in_its_conversation():
    named, request = signal(), signal("", ident="<1>", kind="request")
    assert [o.service for o in found([named, request])] == ["Cloud migration"]
    later = signal("", ident="<9>", thread="<1>", kind="request")
    assert [o.service for o in found([named, later])] == ["Cloud migration"]
    [alone] = found([signal("", ident="<5>", kind="request")])
    assert alone.service == ""


def test_a_renewal_mention_is_a_renewal_when_no_type_was_suggested():
    [only] = found([signal(kind="renewal", expected="2026-09-01")])
    assert only.sale_type == "renewal" and only.expected == "2026-09-01"


def test_stages_advance_with_a_reply_then_a_quote():
    assert found([signal()], mails=[sent(15, thread="<elsewhere>")])[0].stage == "identified"
    assert found([signal()], mails=[sent(19)])[0].stage == "followed_up"
    assert found([signal()], mails=[sent(19), sent(5, thread="<new>", quote=True)])[0].stage == "proposal_sent"
    assert found([signal()], mails=[sent(25, quote=True)])[0].stage == "identified"  # sent before they asked
    assert found([signal()], mails=[sent(19, box="m2")])[0].stage == "identified"  # another person's mailbox


def test_what_has_leaked():
    assert found([signal(days=15)])[0].leak == "No follow-up"
    assert found([signal(days=14)])[0].leak == ""
    assert found([signal(days=15)], days=30)[0].leak == ""
    assert found([signal(days=40)], mails=[sent(30)])[0].leak == "No follow-up"
    assert found([signal(days=40)], mails=[sent(30), heard(2)])[0].leak == ""  # they are talking to us
    assert found([signal(days=40)], mails=[sent(20, quote=True)])[0].leak == "Proposal unanswered"
    assert found([signal(days=40)], mails=[sent(20, quote=True), heard(18)])[0].leak == ""


def test_what_a_person_decided_is_kept():
    choices = Decision("m1", "acme.com", "cloud migration", owner="bob", sale_type="upsell", expected="2026-12-01")
    [only] = found([signal(sale_type="new_project", expected="2026-07-01")], decisions=[choices])
    assert (only.owner, only.sale_type, only.expected, only.set_type, only.set_expected) == (
        "bob", "upsell", "2026-12-01", True, True)


def test_a_closed_one_stays_and_only_later_mail_starts_another():
    won = Decision("m1", "acme.com", "Cloud migration", stage="won", reason="price", closed_at=ago(10), uuid="u1")
    [closed] = found([signal(days=20)], decisions=[won])
    assert (closed.stage, closed.reason, closed.leak, closed.uuid) == ("won", "price", "", "u1")
    both = found([signal(days=20), signal(days=2, ident="<2>")], decisions=[won])
    assert sorted((o.stage, len(o.signals)) for o in both) == [("identified", 1), ("won", 1)]


def test_a_decision_with_no_evidence_left_shows_nothing():
    assert found([], decisions=[Decision("m1", "acme.com", "Training", stage="won", closed_at=ago(1))]) == []


def test_management_sees_one_row_for_two_peoples_conversations():
    mine = found([signal(days=30)], mails=[sent(29, quote=True), heard(28)])
    theirs = found([signal(days=30, box="m2", ident="<1>"), signal(days=20, box="m2", ident="<2>")])
    [only] = merge(mine + theirs)
    assert (only.stage, only.mailbox_id, len(only.signals), only.leak) == ("proposal_sent", "", 2, "")
    owned = merge([replace(mine[0], owner="bob"), replace(theirs[0], owner="amy")])
    assert owned[0].owner == "amy, bob"


def test_growth_potential_is_counted_from_opportunities():
    assert growth(found([signal(interest="high")])) == "High"
    assert growth(found([signal(), signal("Training", ident="<2>")])) == "High"
    assert growth(found([signal(interest="low")])) == "Medium"
    won = Decision("m1", "acme.com", "Cloud migration", stage="lost", closed_at=ago(1))
    assert growth(found([signal()], decisions=[won])) == "Low"
    assert growth([]) == "Not enough data"


def test_naming_the_service_later_keeps_what_was_decided_before_it_had_a_name():
    request, named = signal("", ident="<1>", kind="request"), signal(days=5, ident="<2>", thread="<1>")
    [only] = found([request, named], decisions=[Decision("m1", "acme.com", "", owner="bob")])
    assert (only.service, only.owner) == ("Cloud migration", "bob")
    won = Decision("m1", "acme.com", "", stage="won", closed_at=ago(10), uuid="u1")
    both = found([request, named], decisions=[won])
    assert sorted((o.service, o.stage) for o in both) == [("", "won"), ("Cloud migration", "identified")]
