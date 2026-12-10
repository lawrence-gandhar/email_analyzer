"""Builders for what is known about one client of one mailbox, dated relative to a fixed day."""

from datetime import UTC, datetime, timedelta

from app.actions.facts import Email, Escalation, Facts, Seen

NOW = datetime(2026, 6, 30, tzinfo=UTC)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def facts(**values) -> Facts:
    return Facts("m1", "acme.com", **values)


def seen(kind: str, days: float = 5, topic: str = "", n: int = 0) -> Seen:
    ident = f"<{kind}{days}{n}@x>"
    return Seen(kind, topic, "", f"note {kind}", f"quote {kind}", f"r{ident}", ident, ago(days))


def email(days: float = 5) -> Email:
    return Email(f"r{days}", f"<{days}@x>", f"said {days}", ago(days))


def escalation(subtype: str = "formal_complaint", days: float = 3, open_: bool = True) -> Escalation:
    return Escalation(subtype, f"quote {subtype}", f"r{subtype}", f"<{subtype}{days}@x>", ago(days), open_)
