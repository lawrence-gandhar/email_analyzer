"""What Staff say about a person at a client. Who they are and what they wrote comes from the mail ledger."""

from datetime import datetime

from service_kit.columns import primary_id, reference_id, updated
from service_kit.db import Base
from sqlalchemy import Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Contact(Base):
    __tablename__ = "contact"
    __table_args__ = (UniqueConstraint("client", "address", name="uq_contact_address"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    client: Mapped[str] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text, default="")  # a key of `pipeline.ROLES`
    influence: Mapped[str] = mapped_column(Text, default="")  # a key of `pipeline.INFLUENCE`
    set_by: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = updated()
