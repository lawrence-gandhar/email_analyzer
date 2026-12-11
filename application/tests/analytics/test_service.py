"""Emails count once, money counts every analysis, and a total says when it is incomplete."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from app.analytics.service import AnalyticsService, UsageRow, grouped, mix, tokens_by_task
from app.analytics.view import days_of, nice, notes

NOW = datetime(2026, 5, 10, 12, tzinfo=UTC)
ROW = UsageRow("alice", "m1", "Support", "<1>", "done", False, "model-a", 100, 20, Decimal("0.5"), False,
               '{"tasks": {"summary": {"input_tokens": 100, "output_tokens": 20}}}', "negative", "billing", NOW)


def report(rows, days=7):
    async def reader(since, owner):
        return [row for row in rows if (since is None or row.created_at >= since) and owner in (None, row.owner)]

    return asyncio.run(AnalyticsService(reader, lambda: NOW).report(days))


def test_a_rerun_adds_spend_but_not_another_email():
    found = report([ROW, replace(ROW, superseded=True)]).totals
    assert (found.emails, found.analyses, found.input_tokens, found.cost) == (1, 2, 200, Decimal("1.0"))
    assert found.per_email == Decimal("1.0")


def test_what_was_not_recorded_is_counted_and_said():
    found = report([replace(ROW, input_tokens=None, output_tokens=None, cost=None), replace(ROW, cost=None)]).totals
    assert (found.without_tokens, found.without_cost) == (1, 1)
    assert len(notes(found)) == 2


def test_each_day_of_the_range_is_there_and_older_analyses_are_left_out():
    old = replace(ROW, message_id="<2>", created_at=datetime(2026, 4, 1, tzinfo=UTC))
    seven = report([ROW, old])
    assert len(seven.buckets) == 7 and seven.totals.emails == 1 and seven.buckets[-1].spend == Decimal("0.5")
    everything = report([ROW, old], days=None)
    assert everything.totals.emails == 2 and len(everything.buckets) == 40


def test_a_long_span_is_shown_by_month():
    old = replace(ROW, created_at=datetime(2025, 11, 3, tzinfo=UTC))
    buckets = report([ROW, old], days=None).buckets
    assert [b.start.month for b in buckets] == [11, 12, 1, 2, 3, 4, 5] and all(b.monthly for b in buckets)


def test_groups_tasks_and_mixes():
    other = replace(ROW, mailbox_name="Sales", cost=Decimal(2), sentiment="positive", status="failed")
    assert [name for name, _ in grouped([ROW, other], lambda r: r.mailbox_name)] == ["Sales", "Support"]
    assert tokens_by_task([ROW, replace(ROW, prompts="broken")]) == {"sentiment": 0, "category": 0, "summary": 120,
                                                                          "signals": 0, "promises": 0}
    assert mix([ROW, other], "sentiment") == [("negative", 1)]  # a failed result is not a finding


def test_a_checked_reply_costs_money_but_is_not_an_email_processed():
    reply = replace(ROW, message_id="<mine>", sent=True)
    found = report([ROW, reply])
    assert (found.totals.emails, found.totals.analyses, found.totals.cost) == (1, 2, Decimal("1.0"))
    assert found.buckets[-1].emails == 1


def test_range_choices_and_round_axis_tops():
    assert days_of("all") == ("all", None) and days_of("nonsense") == ("30", 30)
    assert (nice(3, 2), nice(41, 2), nice(0, 2)) == (4, 80, 2)


def test_sent_mail_is_left_out_of_the_sentiment_and_category_charts():
    ours = replace(ROW, message_id="<mine>", sent=True, sentiment="positive", category="sales")
    found = report([ROW, ours]).rows
    assert mix(found, "sentiment") == [("negative", 1)] and mix(found, "category") == [("billing", 1)]
