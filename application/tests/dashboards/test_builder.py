from datetime import UTC, datetime, timedelta

from app.dashboards.builder import build, shown
from app.dashboards.facts import (ESCALATION, LATE, UNANSWERED, Client, Item, Opportunity, Overview, Praise, Todo)

NOW = datetime(2026, 12, 10, 7, tzinfo=UTC)
SINCE = NOW - timedelta(days=1)


def of(sections, key):
    return next(section for section in sections if section["key"] == key)["lines"]


def test_nothing_to_say_gives_every_section_empty():
    sections = build(Overview(), SINCE, NOW)
    assert [s["key"] for s in sections] == ["risks", "opportunities", "actions", "good", "management"]
    assert not any(s["lines"] for s in sections)


def test_each_fact_lands_in_its_section_with_its_client_words_and_mailboxes():
    overview = Overview(
        clients=[Client("acme.com", ("m1", "m2"), 40, "At risk", result_id="r1"),
                 Client("calm.com", ("m1",), 90, "Healthy"),
                 Client("bolt.com", ("m2",), None, "", fall="from +0.40 to -0.20", quiet=True)],
        opportunities=[Opportunity("acme.com", ("m1",), "Cloud", "identified", "upsell", NOW - timedelta(hours=2)),
                       Opportunity("old.com", ("m1",), "Web", "identified", "", NOW - timedelta(days=9), owner="al"),
                       Opportunity("win.com", ("m1",), "SEO", "won", "", NOW - timedelta(days=30),
                                   closed_at=NOW - timedelta(hours=3))],
        items=[Item(UNANSWERED, "acme.com", ("m1",), "Where is it?", NOW - timedelta(days=2)),
               Item(ESCALATION, "bolt.com", ("m2",), "we will cancel", NOW - timedelta(days=1)),
               Item(LATE, "acme.com", ("m1",), "report by Friday", NOW, due="2026-12-01")],
        praise=[Praise("calm.com", ("m1",), "great work", NOW - timedelta(hours=1)),
                Praise("calm.com", ("m1",), "old thanks", NOW - timedelta(days=5))],
        todos=[Todo("acme.com", ("m1",), "Hold a review.", "2026-12-12")])
    sections = build(overview, SINCE, NOW)
    risks = [(line["client"], line["text"]) for line in of(sections, "risks")]
    assert ("acme.com", "At risk: health 40 of 100.") in risks
    assert ("bolt.com", "Feeling fell from +0.40 to -0.20.") in risks and ("bolt.com", "Gone quiet.") in risks
    assert not [client for client, _ in risks if client == "calm.com"]
    assert [line["client"] for line in of(sections, "opportunities")] == ["acme.com"]  # old.com is not new
    assert {line["text"] for line in of(sections, "actions")} == {"Hold a review. Due 2026-12-12."}
    assert [line["quote"] for line in of(sections, "good")] == ["great work", ""]  # the praise, then the win
    management = [line["text"] for line in of(sections, "management")]
    assert "Escalation open." in management and "Promise overdue since 2026-12-01." in management
    assert "Cloud opportunity has no owner." in management
    assert of(sections, "risks")[0]["mailboxes"] == ["m1", "m2"]


def test_a_line_is_shown_only_when_every_mailbox_behind_it_may_be_read():
    sections = build(Overview(clients=[Client("acme.com", ("m1", "m2"), 40, "At risk")],
                              praise=[Praise("b.com", ("m1",), "thanks", NOW)]), SINCE, NOW)
    seen = shown(sections, {"m1"})
    assert not of(seen, "risks") and len(of(seen, "good")) == 1
