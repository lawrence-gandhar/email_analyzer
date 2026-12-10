"""One saved setting. A key holds a sealed token, never its value."""

from datetime import datetime

from service_kit.columns import primary_id, updated
from service_kit.db import Base
from sqlalchemy import Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class AppSetting(Base):
    __tablename__ = "app_setting"

    id: Mapped[str] = mapped_column(Text, primary_key=True)  # the field name
    value: Mapped[str] = mapped_column(Text, default="")
    sealed_token: Mapped[str] = mapped_column(Text, default="")
    key_id: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = updated()
    updated_by: Mapped[str] = mapped_column(Text, default="")


class ClientTarget(Base):
    """A client whose reply target is not the general one."""

    __tablename__ = "client_target"
    __table_args__ = (UniqueConstraint("client", name="uq_client_target_client"),)

    id: Mapped[int] = primary_id()
    client: Mapped[str] = mapped_column(Text)  # a domain, or an address at a free-mail provider
    reply_hours: Mapped[int] = mapped_column(Integer)
    set_by: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = updated()
