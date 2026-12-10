from service_kit.repository import Repository

from app.mailboxes.models import Mailbox


class MailboxRepository(Repository):
    async def owned(self, username: str, mailbox_id: str) -> Mailbox | None:
        found = await self.find(Mailbox, Mailbox.uuid == mailbox_id, Mailbox.owner_username == username)
        return found[0] if found else None

    async def all_owned(self, username: str) -> list[Mailbox]:
        return await self.find(Mailbox, Mailbox.owner_username == username, order=Mailbox.created_at)

    async def others_private(self, username: str) -> list[Mailbox]:
        return await self.find(Mailbox, Mailbox.owner_username != username, Mailbox.private.is_(True))

    async def others_not_private(self, username: str) -> list[Mailbox]:
        return await self.find(Mailbox, Mailbox.owner_username != username, Mailbox.private.is_(False),
                               order=Mailbox.created_at)
