"""One saved setting. A key holds a sealed token, never its value."""

from datetime import datetime

from service_kit.columns import updated
from service_kit.db import Base
from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column


class AppSetting(Base):
    __tablename__ = "app_setting"

    id: Mapped[str] = mapped_column(Text, primary_key=True)  # the field name
    value: Mapped[str] = mapped_column(Text, default="")
    sealed_token: Mapped[str] = mapped_column(Text, default="")
    key_id: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = updated()
    updated_by: Mapped[str] = mapped_column(Text, default="")
