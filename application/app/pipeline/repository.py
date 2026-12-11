from datetime import datetime

from service_kit.repository import Repository
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from app.pipeline.models import PipelineResult


class ResultRepository(Repository):
    async def existing_ids(self, mailbox_id: str, message_ids: list[str]) -> set[str]:
        if not message_ids:
            return set()
        rows = await self.find(PipelineResult, PipelineResult.mailbox_id == mailbox_id,
                               PipelineResult.message_id.in_(message_ids))
        return {row.message_id for row in rows}

    async def find_by_hash(self, mailbox_id: str, body_hash: str, analysis_key: str) -> PipelineResult | None:
        """The newest finished result for this exact text in the mailbox, made with the same model and prompts."""
        rows = await self.find(PipelineResult, PipelineResult.mailbox_id == mailbox_id,
                               PipelineResult.body_hash == body_hash, PipelineResult.status == "done",
                               PipelineResult.analysis_key == analysis_key,
                               PipelineResult.summary != "", order=PipelineResult.created_at.desc())
        return rows[0] if rows else None

    async def store(self, rows: list[PipelineResult]) -> None:
        """Each row on its own, so one already stored by a parallel run cannot lose the others."""
        for row in rows:
            try:
                await self.add(row)
            except IntegrityError:
                continue

    async def replace(self, rows: list[PipelineResult]) -> None:
        """Store these as the current results of their emails; what was there before stays as history."""
        for row in rows:
            async with self._sessions.begin() as session:
                await session.execute(update(PipelineResult).where(
                    PipelineResult.mailbox_id == row.mailbox_id, PipelineResult.message_id == row.message_id,
                    PipelineResult.superseded.is_(False)).values(superseded=True))
                session.add(row)

    async def unobserved(self, mailbox_id: str, since: datetime) -> list[PipelineResult]:
        """Analyzed mail received since then whose analysis did not look for observations, oldest first."""
        arrived = func.coalesce(PipelineResult.received_at, PipelineResult.created_at)
        return await self.find(PipelineResult, PipelineResult.mailbox_id == mailbox_id,
                               PipelineResult.superseded.is_(False), PipelineResult.direction == "in",
                               PipelineResult.status == "done", arrived >= since,
                               ~PipelineResult.signals.contains('"observations":'), order=arrived)

    async def history(self, mailbox_id: str, message_id: str) -> list[PipelineResult]:
        """Every analysis of one email, newest first."""
        return await self.find(PipelineResult, PipelineResult.mailbox_id == mailbox_id,
                               PipelineResult.message_id == message_id, order=PipelineResult.created_at.desc())

    async def for_mailboxes(self, mailbox_ids: list[str], direction: str = "") -> list[PipelineResult]:
        if not mailbox_ids:
            return []
        return await self.find(PipelineResult, PipelineResult.mailbox_id.in_(mailbox_ids),
                               PipelineResult.superseded.is_(False),
                               *([PipelineResult.direction == direction] if direction else []),
                               order=PipelineResult.created_at.desc())
