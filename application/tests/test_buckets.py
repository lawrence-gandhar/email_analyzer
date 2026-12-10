"""Which day, week or month a date is counted in."""

from datetime import date

from app.buckets import start, starts


def test_a_date_belongs_to_its_day_its_monday_or_the_first_of_its_month():
    day = date(2026, 6, 10)  # a Wednesday
    assert (start(day, "day"), start(day, "week"), start(day, "month")) == (day, date(2026, 6, 8), date(2026, 6, 1))


def test_every_bucket_of_a_span_is_listed_once_empty_ones_included():
    assert starts(date(2026, 1, 30), date(2026, 3, 1), "month") == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]
    assert starts(date(2026, 6, 10), date(2026, 6, 15), "week") == [date(2026, 6, 8), date(2026, 6, 15)]
    assert starts(date(2026, 6, 10), date(2026, 6, 9), "day") == []
