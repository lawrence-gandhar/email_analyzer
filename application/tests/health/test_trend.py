"""Which way a client's feeling is moving, from the scores of their own emails."""

from datetime import date

from app.health.trend import deteriorating, over_time
from tests.health.facts import NOW, email


def test_the_four_week_deployment_example_reads_as_deteriorating():
    weeks = [email(24, 0.8), email(17, -0.2), email(10, -0.6), email(3, -0.5)]
    fall = deteriorating(weeks, NOW)
    assert (fall.days, round(fall.before, 2), round(fall.recent, 2)) == (14, 0.3, -0.55)
    assert [e.result_id for e in fall.emails] == ["r<10@x>", "r<3@x>"]  # the recent ones, lowest first


def test_a_slow_fall_shows_over_28_days():
    emails = [email(d, 0.5) for d in (55, 45, 30)] + [email(d, 0.2) for d in (27, 15, 2)]
    assert deteriorating(emails, NOW).days == 28


def test_thin_data_or_a_small_change_is_not_a_fall():
    assert deteriorating([email(20, 0.9), email(3, -0.9)], NOW) is None  # one email each side
    assert deteriorating([email(24, 0.4), email(17, 0.4), email(10, 0.2), email(3, 0.2)], NOW) is None
    assert deteriorating([email(24, -0.5), email(17, -0.5), email(10, 0.8), email(3, 0.8)], NOW) is None
    assert deteriorating([email(24, None), email(17, None), email(10, -0.9), email(3, -0.9)], NOW) is None


def test_weekly_and_monthly_means_keep_the_empty_buckets():
    points = over_time([email(29, 0.2), email(28, 0.6), email(1, -0.4)], "week", NOW)
    assert (points[0].start, points[0].count, round(points[0].mean, 2)) == (date(2026, 6, 1), 2, 0.4)
    assert [p.mean for p in points[1:-1]] == [None, None, None] and points[-1].mean == -0.4
    assert [p.start.month for p in over_time([email(70, 0.1)], "month", NOW)] == [4, 5, 6]
    assert over_time([], "week", NOW) == []
