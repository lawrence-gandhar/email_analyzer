"""Rows of next best actions."""

from service_kit.repository import Repository

from app.actions.models import Action


class ActionRepository(Repository):
    async def of(self, mailbox_ids: list[str], *where) -> list[Action]:
        """Oldest first."""
        return await self.find(Action, Action.mailbox_id.in_(mailbox_ids), *where, order=Action.id)
