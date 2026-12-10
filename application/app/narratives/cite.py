"""Numbered facts go in; only statements that name one of those numbers come out."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Fact:
    """One thing the model may use. `sources` are the `(mailbox_id, message_id)` copies of the email it came from,
    and is empty for a figure counted from many."""

    text: str
    result_id: str = ""  # the analysis to open
    sources: tuple[tuple[str, str], ...] = ()


def numbered(facts: list[Fact]) -> str:
    return "\n".join(f"{number}. {fact.text}" for number, fact in enumerate(facts, 1))


def keep(statements: list[dict], count: int) -> list[dict]:
    """A statement citing nothing, or a number that was never given, is dropped."""
    return [s for s in statements
            if s["text"].strip() and s["cites"] and all(1 <= number <= count for number in s["cites"])]
