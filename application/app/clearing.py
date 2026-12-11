"""Deleting analyzed emails: everything the application stored about them. The mailbox is never connected to.

The mailbox's bookmarks go back to before what was deleted, so the next run reads those emails again.

An email is (mailbox, Message-ID). Its analyses, open loops, observations and ledger line go, its words in next best actions, roles of contacts no message names any more, the briefing lines from its mailbox, the narratives written from it, decisions about opportunities and
actions left with no evidence, with the saved run logs naming it and
the batch progress of its mailbox. Only the cost of each analysis is kept, in `cleared_usage`."""

import json

from service_kit.audit.service import AuditService
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.actions.models import Action
from app.clients.models import ClientTrash
from app.companion.models import CompanionMessage
from app.contacts.models import Contact
from app.dashboards.models import Briefing
from app.ledger.models import MailMessage
from app.loops.models import OpenLoop
from app.mailboxes.models import Mailbox
from app.narratives.models import Narrative
from app.observations.models import Observation
from app.opportunities.models import OpportunityDecision
from app.pipeline.models import ClearedUsage, PipelineResult
from app.runs.models import PipelineRun
from app.runs.store import RunStore

CHECKPOINT_TABLES = ("checkpoint_writes", "checkpoint_blobs", "checkpoints")  # LangGraph's own


def _usage(row: PipelineResult) -> ClearedUsage:
    return ClearedUsage(mailbox_id=row.mailbox_id, status=row.status, superseded=row.superseded,
                        direction=row.direction, model=row.model, input_tokens=row.input_tokens,
                        output_tokens=row.output_tokens, cost=row.cost, reused=bool(row.reused_from),
                        prompts=row.prompts, created_at=row.created_at)


class Clearing:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], runs: RunStore, audit: AuditService) -> None:
        self._sessions, self._runs, self._audit = sessions, runs, audit

    async def clear(self, actor: str, mailbox_ids: list[str], emails: set[tuple[str, str]] | None = None,
                    rewind: bool = True) -> int:
        """These `(mailbox_id, message_id)` emails, or everything in the mailboxes. The caller has checked that the
        mailboxes are this person's and that none is running. Gives back how many emails went.

        Without `rewind` the bookmarks stay, for mail that is not to be read again."""
        cleared: dict[str, set[str]] = {}
        async with self._sessions.begin() as session:
            for mailbox_id in mailbox_ids:
                wanted = None if emails is None else {message for box, message in emails if box == mailbox_id}
                cleared[mailbox_id] = await self._database(session, mailbox_id, wanted, rewind)
            await self._contacts(session)
            if emails is None:  # what a removed client is holding of these mailboxes goes too
                await session.execute(delete(ClientTrash).where(ClientTrash.mailbox_id.in_(mailbox_ids)))
            await self._briefings(session, {box for box, ids in cleared.items() if ids or emails is None})
            await self._narratives(session, cleared, emails is None)
        # After the commit: a failure above leaves the logs of emails that are still there.
        for mailbox_id, message_ids in cleared.items():
            await self._runs.purge(mailbox_id, None if emails is None else message_ids)
        total = sum(len(found) for found in cleared.values())
        await self._audit.record(actor, "results.cleared", "results", "success", {"emails": total})
        return total

    async def _database(self, session: AsyncSession, mailbox_id: str, wanted: set[str] | None,
                        rewind: bool = True) -> set[str]:
        stored = list(await session.scalars(select(PipelineResult).where(PipelineResult.mailbox_id == mailbox_id)))
        if wanted is None:
            ids = {row.message_id for row in stored}
        else:
            ids = wanted | await self._replies(session, mailbox_id, stored, wanted)
        rows = [row for row in stored if row.message_id in ids]
        session.add_all([_usage(row) for row in rows])
        for row in rows:
            await session.delete(row)
        for model in (OpenLoop, Observation, MailMessage):
            query = delete(model).where(model.mailbox_id == mailbox_id)
            if model is not MailMessage and wanted is None:
                await session.execute(query)
            else:
                await session.execute(query.where(model.message_id.in_(ids)))
        uploaded = delete(CompanionMessage).where(CompanionMessage.mailbox_id == mailbox_id)  # its words too
        await session.execute(uploaded if wanted is None else uploaded.where(CompanionMessage.message_id.in_(ids)))
        await self._decisions(session, mailbox_id, wanted is None)
        await self._actions(session, mailbox_id, None if wanted is None else ids, {row.uuid for row in rows})
        await self._saved_runs(session, mailbox_id, rows, [r for r in stored if r.message_id not in ids],
                               None if wanted is None else ids)
        await self._checkpoints(session, mailbox_id)
        if rewind:
            await self._rewind(session, mailbox_id, rows, wanted is None)
        return ids

    @staticmethod
    async def _rewind(session: AsyncSession, mailbox_id: str, gone: list[PipelineResult], everything: bool) -> None:
        """Put the mailbox's bookmark before the earliest deleted email, and have its ledger lines read again. What
        is still stored is recognised and left alone. An email stored before its number was kept leaves only one way
        back: starting the mailbox over, which reads its newest emails."""
        box = await session.scalar(select(Mailbox).where(Mailbox.uuid == mailbox_id))
        if box is None or not (gone or everything):
            return
        arrived = [row.uid for row in gone if row.direction == "in"]
        if (everything and not arrived) or any(uid is None for uid in arrived):
            box.last_uid = None
        elif arrived and box.last_uid is not None:
            box.last_uid = min(box.last_uid, min(arrived) - 1)
        ours = [row.uid for row in gone if row.direction == "out"]
        if (everything and not ours) or any(uid is None for uid in ours):
            box.last_sent_uid = None
        elif ours and box.last_sent_uid is not None:
            box.last_sent_uid = min(box.last_sent_uid, min(ours) - 1)
        state = json.loads(box.ledger_state or "{}")
        replies = [row.uid for row in gone if row.direction == "out" and row.uid is not None]
        for folder, cursor in state.items():
            if cursor.get("missing"):
                continue
            kept = {key: cursor[key] for key in ("validity", "people") if key in cursor}
            if folder == "sent" and replies:  # as new again, so that they are checked for promises
                before = min(cursor.get("high", 0), min(replies) - 1)
                state[folder] = kept | {"low": before, "high": before}
            elif folder == "inbox" or everything:
                state[folder] = kept
        box.ledger_state = json.dumps(state)

    @staticmethod
    async def _decisions(session: AsyncSession, mailbox_id: str, everything: bool) -> None:
        """What was decided about an opportunity goes with the last piece of evidence for it."""
        mine = OpportunityDecision.mailbox_id == mailbox_id
        if everything:
            await session.execute(delete(OpportunityDecision).where(mine))
            return
        await session.flush()
        asked = set(await session.scalars(select(OpenLoop.client).where(
            OpenLoop.mailbox_id == mailbox_id, OpenLoop.loop_kind == "opportunity")))
        noticed = (await session.execute(select(
            Observation.client, Observation.kind, Observation.value, Observation.topic).where(
            Observation.mailbox_id == mailbox_id,
            Observation.kind.in_(("service_interest", "expansion", "future_initiative", "renewal"))))).all()
        named = {(client, (value if kind == "service_interest" else topic).casefold())
                 for client, kind, value, topic in noticed}
        for row in await session.scalars(select(OpportunityDecision).where(mine)):
            kept = ((row.client, row.service.casefold()) in named if row.service
                    else row.client in asked or any(client == row.client for client, _ in named))
            if not kept:
                await session.delete(row)

    @staticmethod
    async def _briefings(session: AsyncSession, mailbox_ids: set[str]) -> None:
        """A stored line does not say which email it came from, so all of a cleared mailbox's lines go."""
        for row in await session.scalars(select(Briefing)):
            sections = json.loads(row.sections or "[]")
            for section in sections:
                section["lines"] = [line for line in section["lines"] if not mailbox_ids & set(line["mailboxes"])]
            row.sections = json.dumps(sections)

    @staticmethod
    async def _narratives(session: AsyncSession, cleared: dict[str, set[str]], everything: bool) -> None:
        """A narrative may repeat anything it was given, so it goes when any email behind it does."""
        for row in await session.scalars(select(Narrative)):
            if any(box in cleared and (everything or message in cleared[box])
                   for fact in json.loads(row.facts or "[]") for box, message in fact["sources"]):
                await session.delete(row)

    @staticmethod
    async def _contacts(session: AsyncSession) -> None:
        """What was said about a contact goes with the last message, in any mailbox, that names the address."""
        await session.flush()
        rows = list(await session.scalars(select(Contact)))
        if not rows:
            return
        named = set()
        for contact, recipients in await session.execute(select(MailMessage.contact, MailMessage.recipients).where(
                MailMessage.client.in_({row.client for row in rows}))):
            named.update((contact, *(recipients or "").split()))
        for row in rows:
            if row.address not in named:
                await session.delete(row)

    @staticmethod
    async def _actions(session: AsyncSession, mailbox_id: str, ids: set[str] | None, results: set[str]) -> None:
        """An action quotes emails: those words go, and the action with the last of them. `ids` is None when
        everything is being deleted."""
        mine = Action.mailbox_id == mailbox_id
        if ids is None:
            await session.execute(delete(Action).where(mine))
            return
        for row in await session.scalars(select(Action).where(mine)):
            quoted = json.loads(row.evidence or "[]")
            kept = [e for e in quoted if e["result_id"] not in results and (not e["message_id"]
                                                                            or e["message_id"] not in ids)]
            if not kept:
                await session.delete(row)
            elif len(kept) < len(quoted):
                # The sentence may repeat what a deleted email said; an open one is worded again at the next run.
                row.evidence, row.reason = json.dumps(kept), "Some of the emails behind this were deleted."

    @staticmethod
    async def _replies(session: AsyncSession, mailbox_id: str, stored: list[PipelineResult],
                       wanted: set[str]) -> set[str]:
        """Our own replies in conversations that are left with no incoming email: they quote what is being deleted."""
        threads = dict((await session.execute(select(MailMessage.message_id, MailMessage.thread_key).where(
            MailMessage.mailbox_id == mailbox_id))).all())
        going = {threads[i] for i in wanted if i in threads}
        staying = {threads.get(row.message_id) for row in stored
                   if row.direction == "in" and row.message_id not in wanted}
        return {row.message_id for row in stored
                if row.direction == "out" and threads.get(row.message_id) in going - staying}

    @staticmethod
    async def _saved_runs(session: AsyncSession, mailbox_id: str, gone: list[PipelineResult],
                          kept: list[PipelineResult], ids: set[str] | None) -> None:
        """A saved log names emails by subject. `ids` is None when everything is being deleted."""
        mine = PipelineRun.mailbox_id == mailbox_id
        if ids is None:
            await session.execute(delete(PipelineRun).where(mine))
            return
        await session.execute(delete(PipelineRun).where(mine, PipelineRun.kind == "email", PipelineRun.target.in_(ids)))
        names = {name for row in gone for name in (row.subject, row.message_id) if name}
        touched = {row.run_id for row in gone if row.run_id}
        still_used = {row.run_id for row in kept}
        for run in await session.scalars(select(PipelineRun).where(mine, PipelineRun.uuid.in_(touched))):
            if run.uuid not in still_used:
                await session.delete(run)
            else:
                run.log = json.dumps([e for e in json.loads(run.log or "[]") if e.get("item") not in names])

    @staticmethod
    async def _checkpoints(session: AsyncSession, mailbox_id: str) -> None:
        """Batch progress holds whole email bodies. No run is going, so all of the mailbox's can go."""
        found = await session.run_sync(lambda s: set(inspect(s.connection()).get_table_names()))
        for table in CHECKPOINT_TABLES:
            if table in found:
                await session.execute(text(f"DELETE FROM {table} WHERE thread_id LIKE :mine"),
                                      {"mine": f"mailbox-{mailbox_id}-%"})
