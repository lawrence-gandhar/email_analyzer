"""What the pipeline pages show beside the opportunities. `wiring.py` fills it."""

from dataclasses import dataclass, field
from datetime import datetime

from app.opportunities.pipeline import Opportunity


@dataclass(frozen=True)
class Mention:
    """Another supplier named by a client."""

    name: str
    service: str
    client: str
    note: str  # why they look at it
    quote: str
    result_id: str
    at: datetime


@dataclass
class Report:
    opportunities: list[Opportunity] = field(default_factory=list)
    competitors: list[Mention] = field(default_factory=list)
    quiet: set[str] = field(default_factory=set)  # clients gone quiet
