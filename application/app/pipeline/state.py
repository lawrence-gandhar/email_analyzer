"""The state of one email as it moves through its subgraph."""

import operator
from typing import Annotated, TypedDict

from ai_kit.graph.outcome import Outcome, collect


class EmailState(TypedDict, total=False):
    raw: dict  # a RawEmail as a dict
    item_id: str  # the message id, which names the email in outcomes
    subject: str
    body: str  # what the sender newly wrote
    quoted: str  # the earlier messages the mail carried, set aside
    body_hash: str
    reused: dict  # results already stored for the same text; the AI steps use them instead of asking the model
    sentiment: dict
    category: dict
    summary: str
    signals: dict  # frustration, escalations, questions and opportunities; for a sent reply, promises
    usage: Annotated[dict, operator.or_]  # task -> the tokens its model calls used
    failed: Annotated[bool, operator.or_]
    outcomes: Annotated[list[Outcome], collect]
