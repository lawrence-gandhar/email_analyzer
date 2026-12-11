"""What the companion app sends. See companion_app/docs/api.md."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal

from msgspec import Meta

BATCH_LIMIT = 10
MAX_TEXT = 1_000_000  # characters of text, and of HTML
MAX_BATCH_BYTES = 10 * 1024 * 1024


@dataclass
class Incoming:
    folder: Literal["inbox", "sent"]
    message_id: Annotated[str, Meta(min_length=1, max_length=1000)]
    subject: str = ""
    sender: str = ""
    to: list[str] = field(default_factory=list)
    cc: list[str] = field(default_factory=list)
    date: datetime | None = None
    in_reply_to: str = ""
    references: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)  # file names only
    automated: bool = False
    text: str | None = None
    html: str | None = None


@dataclass
class Batch:
    messages: list[Incoming]


@dataclass(frozen=True)
class Received:
    accepted: int = 0
    matched: int = 0
    duplicates: int = 0


@dataclass
class SyncDone:
    sent: int = 0
    matched: int = 0
    failed: int = 0
    duration_ms: int = 0
