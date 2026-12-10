"""What the client page offers as proof."""

from dataclasses import replace

from app.health.page import fall_insight
from app.health.score import score
from app.health.service import Standing
from app.health.trend import deteriorating
from tests.health.facts import NOW, email, facts


def test_only_words_quoted_from_an_email_are_shown_as_evidence_of_a_fall():
    emails = [email(24, 0.8), email(17, 0.6), replace(email(10, -0.9), quote=""), email(3, -0.5)]
    client = facts(emails)
    standing = Standing(client, score(client, NOW), deteriorating(emails, NOW), False, False)
    assert [proof.quote for proof in fall_insight(standing, NOW).evidence] == ["said <3@x>"]
