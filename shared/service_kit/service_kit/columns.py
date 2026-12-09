"""Column definitions shared by the modules' tables."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


def primary_id() -> Mapped[int]:
    """The table's own key: a serial integer that never leaves the database layer."""
    return mapped_column(Integer, primary_key=True, autoincrement=True)


def reference_id() -> Mapped[str]:
    """What the application and its URLs call a row. Unique, and no index of its own beyond that."""
    return mapped_column(Text, unique=True, default=new_id)


def owner(table: str) -> Mapped[str]:
    """A reference to the owning row's `uuid`."""
    return mapped_column(Text, ForeignKey(f"{table}.uuid", ondelete="CASCADE"), index=True)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now)


def updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now, onupdate=now)
