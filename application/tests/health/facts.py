"""Builders for client facts, dated relative to one fixed day."""

from datetime import UTC, datetime, timedelta

from app.health.facts import ClientFacts, EmailFact, LoopFact, MessageFact

NOW = datetime(2026, 6, 30, tzinfo=UTC)


def ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def email(days: float, score: float | None, ident: str = "") -> EmailFact:
    ident = ident or f"<{days}@x>"
    return EmailFact(f"r{ident}", ident, ago(days), f"about {ident}", "neutral", score, quote=f"said {ident}")


def message(days: float, direction: str = "in", thread: str = "") -> MessageFact:
    return MessageFact(thread or f"<{days}@x>", direction, ago(days))


def facts(emails=(), messages=()) -> ClientFacts:
    return ClientFacts("acme.com", list(messages), list(emails))


def loop(kind: str, state: str, days: float = 20) -> LoopFact:
    return LoopFact(f"r{kind}{state}{days}", kind, "", "", f"{state} {kind}", ago(days), "open", state=state,
                    message_id=f"<{days}@x>")
