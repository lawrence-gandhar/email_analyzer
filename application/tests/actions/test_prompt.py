"""The rules rest on what the model is asked to note."""

from app.promptspec import OBSERVATIONS, rules


def test_the_model_is_asked_for_what_the_rules_read():
    asked = rules("signals", [])
    for kind in ("progress_question", "technical_issue", "appreciation"):
        assert kind in OBSERVATIONS and kind in asked
    assert "topic is a short name for the problem" in asked
    assert "topic is the service it praises" in asked
