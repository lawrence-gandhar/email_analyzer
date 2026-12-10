"""Every wording a prompt has had. Rows are only ever added, so a result can always be traced to its text."""

from datetime import datetime

from service_kit.columns import created, primary_id, reference_id
from service_kit.db import Base
from sqlalchemy import Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

SYSTEM = ""  # the mailbox_id of the Admin's prompts, which apply to every mailbox without its own


class PromptVersion(Base):
    __tablename__ = "prompt_version"
    __table_args__ = (UniqueConstraint("task", "mailbox_id", "version", name="uq_prompt_version_number"),)

    id: Mapped[int] = primary_id()
    uuid: Mapped[str] = reference_id()
    task: Mapped[str] = mapped_column(Text)  # sentiment | category | summary
    mailbox_id: Mapped[str] = mapped_column(Text, default=SYSTEM, index=True)
    version: Mapped[int] = mapped_column(Integer)  # counts from 1 for each task and scope
    instructions: Mapped[str] = mapped_column(Text, default="")  # empty: the mailbox uses the system prompt again
    created_by: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
