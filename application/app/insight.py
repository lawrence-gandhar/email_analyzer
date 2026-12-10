"""The one shape every score, risk and recommendation is shown in, so "why" and "show me the email" work the same
everywhere. Shown by `templates/insight.html`."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Evidence:
    result_id: str  # the analysis whose email the quote is in
    message_id: str
    quote: str
    date: datetime | None = None


@dataclass(frozen=True)
class Insight:
    statement: str
    reason: str
    observed_at: datetime
    confidence: float | None = None  # 0 to 1 for an AI suggestion; None for a counted fact
    action: str = ""
    evidence: Sequence[Evidence] = ()
