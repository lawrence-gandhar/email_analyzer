"""Deleting accounts: everything stored for them. What was spent stays counted, under a name no account can take.

Nothing on a mail server is touched."""

from service_kit.audit.service import AuditService
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.accounts.models import Staff
from app.accounts.service import Busy
from app.actions.models import Action
from app.clearing import Clearing
from app.clients.models import Client, ClientEmail, ClientTrash
from app.companion.models import CompanionDevice, CompanionLog, CompanionMessage
from app.dashboards.models import Briefing
from app.filters.models import FilterRule
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.narratives.models import Narrative, NarrativeUsage
from app.notifications.models import Notification
from app.opportunities.models import OpportunityDecision
from app.pipeline.models import ClearedUsage, KeptUsage
from app.prompts.models import PromptVersion
from app.runs.models import PipelineRun
from app.runstate import in_progress

SPENT = ("status", "superseded", "direction", "model", "input_tokens", "output_tokens", "cost", "reused", "prompts",
         "created_at")


def deleted_name(username: str) -> str:
    return f"{username} (deleted)"


class Offboarding:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], clearing: Clearing, audit: AuditService) -> None:
        self._sessions, self._clearing, self._audit = sessions, clearing, audit

    async def delete(self, actor: str, staff_ids: list[str] | None) -> int:
        """These accounts, or with None every one. One busy mailbox stops the whole request before anything goes.
        The caller has checked that `actor` is the Admin. Gives back how many accounts went."""
        async with self._sessions() as session:
            query = select(Staff).order_by(Staff.username)
            if staff_ids is not None:
                query = query.where(Staff.uuid.in_(staff_ids))
            people = list(await session.scalars(query))
            if staff_ids is not None and len(people) != len(set(staff_ids)):
                raise LookupError("No such account")
            boxes = list(await session.scalars(select(Mailbox).where(
                Mailbox.owner_username.in_([person.username for person in people]))))
        for box in boxes:
            if in_progress(box.last_status, box.last_run_at):
                raise Busy(box.owner_username)
        for person in people:
            await self._one(actor, person, [box.uuid for box in boxes if box.owner_username == person.username])
        return len(people)

    async def _one(self, actor: str, person: Staff, mailbox_ids: list[str]) -> None:
        name = person.username
        async with self._sessions.begin() as session:  # no scheduled run may start while the mail is being removed
            await session.execute(update(Mailbox).where(Mailbox.uuid.in_(mailbox_ids)).values(is_active=False))
        if mailbox_ids:
            await self._clearing.clear(actor, mailbox_ids)
        async with self._sessions.begin() as session:
            for row in await session.scalars(select(ClearedUsage).where(ClearedUsage.mailbox_id.in_(mailbox_ids))):
                session.add(KeptUsage(owner_username=deleted_name(name),
                                      **{column: getattr(row, column) for column in SPENT}))
            for model in (ClearedUsage, PipelineRun, FilterRule, PromptVersion, OpenLoop, Action,
                          OpportunityDecision, CompanionMessage):
                await session.execute(delete(model).where(model.mailbox_id.in_(mailbox_ids)))
            theirs = select(Client.uuid).where(Client.owner_username == name)
            for model in (ClientTrash, ClientEmail):
                await session.execute(delete(model).where(model.client_id.in_(theirs)))
            await session.execute(delete(Client).where(Client.owner_username == name))
            await session.execute(delete(Mailbox).where(Mailbox.uuid.in_(mailbox_ids)))
            for model in (Notification, Briefing, Narrative, CompanionDevice, CompanionLog):
                await session.execute(delete(model).where(model.owner_username == name))
            await session.execute(update(NarrativeUsage).where(NarrativeUsage.owner_username == name)
                                  .values(owner_username=deleted_name(name)))
            for model in (OpenLoop, Action, OpportunityDecision):  # on other people's mailboxes
                await session.execute(update(model).where(model.owner == name).values(owner=""))
            await session.execute(delete(Staff).where(Staff.uuid == person.uuid))
        await self._audit.record(actor, "staff.deleted", name, "success", {"mailboxes": len(mailbox_ids)})
