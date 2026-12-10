"""When a briefing falls due: every day, or every Monday, at the Admin's hour in the Admin's time zone."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, available_timezones

DAILY, WEEKLY = "daily", "weekly"
FREQUENCIES = {DAILY: "Daily", WEEKLY: "Weekly, on Mondays"}
DAYS = {DAILY: 1, WEEKLY: 7}  # how far back "new" reaches
HOUR, ZONE = 7, "UTC"  # until the Admin chooses
TASK = "briefing.build_due"
EVERY_MINUTES = 15


def known_zone(name: str) -> bool:
    return name in available_timezones()


def latest_slot(now: datetime, frequency: str, hour: int, zone: str) -> str:
    """The date of the last time a briefing was due, which names that briefing."""
    local = now.astimezone(ZoneInfo(zone))
    day = local.date() if local.hour >= hour else local.date() - timedelta(days=1)
    if frequency == WEEKLY:
        day -= timedelta(days=day.weekday())
    return day.isoformat()
