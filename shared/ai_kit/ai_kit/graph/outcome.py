"""What happened to one item of a batch, and how many workers' outcomes are gathered without overwriting."""

from typing import Literal, NotRequired, TypedDict


class Outcome(TypedDict):
    item_id: str
    status: Literal["done", "failed", "skipped"]
    code: str  # the failure code; empty unless failed
    detail: NotRequired[str]  # what happened, in plain words
    attempts: NotRequired[int]  # tries made, when more than one


def collect(left: list[Outcome], right: list[Outcome]) -> list[Outcome]:
    """Everything in `left` and `right`, one outcome per item; a later outcome for an item replaces its earlier one."""
    merged = {outcome["item_id"]: outcome for outcome in left}
    for outcome in right:
        merged[outcome["item_id"]] = outcome
    return list(merged.values())


class Skip(Exception):
    """Raised by a step when its item no longer exists: the item is skipped, not failed."""
