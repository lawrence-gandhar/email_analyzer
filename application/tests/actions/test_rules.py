"""One test for each of the eight rules: when it speaks and when it stays silent."""

from app.actions.rules import RULES, raised
from tests.actions.facts import NOW, ago, email, escalation, facts, seen


def found(known):
    return {item.rule.key: item for item in raised(known, NOW)}


def test_there_are_eight_rules_with_the_agreed_deadlines():
    assert {rule.key: rule.due_days for rule in RULES} == {
        "status_update": 7, "progress_review": 7, "expand_service": 14, "initiative": 14, "dissatisfaction": 2,
        "proposal": 2, "root_cause": 7, "engagement": 14}


def test_a_status_update_after_15_days_without_our_mail():
    quiet = facts(last_out=ago(16), last_in=ago(4), emails=[email(4)])
    item = found(quiet)["status_update"]
    assert "16 days" in item.reason and item.evidence[0].quote == "said 4" and item.at == ago(4)
    assert "status_update" not in found(facts(last_out=ago(15), last_in=ago(4), emails=[email(4)]))
    # We never write to them, or the conversation ended long ago.
    assert "status_update" not in found(facts(last_in=ago(4), emails=[email(4)]))
    assert "status_update" not in found(facts(last_out=ago(120), last_in=ago(100), emails=[email(100)]))


def test_a_progress_review_after_three_emails_asking():
    asking = [seen("progress_question", days=day) for day in (2, 20, 40)]
    assert len(found(facts(observations=asking))["progress_review"].evidence) == 3
    assert "progress_review" not in found(facts(observations=asking[:2]))
    assert "progress_review" not in found(facts(observations=[*asking[:2], seen("progress_question", days=95)]))
    twice_in_one_email = [asking[0], asking[0], asking[1]]
    assert "progress_review" not in found(facts(observations=twice_in_one_email))


def test_praise_that_names_a_service_is_worth_building_on():
    item = found(facts(observations=[seen("appreciation", topic="Support")]))["expand_service"]
    assert "Support" in item.reason
    assert "expand_service" not in found(facts(observations=[seen("appreciation")]))


def test_a_planned_initiative_starts_a_discussion():
    assert "initiative" in found(facts(observations=[seen("future_initiative")]))
    assert "initiative" not in found(facts(observations=[seen("future_initiative", days=91)]))


def test_dissatisfaction_asks_for_a_management_conversation():
    assert "dissatisfaction" in found(facts(escalations=[escalation()]))
    assert "dissatisfaction" not in found(facts(escalations=[escalation(open_=False)]))
    assert "dissatisfaction" in found(facts(fall="from +0.50 to -0.20", fall_emails=[email()]))
    assert "dissatisfaction" in found(facts(observations=[seen("confidence_down", days=29)]))
    assert "dissatisfaction" not in found(facts(observations=[seen("confidence_down", days=31)]))


def test_a_proposal_nothing_was_heard_about():
    sent = facts(proposal_at=ago(8), proposal_emails=[email(10)])
    item = found(sent)["proposal"]
    assert item.at == ago(8) and item.evidence[0].quote == "said 10"
    assert "proposal" not in found(facts(proposal_at=ago(6), proposal_emails=[email(10)]))


def test_the_same_technical_issue_three_times():
    same = [seen("technical_issue", days=day, topic=topic)
            for day, topic in ((2, "Login"), (20, "login"), (40, "Login"))]
    assert "login" in found(facts(observations=same))["root_cause"].reason.casefold()
    other = [*same[:2], seen("technical_issue", days=40, topic="Backups")]
    assert "root_cause" not in found(facts(observations=other))


def test_an_unmet_need_may_be_a_new_engagement():
    assert "engagement" in found(facts(observations=[seen("unmet_requirement")]))
    assert found(facts()) == {}


def test_a_fall_is_shown_by_its_most_negative_emails():
    worst_first = [email(40), email(30), email(20), email(2)]
    item = found(facts(fall="from +0.50 to -0.20", fall_emails=worst_first))["dissatisfaction"]
    assert [e.quote for e in item.evidence] == ["said 40", "said 30", "said 20"] and item.at == ago(2)
    assert item.reason == "Their sentiment fell from +0.50 to -0.20."
