"""What the delivery pages show. `wiring.py` fills it from the ledger, the loops and the observations."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Wait:
    """A time a client waited on us."""

    client: str
    mailbox_id: str
    since: datetime
    waited: timedelta
    messages: int  # how many they sent before we answered
    answered: bool
    result_id: str = ""  # empty when their email was not analyzed
    subject: str = ""


@dataclass(frozen=True)
class Item:
    """A promise or an ask, and how it stands."""

    loop_id: str
    client: str
    mailbox_id: str
    kind: str  # escalation | question | promise | opportunity
    subtype: str
    quote: str
    due: str
    state: str
    owner: str
    result_id: str
    opened_at: datetime
    note: str = ""  # what was asked or promised, in the AI's words


@dataclass(frozen=True)
class Gap:
    """What a client expected beside what we promised in the same conversation."""

    client: str
    mailbox_id: str
    expected: str
    expected_result: str
    date: datetime
    promised: str  # empty when we promised nothing
    promised_result: str
    due: str
    state: str
    level: str  # High | Medium | Low, or empty while it is not due yet


@dataclass
class Report:
    unanswered: list[Wait] = field(default_factory=list)
    delayed: list[Wait] = field(default_factory=list)
    repeated: list[Wait] = field(default_factory=list)
    promises: list[Item] = field(default_factory=list)
    asks: list[Item] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    unowned: list[Item] = field(default_factory=list)
    unjudged: int = 0  # mailboxes with no sent mail recorded
