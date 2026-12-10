"""Rows of open loops. Nothing is ever deleted."""

from service_kit.repository import Repository

from app.loops.models import OPEN, OpenLoop


class LoopRepository(Repository):
    async def for_message(self, mailbox_id: str, message_id: str) -> list[OpenLoop]:
        return await self.find(OpenLoop, OpenLoop.mailbox_id == mailbox_id, OpenLoop.message_id == message_id)

    async def in_status(self, mailbox_ids: list[str], status: str) -> list[OpenLoop]:
        if not mailbox_ids:
            return []
        return await self.find(OpenLoop, OpenLoop.mailbox_id.in_(mailbox_ids), OpenLoop.status == status)

    async def closed(self, mailbox_ids: list[str]) -> list[OpenLoop]:
        if not mailbox_ids:
            return []
        return await self.find(OpenLoop, OpenLoop.mailbox_id.in_(mailbox_ids), OpenLoop.status != OPEN,
                               order=OpenLoop.closed_at.desc())
