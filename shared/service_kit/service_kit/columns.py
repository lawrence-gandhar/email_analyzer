"""Column definitions shared by the modules' tables."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


def primary_id() -> Mapped[str]:
    return mapped_column(Text, primary_key=True, default=new_id)


def owner(table: str) -> Mapped[str]:
    return mapped_column(Text, ForeignKey(f"{table}.id", ondelete="CASCADE"), index=True)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now)


def updated() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now, onupdate=now)
