from service_kit.repository import Repository
from sqlalchemy.exc import IntegrityError

from app.pipeline.models import PipelineResult


class ResultRepository(Repository):
    async def existing_ids(self, mailbox_id: str, message_ids: list[str]) -> set[str]:
        if not message_ids:
            return set()
        rows = await self.find(PipelineResult, PipelineResult.mailbox_id == mailbox_id,
                               PipelineResult.message_id.in_(message_ids))
        return {row.message_id for row in rows}

    async def find_by_hash(self, mailbox_id: str, body_hash: str) -> PipelineResult | None:
        """The newest finished result for this exact text in the mailbox, if one has a summary to reuse."""
        rows = await self.find(PipelineResult, PipelineResult.mailbox_id == mailbox_id,
                               PipelineResult.body_hash == body_hash, PipelineResult.status == "done",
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
        """Store these, taking the place of any already stored for the same emails."""
        for row in rows:
            await self.remove(PipelineResult, PipelineResult.mailbox_id == row.mailbox_id,
                              PipelineResult.message_id == row.message_id)
            await self.add(row)

    async def for_mailboxes(self, mailbox_ids: list[str]) -> list[PipelineResult]:
        if not mailbox_ids:
            return []
        return await self.find(PipelineResult, PipelineResult.mailbox_id.in_(mailbox_ids),
                               order=PipelineResult.created_at.desc())
