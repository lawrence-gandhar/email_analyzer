"""What the dashboards and the briefing are given about a set of mailboxes. `wiring.py` fills it from the features
that count these things, so nothing is counted a second time here. Each fact names the mailboxes it came from."""

from dataclasses import dataclass, field
from datetime import datetime

# Item kinds
LATE, ESCALATION, UNANSWERED, REPEATED, GAP, UNOWNED = (
    "late_promise", "escalation", "unanswered", "repeated", "gap", "unowned")


@dataclass(frozen=True)
class Client:
    name: str
    mailboxes: tuple[str, ...]
    score: int | None  # health out of 100; None with too little mail
    band: str
    fall: str = ""  # how its feeling fell, empty when it did not
    quiet: bool = False
    slowing: bool = False
    result_id: str = ""  # an email behind the worst of it


@dataclass(frozen=True)
class Opportunity:
    client: str
    mailboxes: tuple[str, ...]
    service: str
    stage: str  # identified | followed_up | proposal_sent | won | lost
    sale_type: str
    first_seen: datetime
    owner: str = ""
    leak: str = ""
    expected: str = ""  # YYYY-MM-DD
    closed_at: datetime | None = None
    quote: str = ""
    result_id: str = ""
    last_seen: datetime | None = None  # the newest sign of it in the mail

    @property
    def open(self) -> bool:
        return self.stage not in ("won", "lost")


@dataclass(frozen=True)
class Item:
    """Something about delivery that needs attention."""

    kind: str
    client: str
    mailboxes: tuple[str, ...]
    text: str  # their words or ours, or what is waiting
    at: datetime
    result_id: str = ""
    due: str = ""


@dataclass(frozen=True)
class Praise:
    client: str
    mailboxes: tuple[str, ...]
    quote: str
    at: datetime
    result_id: str = ""


@dataclass(frozen=True)
class Todo:
    """A next best action still open."""

    client: str
    mailboxes: tuple[str, ...]
    what: str
    due: str
    owner: str = ""
    result_id: str = ""


@dataclass(frozen=True)
class Milestone:
    """A promise or an action with a date on it."""

    client: str
    mailboxes: tuple[str, ...]
    what: str
    due: str  # YYYY-MM-DD
    state: str  # done | due | unconfirmed | overdue
    result_id: str = ""


@dataclass
class Overview:
    clients: list[Client] = field(default_factory=list)
    opportunities: list[Opportunity] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    praise: list[Praise] = field(default_factory=list)
    todos: list[Todo] = field(default_factory=list)
    feeling: list[tuple[str, float | None]] = field(default_factory=list)  # (month, mean score)
    traffic: list[tuple[str, int]] = field(default_factory=list)  # (month, messages)
    milestones: list[Milestone] = field(default_factory=list)
    quiet_after: int = 14  # days without a sign before an opportunity is going quiet

    def of(self, kind: str) -> list[Item]:
        return [item for item in self.items if item.kind == kind]
