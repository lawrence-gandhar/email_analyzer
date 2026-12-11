"""Turning a client off and on, removing them for their retention period, and deleting for good.

Removing moves every row about the client out of its table into `client_trash`, so no page needs to know about it,
and restoring moves them back. What can be written again (briefing lines, narratives, saved run logs) is deleted at
once. What the analyses cost stays counted."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id, now
from sqlalchemy import DateTime, Float, Numeric, delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.actions.models import Action
from app.clearing import Clearing, _usage
from app.clients.models import ACTIVE, INACTIVE, PURGED, REMOVED, Client, ClientEmail, ClientTrash
from app.companion.models import CompanionMessage
from app.contacts.models import Contact
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.mailrules import address_of
from app.narratives.models import Narrative
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision
from app.pipeline.models import ClearedUsage, PipelineResult
from app.runs.store import RunStore
from app.runstate import in_progress

HELD = {model.__tablename__: model for model in (
    PipelineResult, MailMessage, OpenLoop, Observation, OpportunityDecision, Action, CompanionMessage, Contact)}
SPENT = ClearedUsage.__tablename__  # held only as the ids of the cost rows to take back


class Busy(Rejected):
    def __init__(self) -> None:
        super().__init__("A mailbox of yours is being analyzed. Try again when the run has finished.")


class TooLate(Rejected):
    def __init__(self) -> None:
        super().__init__("The retention period has ended, so this client can no longer be restored.")


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _pack(row) -> str:
    values = {column.name: getattr(row, column.name) for column in row.__table__.columns}
    return json.dumps(values, default=lambda v: v.isoformat() if isinstance(v, datetime) else str(v))


def _unpack(model, text: str):
    data = json.loads(text)
    if model is not CompanionMessage:  # its id is its number in the mailbox; the others get a new one
        data.pop("id", None)
    for column in model.__table__.columns:
        value = data.get(column.name)
        if value is None:
            continue
        if isinstance(column.type, DateTime):
            data[column.name] = datetime.fromisoformat(value)
        elif isinstance(column.type, Numeric) and not isinstance(column.type, Float):
            data[column.name] = Decimal(value)
    return model(**{name: value for name, value in data.items() if name in model.__table__.columns})


def _parties(row: CompanionMessage) -> set[str]:
    """The other side of an uploaded email."""
    who = (*json.loads(row.recipients_to), *json.loads(row.recipients_cc)) if row.folder == "sent" else (row.sender,)
    return {address_of(value) for value in who}


class Retention:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], runs: RunStore, audit: AuditService,
                 clock: Callable[[], datetime] = now) -> None:
        self._sessions, self._runs, self._audit, self._clock = sessions, runs, audit, clock

    async def deactivate(self, owner: str, client_id: str) -> None:
        async with self._sessions.begin() as session:
            client = await self._client(session, owner, client_id, ACTIVE)
            self._go_off(client, await self._boxes(session, owner))
            client.status = INACTIVE
        await self._audit.record(owner, "client.deactivated", client.name, "success")

    async def reactivate(self, owner: str, client_id: str) -> None:
        async with self._sessions.begin() as session:
            client = await self._client(session, owner, client_id, INACTIVE)
            self._catch_up(client, await self._boxes(session, owner))
            client.status = ACTIVE
        await self._audit.record(owner, "client.reactivated", client.name, "success")

    async def remove(self, owner: str, client_id: str) -> datetime:
        """Gives back when it will be deleted for good."""
        async with self._sessions.begin() as session:
            client = await self._client(session, owner, client_id, ACTIVE, INACTIVE)
            boxes = await self._free_boxes(session, owner)
            self._go_off(client, boxes)
            client.status, client.removed_at = REMOVED, self._clock()
            client.purge_at = client.removed_at + client.retention
            cleared = await self._take(session, client, boxes)
        await self._forget_runs(cleared)
        await self._audit.record(owner, "client.removed", client.name, "success",
                                 {"emails": sum(map(len, cleared.values()))})
        return client.purge_at

    async def restore(self, owner: str, client_id: str) -> None:
        async with self._sessions.begin() as session:
            client = await self._client(session, owner, client_id, REMOVED)
            if _aware(client.purge_at) <= self._clock():
                raise TooLate
            boxes = await self._free_boxes(session, owner)
            await self._put_back(session, client, {box.uuid for box in boxes})
            self._catch_up(client, boxes)
            client.status, client.removed_at, client.purge_at = ACTIVE, None, None
        await self._audit.record(owner, "client.restored", client.name, "success")

    async def purge(self, owner: str, client_id: str) -> None:
        """Delete everything about the client now and keep only the name and addresses, as a blocked list."""
        cleared: dict[str, set[str]] = {}
        async with self._sessions.begin() as session:
            client = await self._client(session, owner, client_id, ACTIVE, INACTIVE, REMOVED)
            if client.status != REMOVED:
                cleared = await self._take(session, client, await self._free_boxes(session, owner))
            await self._drop(session, client)
        await self._forget_runs(cleared)
        await self._audit.record(owner, "client.purged", client.name, "success")

    async def purge_due(self) -> int:
        """Delete for good every removed client whose period has ended. Nothing live changes, so no run waits."""
        async with self._sessions.begin() as session:
            due = list(await session.scalars(select(Client).where(Client.status == REMOVED,
                                                                  Client.purge_at <= self._clock())))
            for client in due:
                await self._drop(session, client)
        for client in due:
            await self._audit.record(client.owner_username, "client.purged", client.name, "success",
                                     {"retention": "ended"})
        return len(due)

    async def add_again(self, owner: str, client_id: str) -> None:
        """Read a permanently deleted client again, from now on."""
        async with self._sessions.begin() as session:
            client = await self._client(session, owner, client_id, PURGED)
            client.status = ACTIVE
        await self._audit.record(owner, "client.added", client.name, "success")

    @staticmethod
    async def _client(session: AsyncSession, owner: str, client_id: str, *states: str) -> Client:
        found = await session.scalar(select(Client).where(Client.uuid == client_id, Client.owner_username == owner,
                                                          Client.status.in_(states)))
        if found is None:
            raise LookupError(client_id)
        return found

    @staticmethod
    async def _boxes(session: AsyncSession, owner: str) -> list[Mailbox]:
        return list(await session.scalars(select(Mailbox).where(Mailbox.owner_username == owner)))

    async def _free_boxes(self, session: AsyncSession, owner: str) -> list[Mailbox]:
        boxes = await self._boxes(session, owner)
        if any(in_progress(box.last_status, box.last_run_at) for box in boxes):
            raise Busy
        return boxes

    @staticmethod
    def _go_off(client: Client, boxes: list[Mailbox]) -> None:
        """Note where each mailbox stands, unless the client was off already."""
        if client.status == ACTIVE:
            client.bookmarks = json.dumps({box.uuid: [box.last_uid, box.last_sent_uid] for box in boxes})

    @staticmethod
    def _catch_up(client: Client, boxes: list[Mailbox]) -> None:
        """Send each mailbox back to where it stood, so that what arrived meanwhile is read. What is stored is
        recognised and not analyzed twice."""
        marks = json.loads(client.bookmarks or "{}")
        for box in boxes:
            if box.uuid not in marks:
                continue
            for name, saved in zip(("last_uid", "last_sent_uid"), marks[box.uuid], strict=True):
                reached = getattr(box, name)
                setattr(box, name, None if saved is None or reached is None else min(saved, reached))
            state = json.loads(box.ledger_state or "{}")
            for folder, cursor in state.items():
                if not cursor.get("missing"):
                    state[folder] = {key: cursor[key] for key in ("validity", "people") if key in cursor}
            box.ledger_state = json.dumps(state)
        client.bookmarks = "{}"

    async def _take(self, session: AsyncSession, client: Client, boxes: list[Mailbox]) -> dict[str, set[str]]:
        """Move everything about the client into the trash. Gives back the emails that went, by mailbox."""
        emails = set(await session.scalars(select(ClientEmail.address).where(ClientEmail.client_id == client.uuid)))
        cleared: dict[str, set[str]] = {}
        touched: set[str] = set()
        for box in boxes:
            async def rows(model):
                return list(await session.scalars(select(model).where(model.mailbox_id == box.uuid)))

            ledger, stored, uploads = await rows(MailMessage), await rows(PipelineResult), await rows(CompanionMessage)
            wanted = {m.message_id for m in ledger
                      if m.client == client.name or emails & {m.contact, *(m.recipients or "").split()}}
            wanted |= {r.message_id for r in stored if emails & {
                address_of(r.sender), *(r.recipients or "").split()}}
            wanted |= {u.message_id for u in uploads if emails & _parties(u)}
            ids = wanted | await Clearing._replies(session, box.uuid, stored, wanted)
            results = [r for r in stored if r.message_id in ids]
            gone = [*results, *(u for u in uploads if u.message_id in ids),
                    *(m for m in ledger if m.message_id in ids or m.client == client.name)]
            for model in (OpenLoop, Observation):
                gone += [r for r in await rows(model) if r.client == client.name or r.message_id in ids]
            for model in (OpportunityDecision, Action):
                gone += [r for r in await rows(model) if r.client == client.name]
            if not (gone or ids):
                continue
            for row in results:
                cost = _usage(row)
                cost.uuid = new_id()
                session.add(cost)
                self._hold(session, client, box.uuid, SPENT, json.dumps({"uuid": cost.uuid}))
            for row in gone:
                self._hold(session, client, box.uuid, row.__tablename__, _pack(row))
                await session.delete(row)
            await session.flush()
            if ids:
                await Clearing._saved_runs(session, box.uuid, results, [r for r in stored if r.message_id not in ids],
                                           ids)
                await Clearing._checkpoints(session, box.uuid)
            cleared[box.uuid] = ids
            touched.add(box.uuid)
        await self._contacts(session, client, emails)
        await Clearing._briefings(session, touched)
        await Clearing._narratives(session, cleared, False)
        for row in await session.scalars(select(Narrative).where(Narrative.owner_username == client.owner_username,
                                                                 Narrative.client == client.name)):
            await session.delete(row)
        return cleared

    @staticmethod
    def _hold(session: AsyncSession, client: Client, mailbox_id: str, table: str, row: str) -> None:
        session.add(ClientTrash(client_id=client.uuid, mailbox_id=mailbox_id, table_name=table, row=row))

    async def _contacts(self, session: AsyncSession, client: Client, emails: set[str]) -> None:
        """A role set by hand goes with the last message, in any mailbox, that names the address."""
        for row in await session.scalars(select(Contact).where(Contact.address.in_(emails))):
            named = set()
            for contact, recipients in await session.execute(
                    select(MailMessage.contact, MailMessage.recipients).where(MailMessage.client == row.client)):
                named.update((contact, *(recipients or "").split()))
            if row.address not in named:
                self._hold(session, client, "", Contact.__tablename__, _pack(row))
                await session.delete(row)

    @staticmethod
    async def _put_back(session: AsyncSession, client: Client, mailbox_ids: set[str]) -> None:
        held = list(await session.scalars(select(ClientTrash).where(ClientTrash.client_id == client.uuid)
                                          .order_by(ClientTrash.id)))
        for entry in held:
            if entry.mailbox_id and entry.mailbox_id not in mailbox_ids:
                continue  # the mailbox has been deleted since
            if entry.table_name == SPENT:
                await session.execute(delete(ClearedUsage).where(ClearedUsage.uuid == json.loads(entry.row)["uuid"]))
                continue
            row = _unpack(HELD[entry.table_name], entry.row)
            if isinstance(row, Contact) and await session.scalar(select(Contact.id).where(
                    Contact.client == row.client, Contact.address == row.address)) is not None:
                continue  # somebody else set a role for the same person since
            session.add(row)
        await session.execute(delete(ClientTrash).where(ClientTrash.client_id == client.uuid))

    @staticmethod
    async def _drop(session: AsyncSession, client: Client) -> None:
        await session.execute(delete(ClientTrash).where(ClientTrash.client_id == client.uuid))
        client.status, client.bookmarks, client.purge_at = PURGED, "{}", None

    async def _forget_runs(self, cleared: dict[str, set[str]]) -> None:
        """After the commit: the saved run logs in Redis that name these emails."""
        for mailbox_id, ids in cleared.items():
            if ids:
                await self._runs.purge(mailbox_id, ids)
