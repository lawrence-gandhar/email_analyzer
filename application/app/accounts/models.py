"""Staff accounts. The Admin has no row: that login comes from the environment."""

from datetime import datetime

from service_kit.columns import created, new_id, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Boolean, DateTime, Text
from sqlalchemy.orm import Mapped, mapped_column

STAFF_ROLE = "staff"
MANAGEMENT_ROLE = "management"  # Staff who also see insights across mailboxes
ROLES = (STAFF_ROLE, MANAGEMENT_ROLE)


class Staff(Base):
    __tablename__ = "staff"

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    username: Mapped[str] = mapped_column(Text, unique=True)
    display_name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    role: Mapped[str] = mapped_column(Text, default=STAFF_ROLE, server_default=STAFF_ROLE)
    # A session holds this stamp. It changes whenever the account is switched on or off or its role changes, so an old session never revives.
    session_stamp: Mapped[str] = mapped_column(Text, default=new_id)
    created_at: Mapped[datetime] = created()
    team: Mapped[str] = mapped_column(Text, default="", server_default="")  # set by the Admin
