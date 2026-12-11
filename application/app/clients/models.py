"""A Staff user's client, its addresses, and what is held of it while it is removed."""

from datetime import datetime, timedelta

from service_kit.columns import created, owner, primary_id, reference_id, updated
from service_kit.db import Base
from sqlalchemy import DateTime, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

ACTIVE, INACTIVE, REMOVED, PURGED = "active", "inactive", "removed", "purged"
UNITS = ("minutes", "hours", "days")
DEFAULT_AMOUNT, DEFAULT_UNIT = 20, "days"
SHORTEST, LONGEST = timedelta(minutes=1), timedelta(days=365)


class Client(Base):
    __tablename__ = "client"
    __table_args__ = (UniqueConstraint("owner_username", "name", name="uq_client_name"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    name: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default=ACTIVE)
    retention_amount: Mapped[int] = mapped_column(Integer, default=DEFAULT_AMOUNT)
    retention_unit: Mapped[str] = mapped_column(Text, default=DEFAULT_UNIT)  # one of UNITS
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    purge_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    bookmarks: Mapped[str] = mapped_column(Text, default="{}")  # JSON: where each mailbox stood when it went off
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()

    @property
    def retention(self) -> timedelta:
        return timedelta(**{self.retention_unit: self.retention_amount})


class ClientEmail(Base):
    __tablename__ = "client_email"
    __table_args__ = (UniqueConstraint("owner_username", "address", name="uq_client_email_address"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    client_id: Mapped[str] = owner("client")
    owner_username: Mapped[str] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text)  # bare and lower case


class ClientTrash(Base):
    """One row taken out of another table when a client was removed, kept so that it can be put back."""

    __tablename__ = "client_trash"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    client_id: Mapped[str] = owner("client")
    mailbox_id: Mapped[str] = mapped_column(Text, default="")  # empty for a row of no one mailbox
    table_name: Mapped[str] = mapped_column(Text)
    row: Mapped[str] = mapped_column(Text)  # JSON


class IgnoreRule(Base):
    """Senders one Staff user never wants read, in any of their mailboxes."""

    __tablename__ = "ignore_rule"
    __table_args__ = (UniqueConstraint("owner_username", "kind", "value", name="uq_ignore_rule_value"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    owner_username: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str] = mapped_column(Text)  # address | domain | pattern
    value: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
