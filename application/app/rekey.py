"""Moves what is already stored under the right client when the list changes."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import mailrules
from app.actions.models import OPEN, Action
from app.clients.models import ACTIVE, INACTIVE, Client, ClientEmail
from app.contacts.models import Contact
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.narratives.models import Narrative
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision


def _theirs(row: MailMessage) -> list[str]:
    """The client's addresses that say whose a ledger line is: who wrote, or who we wrote to."""
    if row.direction == "in":
        return [row.contact] if row.contact else []
    return (row.recipients or "").split()


class Rekey:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def __call__(self, owner: str, renamed: dict[str, str], addresses: set[str]) -> None:
        """`renamed` is old name to new; `addresses` are those whose client may be another one now."""
        async with self._sessions.begin() as session:
            boxes = list(await session.scalars(select(Mailbox.uuid).where(Mailbox.owner_username == owner)))
            names = dict((await session.execute(select(ClientEmail.address, Client.name).join(
                Client, Client.uuid == ClientEmail.client_id).where(
                Client.owner_username == owner, Client.status.in_((ACTIVE, INACTIVE))))).all())
            moved, changes = await self._ledger(session, boxes, names, renamed, addresses)
            for model in (OpenLoop, Observation):
                for row in await session.scalars(select(model).where(model.mailbox_id.in_(boxes))):
                    row.client = moved.get((row.mailbox_id, row.message_id), renamed.get(row.client, row.client))
            await session.flush()
            changes |= {(box, old, new) for box in boxes for old, new in renamed.items()}
            for box, old, new in sorted(changes):
                await self._decisions(session, box, old, new)
            await self._contacts(session, {(old, new) for _, old, new in changes}, addresses)
            for row in await session.scalars(select(Narrative).where(
                    Narrative.owner_username == owner, Narrative.client.in_({old for _, old, _ in changes}))):
                await session.delete(row)  # written about who the client was; it can be written again

    @staticmethod
    async def _ledger(session: AsyncSession, boxes: list[str], names: dict[str, str], renamed: dict[str, str],
                      addresses: set[str]) -> tuple[dict, set]:
        moved, changes = {}, set()
        for row in await session.scalars(select(MailMessage).where(MailMessage.mailbox_id.in_(boxes))):
            theirs = _theirs(row)
            if row.client not in renamed and not addresses.intersection(theirs):
                continue
            new = next((names[a] for a in theirs if a in names), None) \
                or (mailrules.client_of(theirs[0]) if theirs else renamed[row.client])
            if new != row.client:
                changes.add((row.mailbox_id, row.client, new))
                moved[row.mailbox_id, row.message_id] = new
                row.client = new
        return moved, changes

    @staticmethod
    async def _decisions(session: AsyncSession, mailbox_id: str, old: str, new: str) -> None:
        """What people decided follows the client once no mail is left under the old name."""
        left = select(MailMessage.id).where(MailMessage.mailbox_id == mailbox_id, MailMessage.client == old).limit(1)
        if await session.scalar(left) is not None:
            return
        for row in await session.scalars(select(OpportunityDecision).where(
                OpportunityDecision.mailbox_id == mailbox_id, OpportunityDecision.client == old)):
            row.client = new
        taken = set(await session.scalars(select(Action.rule).where(
            Action.mailbox_id == mailbox_id, Action.client == new, Action.status == OPEN)))
        for row in await session.scalars(select(Action).where(Action.mailbox_id == mailbox_id, Action.client == old)):
            if row.status == OPEN and row.rule in taken:
                await session.delete(row)
            else:
                row.client = new

    @staticmethod
    async def _contacts(session: AsyncSession, changes: set[tuple[str, str]], addresses: set[str]) -> None:
        for old, new in sorted(changes):
            for row in await session.scalars(select(Contact).where(Contact.client == old,
                                                                   Contact.address.in_(addresses))):
                there = select(Contact.id).where(Contact.client == new, Contact.address == row.address)
                if await session.scalar(there) is not None:
                    await session.delete(row)
                else:
                    row.client = new
