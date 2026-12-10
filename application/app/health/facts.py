"""What is known about one client, as the trend, the score and the client page read it. `wiring.py` fills it."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class MessageFact:
    """One line of the mail ledger. `mailbox_id` is empty: across mailboxes a conversation is its thread."""

    thread_key: str
    direction: str  # in | out
    sent_at: datetime
    mailbox_id: str = ""


@dataclass(frozen=True)
class EmailFact:
    """An analyzed email from the client."""

    result_id: str
    message_id: str
    date: datetime
    subject: str
    label: str
    score: float | None
    summary: str = ""
    quote: str = ""  # the first words the AI quoted as showing the feeling


@dataclass(frozen=True)
class LoopFact:
    result_id: str
    kind: str  # escalation | question | promise | opportunity
    subtype: str
    note: str
    quote: str
    opened_at: datetime
    status: str
    state: str = ""  # how a promise or an ask stands, as `loops/fulfilment.py` words it
    message_id: str = ""


@dataclass(frozen=True)
class SeenFact:
    """One observation."""

    result_id: str
    message_id: str
    kind: str
    value: str
    topic: str
    note: str
    quote: str
    date: datetime


@dataclass
class ClientFacts:
    client: str
    messages: list[MessageFact] = field(default_factory=list)
    emails: list[EmailFact] = field(default_factory=list)
    loops: list[LoopFact] = field(default_factory=list)
    observations: list[SeenFact] = field(default_factory=list)
