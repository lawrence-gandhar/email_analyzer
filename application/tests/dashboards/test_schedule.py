from datetime import UTC, datetime

import pytest

from app.schedule import latest_slot


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize("now, frequency, zone, slot", [
    ("2026-12-10T07:00", "daily", "UTC", "2026-12-10"),
    ("2026-12-10T06:59", "daily", "UTC", "2026-12-09"),
    ("2026-12-10T01:30", "daily", "Asia/Kolkata", "2026-12-10"),  # 07:00 there
    ("2026-12-10T01:29", "daily", "Asia/Kolkata", "2026-12-09"),
    ("2026-12-10T12:00", "weekly", "UTC", "2026-12-07"),  # the Monday before this Thursday
    ("2026-12-07T06:00", "weekly", "UTC", "2026-11-30"),
])
def test_the_latest_time_a_briefing_was_due_in_the_chosen_zone(now, frequency, zone, slot):
    assert latest_slot(at(now), frequency, 7, zone) == slot
