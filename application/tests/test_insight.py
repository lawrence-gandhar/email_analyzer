"""The one shape every score, risk and recommendation is shown in."""

from datetime import UTC, datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from app.insight import Evidence, Insight

TEMPLATES = Path(__file__).resolve().parents[1] / "app" / "templates"
SEEN = datetime(2026, 12, 1, tzinfo=UTC)


def render(insight) -> str:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=True)
    return str(env.get_template("insight.html").module.insight_card(insight))


def test_an_insight_shows_why_and_links_to_each_supporting_email():
    text = render(Insight("Acme may leave", reason="They threatened to cancel.", observed_at=SEEN, confidence=0.7,
                          action="Call them.", evidence=[Evidence("abc123", "<1@x>", "We will <cancel>", SEEN)]))
    for part in ("Acme may leave", "They threatened to cancel.", "Call them.", "01 Dec 2026", "70% sure",
                 "AI suggestion", 'href="/insights/email/abc123"', "We will &lt;cancel&gt;"):
        assert part in text
    assert "Counted" not in text


def test_a_counted_fact_has_no_confidence():
    text = render(Insight("3 open escalations", reason="Counted from open loops.", observed_at=SEEN))
    assert "Counted" in text and "% sure" not in text and "AI suggestion" not in text
