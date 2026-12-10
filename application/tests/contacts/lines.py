"""Builders for ledger lines as the contacts logic reads them, dated relative to a fixed day."""

from datetime import UTC, datetime, timedelta

from app.contacts.pipeline import Line

NOW = datetime(2026, 6, 30, tzinfo=UTC)


def line(n: int, days: float = 10, direction: str = "in", who: str = "bob@acme.com", to=(), owner: str = "alice",
         score=None, read: bool = True, client: str = "acme.com") -> Line:
    incoming = direction == "in"
    return Line(owner, client, f"<{n}@x>", f"<{n}@x>", direction, NOW - timedelta(days=days),
                who if incoming else "", tuple(to), read, score)
