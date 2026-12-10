"""Early warnings: each is counted from stored facts and says nothing on thin data."""

from app.actions.risk import flags
from tests.actions.facts import NOW, email, escalation, facts, seen


def kinds(found):
    return [flag.kind for flag in flags(found, NOW)]


def test_nothing_is_claimed_about_a_client_we_know_little_of():
    assert kinds(facts()) == []
    assert kinds(facts(score=75, band="Healthy", emails=[email()])) == []


def test_each_counted_standing_raises_its_own_flag():
    assert kinds(facts(score=40, band="At risk")) == ["at_risk"]
    assert kinds(facts(fall="from +0.50 to -0.20", fall_emails=[email()])) == ["deteriorating"]
    assert kinds(facts(gone_quiet=True)) == ["gone_quiet"]
    assert kinds(facts(slowing=True)) == ["slowing"]


def test_what_they_said_raises_a_flag_that_keeps_the_words():
    found = facts(escalations=[escalation("cancellation_threat")],
                  observations=[seen("trust_concern"), seen("competitor")])
    assert kinds(found) == ["cancellation", "trust", "competitor"]
    assert [flag.evidence[0].quote for flag in flags(found, NOW)] == [
        "quote cancellation_threat", "quote trust_concern", "quote competitor"]


def test_old_words_and_other_escalations_do_not_count():
    found = facts(escalations=[escalation("cancellation_threat", days=100), escalation("formal_complaint")],
                  observations=[seen("trust_concern", days=91)])
    assert kinds(found) == []


def test_a_relationship_that_hangs_on_one_person_is_flagged():
    found = flags(facts(dependency="Only bob@acme.com has written to us.", emails=[email()]), NOW)
    assert [(f.kind, f.warning) for f in found] == [("dependency", "Only bob@acme.com has written to us.")]
