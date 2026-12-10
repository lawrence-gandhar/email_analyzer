"""What is known about one client in one mailbox, as the warnings and rules read it. `wiring.py` fills it."""

from dataclasses import dataclass
from datetime import datetime

from app.insight import Evidence


@dataclass(frozen=True)
class Seen:
    """One observation."""

    kind: str
    topic: str
    value: str
    note: str
    quote: str
    result_id: str
    message_id: str
    at: datetime


@dataclass(frozen=True)
class Email:
    """An analyzed email from the client."""

    result_id: str
    message_id: str
    quote: str
    at: datetime


@dataclass(frozen=True)
class Escalation:
    subtype: str
    quote: str
    result_id: str
    message_id: str
    at: datetime
    open: bool


@dataclass(frozen=True)
class Facts:
    mailbox_id: str
    client: str
    owner: str = ""  # who the mailbox belongs to
    last_in: datetime | None = None
    last_out: datetime | None = None  # empty when we never wrote to them from this mailbox
    observations: tuple[Seen, ...] | list[Seen] = ()
    emails: tuple[Email, ...] | list[Email] = ()
    escalations: tuple[Escalation, ...] | list[Escalation] = ()
    score: int | None = None
    band: str = ""
    fall: str = ""  # "from +0.50 to -0.20" while their feeling is falling
    fall_emails: tuple[Email, ...] | list[Email] = ()
    gone_quiet: bool = False
    slowing: bool = False
    proposal_at: datetime | None = None  # when a proposal nothing has been heard about was sent
    proposal_emails: tuple[Email, ...] | list[Email] = ()
    dependency: str = ""  # how the relationship hangs on one person, when it does


def evidence(item: Seen | Email | Escalation) -> Evidence:
    return Evidence(item.result_id, item.message_id, item.quote, item.at)
