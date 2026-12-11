"""Where the mailbox and filter features are handed to the pipeline, which knows neither."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, literal, select

from app.actions import facts as action_facts
from app.actions.page import ordered, unique
from app.actions.risk import flags
from app.actions.rules import BY_KEY, raised
from app.actions.service import ActionService
from app.analytics.service import UsageRow
from app.contacts.page import contact_table
from app.contacts.pipeline import Line, contacts, dependency
from app.contacts.service import ContactService
from app.clientbook import Book
from app.clients.repository import ClientRepository
from app.clients.service import ClientService
from app.accounts.models import MANAGEMENT_ROLE, Staff
from app.actions.repository import ActionRepository
from app.companion.provider import LocalProvider
from app.companion.repository import CompanionRepository
from app.dashboards import facts as board
from app.dashboards.kpis import Ask, KpiFacts, Message as KpiMessage, Promise
from app.dashboards.repository import BriefingRepository
from app.dashboards.service import Audience, BriefingService
from app.team.metrics import Loop as TeamLoop, Mail as TeamMail, Person
from app.evidence import plain, quotes
from app.delivery.facts import Gap, Item, Report, Wait
from app.filters.rules import matches
from app.filters.repository import FilterRepository
from app.health.facts import ClientFacts, EmailFact, LoopFact, MessageFact, SeenFact
from app.health.score import Targets, score
from app.health.service import HealthService
from app.insights.controller import OpenedEmail
from app.ledger.delivery import WINDOW as DELIVERY_WINDOW, delivery
from app.ledger.models import MailMessage
from app.ledger.repository import LedgerRepository
from app.ledger.service import HISTORY, LedgerService
from app.ledger.silence import Message, clients, one_way
from app.loops.fulfilment import fulfilment, gap, late, resolution
from app.loops.models import DISMISSED, OPEN, OpenLoop
from app.loops.service import Found, LoopService, ownership_gap
from app.mailboxes.models import Mailbox
from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import LOCAL, MailboxService
from app.narratives import facts as narrative_facts
from app.narratives.cite import Fact
from app.narratives.models import NarrativeUsage
from app.mailrules import address_of, is_automated, our_domains
from app.notifications.models import Notification
from app.notifications.repository import NotificationRepository
from app.observations.models import Observation
from app.observations.service import NOT_REAL, Noticed, ObservationService
from app.opportunities.facts import Mention, Report as PipelineReport
from app.opportunities.models import OpportunityDecision
from app.opportunities.pipeline import (OPEN_STAGES, Decision, Detail, Mail, Signal, build, growth as growth_of,
                                        merge)
from app.pipeline.findings import signal_quotes
from app.pipeline import jobs
from app.pipeline.models import ClearedUsage, KeptUsage, PipelineResult
from app.prompts.repository import PromptRepository
from app.prompts.service import in_force
from app.promptspec import ESCALATIONS, Prompt
from app.runs.repository import RunRepository
from app.runs.store import RunStore
from app.runs.tracker import RunTracker
from app.scope import once_per_email

def _sales(item: dict) -> dict[str, str]:
    """The model's suggestions about a possible sale; results made before they were asked for have none."""
    return {name: item.get(name, "") for name in ("sale_type", "interest", "expected")}


def client_books(sessions) -> Callable:
    """One person's client addresses. Only reading: nothing here changes the list."""
    return ClientService(ClientRepository(sessions), None, None).book


class CompanionMailboxes:
    """The Local mailboxes and their rules, as the companion package sees them."""

    def __init__(self, sessions) -> None:
        self._mailboxes, self._filters = MailboxRepository(sessions), FilterRepository(sessions)
        self._book = client_books(sessions)

    async def book(self, owner: str) -> Book:
        return await self._book(owner)

    async def all(self, owner: str) -> list:
        return [row for row in await self._mailboxes.all_owned(owner) if row.provider_kind == LOCAL]

    async def get(self, owner: str, mailbox_id: str):
        row = await self._mailboxes.owned(owner, mailbox_id)
        return row if row is not None and row.provider_kind == LOCAL else None

    async def rules(self, mailbox_id: str) -> list:
        return await self._filters.enabled_rules(mailbox_id)

    def matches(self, email, rules, sent: bool = False) -> bool:
        return matches(email, rules, sent)


def local_pending(sessions):
    """Whether a Local mailbox holds uploaded mail that no run has taken yet."""
    mailboxes, uploads = MailboxRepository(sessions), CompanionRepository(sessions)

    async def pending(mailbox_id: str) -> bool:
        row = await mailboxes.get(Mailbox, mailbox_id)
        if row is None or row.provider_kind != LOCAL or not row.is_active:
            return False
        if await uploads.matched_after(row.uuid, row.last_uid or 0, 1) \
                or await uploads.matched_after(row.uuid, row.last_sent_uid or 0, 1, "sent"):
            return True
        if not row.track_loops:
            return False
        state, since = json.loads(row.ledger_state or "{}"), datetime.now(UTC) - HISTORY
        for folder in ("inbox", "sent"):
            numbers = await uploads.numbers(row.uuid, folder, since)
            cursor = state.get(folder) or {}
            if numbers and ("low" not in cursor or numbers[-1] > cursor["high"] or numbers[0] < cursor["low"]):
                return True
        return False

    return pending


def local_follow_up(sessions, enqueue):
    """After a good run: queue another while there is more, but only when this one got somewhere, so mail that
    cannot be taken never queues runs without end."""
    pending, mailboxes = local_pending(sessions), MailboxRepository(sessions)

    async def follow(before) -> None:
        if before.provider_kind != LOCAL:
            return
        now_ = await mailboxes.get(Mailbox, before.uuid)
        reached = lambda row: (row.last_uid, row.last_sent_uid, row.ledger_state)  # noqa: E731
        if now_ is None or reached(now_) == reached(before):
            return
        if await pending(before.uuid):
            await enqueue(jobs.KIND, before.uuid)

    return follow


class PipelineSources:
    def __init__(self, mailboxes: MailboxRepository, service: MailboxService, filters: FilterRepository,
                 prompts: PromptRepository, ledger: LedgerService, mail: LedgerRepository, loops: LoopService,
                 observations: ObservationService, analyzed: Callable, own_domains: tuple[str, ...] = (),
                 uploads: CompanionRepository | None = None,  # None: no Local mailboxes
                 books: Callable | None = None) -> None:  # None: nobody has a client list
        self._mailboxes, self._service, self._filters, self._prompts = mailboxes, service, filters, prompts
        self._ledger, self._mail, self._loops, self._own_domains = ledger, mail, loops, own_domains
        self._observations, self._analyzed = observations, analyzed
        self._uploads, self._books = uploads, books

    async def book(self, row) -> Book:
        return await self._books(row.owner_username) if self._books else Book()

    async def uploaded(self, row):
        return LocalProvider(self._uploads, row.uuid, asyncio.get_running_loop())

    async def track(self, row, provider) -> list:
        """Bring the mail ledger up to date and give back what we newly sent in conversations that are analyzed.

        Mail we sent in any other conversation is never given to the model."""
        if not row.track_loops:
            return []
        synced = await self._ledger.sync(row, provider, our_domains(row.username, self._own_domains),
                                         book=await self.book(row))
        await self._mailboxes.change(Mailbox, row.uuid, ledger_state=synced.state)
        if not synced.new_sent:
            return []
        analyzed = await self._analyzed(row.uuid, [sent.thread_key for sent in synced.new_sent])
        return [sent for sent in synced.new_sent if sent.thread_key in analyzed]

    async def found(self, row, records: list[dict]) -> None:
        """Put what the analyses found on the open loops queue, close what we have since answered, and keep what
        they tell about each client."""
        if not row.track_loops:
            return
        await self._queue(row, [record for record in records if (record.get("signals") or {}).get("items")])
        loops = await self._loops.waiting(row.uuid)
        await self._loops.settle(
            row.uuid, loops, await self._mail.latest_replies(row.uuid, list({loop.thread_key for loop in loops})),
            await self._mail.latest_quotes(row.uuid, list({loop.client for loop in loops})))
        await self.noticed(row, records)

    async def noticed(self, row, records: list[dict]) -> None:
        """Keep what the analyses of incoming mail tell about each client. An analysis that looked and found
        nothing still clears what an earlier one noticed."""
        if row.track_loops:
            await self._notice(row, [record for record in records if record["direction"] == "in"
                                     and "observations" in (record.get("signals") or {})])

    async def _placed(self, row, records: list[dict]) -> list[tuple[dict, str, str, datetime, bool]]:
        """Where each analyzed email belongs: its client, conversation and date, and whether that client is only
        ever heard from. An email nobody is waiting behind is left out."""
        if not records:
            return []
        known = await self._mail.messages(row.uuid, [record["message_id"] for record in records])
        ours = our_domains(row.username, self._own_domains)
        placed, book = [], await self.book(row)
        for record in records:
            mail = known.get(record["message_id"])
            if mail:
                client, thread, moment = mail.client, mail.thread_key, mail.sent_at
            else:  # the ledger missed it (a failed sync): go by the sender, unless nobody is waiting there
                sender = address_of(record.get("sender", ""))
                if not sender or is_automated(sender, False) or sender.rsplit("@", 1)[-1] in ours:
                    continue
                client, thread = book.client_of(sender), record["message_id"]
                moment = record.get("date") or datetime.now(UTC)
                if isinstance(moment, str):
                    moment = datetime.fromisoformat(moment)
            one_way = record["direction"] == "in" and await self._one_way(row.uuid, client)
            placed.append((record, client, thread, moment, one_way))
        return placed

    async def _queue(self, row, records: list[dict]) -> None:
        items = []
        for record, client, thread, moment, one_way in await self._placed(row, records):
            for item in record["signals"]["items"]:
                escalation = item["kind"] in ESCALATIONS
                kind = "escalation" if escalation else item["kind"]
                if one_way and kind != "promise":
                    continue
                items.append(Found(kind, item["kind"] if escalation else "", client, thread, record["message_id"],
                                   record["id"], item["note"], item["quote"], item["due"], moment, **_sales(item)))
        await self._loops.record(row.uuid, items)

    async def _notice(self, row, records: list[dict]) -> None:
        for record, client, _, moment, one_way in await self._placed(row, records):
            seen = [] if one_way else record["signals"]["observations"]
            await self._observations.record(row.uuid, record["message_id"], record["id"], [
                Noticed(item["kind"], item["topic"], item["value"], item["note"], item["quote"], item["confidence"],
                        item.get("unlisted", False), client, moment, **_sales(item)) for item in seen])

    async def _one_way(self, mailbox_id: str, client: str) -> bool:
        return one_way(*await self._mail.traffic(mailbox_id, client))

    async def get(self, mailbox_id: str):
        return await self._mailboxes.get(Mailbox, mailbox_id)

    async def connection(self, row):
        return await self._service.connection_for(row)

    async def rules(self, mailbox_id: str):
        return await self._filters.enabled_rules(mailbox_id)

    async def record(self, mailbox_id: str, **values) -> None:
        await self._mailboxes.change(Mailbox, mailbox_id, **values)

    async def due(self, now: datetime):
        # A local mailbox has nothing to poll: its runs start when the companion app sends mail.
        return await self._mailboxes.find(Mailbox, Mailbox.is_active.is_(True), Mailbox.provider_kind != LOCAL)

    async def prompts(self, mailbox_id: str) -> dict[str, Prompt]:
        return await in_force(self._prompts, mailbox_id)

    def matches(self, email, rules, sent: bool = False) -> bool:
        return matches(email, rules, sent)


def analyzed_threads(sessions):
    """Which of these conversations hold an incoming email that was analyzed."""
    result, mail = PipelineResult, MailMessage

    async def read(mailbox_id: str, thread_keys: list[str]) -> set[str]:
        query = select(mail.thread_key).join(
            result, (result.mailbox_id == mail.mailbox_id) & (result.message_id == mail.message_id)
        ).where(mail.mailbox_id == mailbox_id, mail.thread_key.in_(thread_keys), result.direction == "in")
        async with sessions() as session:
            return set(await session.scalars(query))

    return read


def settings_defaults(settings) -> dict[str, str]:
    """The environment's value for every Settings-page field; used until something is saved."""
    return {"llm_url": settings.llm_url, "llm_key": settings.llm_key.get_secret_value(),
            "llm_model": settings.llm_model, "max_concurrency": str(settings.max_concurrency),
            "categories": settings.categories}


def pipeline_categories(live) -> list[str]:
    return list(live.categories)


def run_tracker(redis, sessions):
    """What the pipeline reports its activity to: Redis while a run goes, the database once it has ended."""
    return RunTracker(RunStore(redis), RunRepository(sessions))


def notifier(notifications: NotificationRepository):
    """What the pipeline calls when a run ends, so it never imports the notifications package."""
    async def notify(username: str, title: str, body: str, tone: str, link: str = "") -> None:
        await notifications.add(Notification(owner_username=username, title=title, body=body, tone=tone, link=link))
    return notify


def evidence_reader(sessions):
    """The email behind an insight, only when it is in one of the mailboxes the caller may see."""
    result, mailbox = PipelineResult, Mailbox

    async def read(result_id: str, mailbox_ids: list[str]) -> OpenedEmail | None:
        query = select(result, mailbox.name, mailbox.owner_username).join(
            mailbox, mailbox.uuid == result.mailbox_id).where(result.uuid == result_id,
                                                              result.mailbox_id.in_(mailbox_ids))
        async with sessions() as session:
            found = (await session.execute(query)).first()
        if found is None:
            return None
        row, name, owner = found
        return OpenedEmail(row.mailbox_id, name, owner, row.subject, row.sender, row.received_at, row.body,
                           quotes(row.sentiment_evidence), quotes(row.category_evidence), signal_quotes(row))

    return read


def usage_reader(sessions):
    """What the analytics read: figures and labels joined to the mailbox's owner, never subjects or text."""
    result, mailbox, cleared = PipelineResult, Mailbox, ClearedUsage

    async def read(since: datetime | None, owner: str | None) -> list[UsageRow]:
        query = select(mailbox.owner_username, mailbox.uuid, mailbox.name, result.message_id, result.status,
                       result.superseded, result.model, result.input_tokens, result.output_tokens, result.cost,
                       result.reused_from, result.prompts, result.sentiment_label, result.category,
                       result.created_at, result.direction).join(mailbox, mailbox.uuid == result.mailbox_id)
        # Deleted analyses were still paid for. They have no Message-ID, sentiment or category left.
        gone = select(mailbox.owner_username, mailbox.uuid, mailbox.name, literal(""), cleared.status,
                      cleared.superseded, cleared.model, cleared.input_tokens, cleared.output_tokens, cleared.cost,
                      cleared.reused, cleared.prompts, literal(""), literal(""),
                      cleared.created_at, cleared.direction).join(mailbox, mailbox.uuid == cleared.mailbox_id)
        found = []
        async with sessions() as session:
            for table, part in ((result, query), (cleared, gone)):
                if since is not None:
                    part = part.where(table.created_at >= since)
                if owner is not None:
                    part = part.where(mailbox.owner_username == owner)
                found += (await session.execute(part)).all()
            kept = KeptUsage
            former = select(kept.owner_username, literal(""), literal("Deleted mailboxes"), literal(""), kept.status,
                            kept.superseded, kept.model, kept.input_tokens, kept.output_tokens, kept.cost,
                            kept.reused, kept.prompts, literal(""), literal(""), kept.created_at, kept.direction)
            if since is not None:
                former = former.where(kept.created_at >= since)
            if owner is not None:
                former = former.where(kept.owner_username == owner)
            found += (await session.execute(former)).all()
            written = select(NarrativeUsage)
            if since is not None:
                written = written.where(NarrativeUsage.created_at >= since)
            if owner is not None:
                written = written.where(NarrativeUsage.owner_username == owner)
            narratives = list(await session.scalars(written))
        return [UsageRow(*row[:10], bool(row[10]), *row[11:14], _utc(row[14]), row[15] == "out")
                for row in found] + [_narrative_usage(row) for row in narratives]

    return read


def left_out_reader(sessions) -> Callable:
    """How many analyzed incoming emails of these mailboxes the client history has no entry for."""
    result, mail = PipelineResult, MailMessage

    async def read(mailbox_ids: list[str]) -> int:
        recorded = select(mail.id).where(mail.mailbox_id == result.mailbox_id, mail.message_id == result.message_id)
        async with sessions() as session:
            return await session.scalar(select(func.count()).select_from(result).where(
                result.mailbox_id.in_(mailbox_ids), result.status == "done", result.superseded.is_(False),
                result.direction == "in", ~recorded.exists()))

    return read


def _narrative_usage(row: NarrativeUsage) -> UsageRow:
    """A narrative is paid for like an analysis, but is not an email processed and belongs to no one mailbox."""
    spent = {"input_tokens": row.input_tokens, "output_tokens": row.output_tokens}
    return UsageRow(row.owner_username, "", "Narratives", "", row.status, False, row.model, row.input_tokens,
                    row.output_tokens, row.cost, False, json.dumps({"tasks": {row.kind: spent}}), "", "",
                    _utc(row.created_at), True)


def _utc(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _judged_once(rows: list, key: Callable) -> list:
    """One of each thing across the mailboxes that hold the email, leaving out what anyone called not real."""
    wrong = {key(row) for row in rows if row.verdict == NOT_REAL}
    found: dict = {}
    for row in rows:
        if key(row) not in wrong:
            found.setdefault(key(row), row)
    return list(found.values())


def client_reader(sessions):
    """What is known about each client of these mailboxes, each email once. Only mailboxes that track clients have
    a ledger, so the others add nothing."""
    result, mail = PipelineResult, MailMessage

    async def read(mailbox_ids: list[str], client: str | None = None) -> dict[str, ClientFacts]:
        if not mailbox_ids:
            return {}

        def one_client(column):
            return [column == client] if client else []

        since = datetime.now(UTC) - HISTORY
        async with sessions() as session:
            messages = list(await session.scalars(select(mail).where(
                mail.mailbox_id.in_(mailbox_ids), mail.sent_at >= since, *one_client(mail.client)).order_by(mail.id)))
            analyzed = (await session.execute(select(result, mail.client, mail.sent_at).join(
                mail, (mail.mailbox_id == result.mailbox_id) & (mail.message_id == result.message_id)
            ).where(result.mailbox_id.in_(mailbox_ids), result.superseded.is_(False), result.status == "done",
                    result.direction == "in", mail.sent_at >= since, *one_client(mail.client))
              .order_by(result.id))).all()
            loops = list(await session.scalars(select(OpenLoop).where(
                OpenLoop.mailbox_id.in_(mailbox_ids), *one_client(OpenLoop.client)).order_by(OpenLoop.id)))
            seen = list(await session.scalars(select(Observation).where(
                Observation.mailbox_id.in_(mailbox_ids), *one_client(Observation.client)).order_by(Observation.id)))
        sent: dict[str, list[datetime]] = {}
        for message in messages:
            if message.direction == "out":
                sent.setdefault(message.thread_key, []).append(message.sent_at)
        loops = _one_of_each_loop(loops)
        escalations = [row for row in loops if row.loop_kind == "escalation"]

        def state(row: OpenLoop) -> str:
            if row.loop_kind == "promise":
                return fulfilment(row, datetime.now(UTC).date()) or ""
            if row.loop_kind in ("escalation", "question"):
                return resolution(row, escalations, sent.get(row.thread_key, [])) or ""
            return ""

        found: dict[str, ClientFacts] = {}
        for row in once_per_email(messages):
            found.setdefault(row.client, ClientFacts(row.client)).messages.append(
                MessageFact(row.thread_key, row.direction, _utc(row.sent_at)))
        taken: set[str] = set()
        for row, name, sent_at in analyzed:
            if name in found and not (row.message_id and row.message_id in taken):
                taken.add(row.message_id)
                found[name].emails.append(EmailFact(row.uuid, row.message_id, _utc(sent_at), row.subject,
                                                    row.sentiment_label, row.sentiment_score, row.summary,
                                                    next(iter(quotes(row.sentiment_evidence)), "")))
        for row in loops:
            if row.client in found:
                found[row.client].loops.append(LoopFact(row.result_id, row.loop_kind, row.subtype, row.note,
                                                        row.quote, _utc(row.opened_at), row.status, state(row),
                                                        row.message_id))
        for row in _one_of_each_observation(seen):
            if row.client in found:
                found[row.client].observations.append(SeenFact(
                    row.result_id, row.message_id, row.kind, row.value, row.topic, row.note, row.quote,
                    _utc(row.observed_at)))
        return found

    return read


def health_service(sessions, settings_service) -> HealthService:
    """Client health, handed the reader, the Admin's targets and the ledger's own silence flags."""
    def silence(found: dict[str, ClientFacts], now: datetime) -> dict:
        messages = (Message(m.mailbox_id, m.thread_key, m.direction, name, m.sent_at)
                    for name, facts in found.items() for m in facts.messages)
        return {client.name: client for client in clients(messages, now)}

    return HealthService(client_reader(sessions), health_targets(settings_service), silence)


def health_targets(settings_service) -> Callable:
    async def targets() -> Targets:
        live = await settings_service.live()
        return Targets(live.reply_hours, live.healthy_at, live.attention_at, await settings_service.client_hours())

    return targets


# What needs attention first, in each list.
PROMISE_ORDER = ("overdue", "unconfirmed", "awaiting", "lapsed", "fulfilled")
ASK_ORDER = ("came back", "waiting", "replied", "lapsed", "done")
GAP_ORDER = ("High", "Medium", "", "Low")


def _one_of_each_loop(rows: list) -> list:
    return _judged_once(rows, lambda r: (r.message_id, r.loop_kind, r.subtype, plain(r.quote)))


def _one_of_each_observation(rows: list) -> list:
    return _judged_once(rows, lambda r: (r.message_id, r.kind, r.value.casefold(), r.topic.casefold(),
                                         plain(r.quote)))


def _item(loop: OpenLoop, state: str) -> Item:
    return Item(loop.uuid, loop.client, loop.mailbox_id, loop.loop_kind, loop.subtype, loop.quote, loop.due, state,
                loop.owner, loop.result_id, _utc(loop.opened_at), loop.note)


def delivery_report(sessions, settings_service):
    """Where delivery stands in a set of mailboxes: the ledger's late mail beside the loops and expectations."""
    result, mail = PipelineResult, MailMessage

    async def read(mailbox_ids: list[str]) -> Report:
        if not mailbox_ids:
            return Report()
        now = datetime.now(UTC)
        since = now - DELIVERY_WINDOW
        async with sessions() as session:
            messages = list(await session.scalars(select(mail).where(
                mail.mailbox_id.in_(mailbox_ids), mail.sent_at >= now - HISTORY).order_by(mail.id)))
            loops = list(await session.scalars(select(OpenLoop).where(
                OpenLoop.mailbox_id.in_(mailbox_ids)).order_by(OpenLoop.id)))
            expected = list(await session.scalars(select(Observation).where(
                Observation.mailbox_id.in_(mailbox_ids), Observation.kind == "expectation",
                Observation.observed_at >= since).order_by(Observation.id)))
            analyzed = {row.message_id: row for row in await session.execute(select(
                result.message_id, result.uuid, result.subject).where(
                result.mailbox_id.in_(mailbox_ids), result.superseded.is_(False), result.status == "done"))}
        general, own = (await settings_service.live()).reply_hours, await settings_service.client_hours()
        late_mail = delivery((Message(m.mailbox_id, m.thread_key, m.direction, m.client, m.sent_at, m.message_id)
                              for m in messages), lambda client: own.get(client, general), now)

        def waits(found) -> list[Wait]:
            rows = []
            for w in found:
                email = analyzed.get(w.message_id)
                rows.append(Wait(w.client, w.mailbox_id, w.since, w.waited, w.messages, w.answered,
                                 email.uuid if email else "", email.subject if email else ""))
            return rows

        threads = {m.message_id: m.thread_key for m in messages}
        sent: dict[str, list[datetime]] = {}
        for message in messages:
            if message.direction == "out":
                sent.setdefault(message.thread_key, []).append(message.sent_at)
        loops = _one_of_each_loop(loops)
        recent = [r for r in loops if r.status != DISMISSED and (r.status == OPEN or _utc(r.opened_at) >= since)]
        escalations = [r for r in loops if r.loop_kind == "escalation"]
        promises = [r for r in recent if r.loop_kind == "promise"]
        gaps = []
        for seen in _one_of_each_observation(expected):
            thread = threads.get(seen.message_id, seen.message_id)
            made = max((r for r in loops if r.loop_kind == "promise" and r.status != DISMISSED
                        and r.thread_key == thread), key=lambda r: _utc(r.opened_at), default=None)
            state = fulfilment(made, now.date()) if made else None
            gaps.append(Gap(seen.client, seen.mailbox_id, seen.quote, seen.result_id, _utc(seen.observed_at),
                            made.quote if made else "", made.result_id if made else "", made.due if made else "",
                            state or "", gap(state, bool(made) and late(made))))
        return Report(
            waits(late_mail.unanswered), waits(late_mail.delayed), waits(late_mail.repeated),
            sorted((_item(r, fulfilment(r, now.date())) for r in promises),
                   key=lambda i: PROMISE_ORDER.index(i.state)),
            sorted((_item(r, resolution(r, escalations, sent.get(r.thread_key, [])))
                    for r in recent if r.loop_kind in ("escalation", "question")),
                   key=lambda i: ASK_ORDER.index(i.state)),
            sorted(gaps, key=lambda g: GAP_ORDER.index(g.level)),
            [_item(r, "waiting") for r in sorted(loops, key=lambda r: _utc(r.opened_at)) if ownership_gap(r, now)],
            len(late_mail.unjudged))

    return read


SHOWS_A_SALE = ("service_interest", "expansion", "future_initiative", "renewal")
DETAILS = ("budget", "timeline")


def leak_days(settings_service):
    async def read() -> int:
        return (await settings_service.live()).leak_days

    return read


def opportunity_reader(sessions, leak_days: Callable):
    """The opportunities of a set of mailboxes, from their loops, observations and ledger, with each competitor
    mention. Nothing crosses from one mailbox to another here: merging is the caller's choice."""
    mail = MailMessage

    async def read(mailbox_ids: list[str]) -> PipelineReport:
        if not mailbox_ids:
            return PipelineReport()
        now = datetime.now(UTC)
        async with sessions() as session:
            messages = list(await session.scalars(select(mail).where(
                mail.mailbox_id.in_(mailbox_ids), mail.sent_at >= now - HISTORY).order_by(mail.id)))
            loops = list(await session.scalars(select(OpenLoop).where(
                OpenLoop.mailbox_id.in_(mailbox_ids), OpenLoop.loop_kind == "opportunity",
                OpenLoop.status != DISMISSED).order_by(OpenLoop.id)))
            seen = list(await session.scalars(select(Observation).where(
                Observation.mailbox_id.in_(mailbox_ids), Observation.verdict != NOT_REAL,
                Observation.kind.in_((*SHOWS_A_SALE, *DETAILS, "competitor"))).order_by(Observation.id)))
            decided = list(await session.scalars(select(OpportunityDecision).where(
                OpportunityDecision.mailbox_id.in_(mailbox_ids)).order_by(OpportunityDecision.id)))
        threads = {(m.mailbox_id, m.message_id): m.thread_key for m in messages}

        def thread(row) -> str:
            return threads.get((row.mailbox_id, row.message_id), row.message_id)

        signals = [Signal(r.mailbox_id, r.client, "", "request", r.message_id, r.thread_key, r.result_id, r.quote,
                          _utc(r.opened_at), r.sale_type, r.interest, r.expected) for r in loops]
        signals += [Signal(r.mailbox_id, r.client, r.value if r.kind == "service_interest" else r.topic, r.kind,
                           r.message_id, thread(r), r.result_id, r.quote, _utc(r.observed_at), r.sale_type,
                           r.interest, r.expected) for r in seen if r.kind in SHOWS_A_SALE]
        details = [Detail(r.mailbox_id, r.client, r.kind, r.value or r.quote, r.message_id, thread(r),
                          _utc(r.observed_at), r.expected) for r in seen if r.kind in DETAILS]
        found = build(signals, details,
                      [Decision(d.mailbox_id, d.client, d.service, d.owner, d.sale_type, d.expected, d.stage, d.reason,
                                _utc(d.closed_at) if d.closed_at else None, d.uuid) for d in decided],
                      [Mail(m.mailbox_id, m.thread_key, m.direction, m.client, _utc(m.sent_at), m.carries_quote)
                       for m in messages], await leak_days(), now)
        competitors = [Mention(r.value or "Not named", r.topic, r.client, r.note, r.quote, r.result_id,
                               _utc(r.observed_at)) for r in _one_of_each_observation(
                           [row for row in seen if row.kind == "competitor"])]
        quiet = {c.name for c in clients((Message(m.mailbox_id, m.thread_key, m.direction, m.client, m.sent_at)
                                          for m in once_per_email(messages)), now) if c.gone_quiet}
        return PipelineReport(found, competitors, quiet)

    return read


def client_growth(report: Callable):
    """A client's growth potential and how many opportunities are open, for the client page."""
    async def read(mailbox_ids: list[str], client: str, merged: bool) -> tuple[str, int]:
        found = [item for item in (await report(mailbox_ids)).opportunities if item.client == client]
        if merged:
            found = merge(found)
        return growth_of(found), sum(item.stage in OPEN_STAGES for item in found)

    return read


def _depends(lines: list[Line]) -> str:
    found, said = dependency(lines), []
    if found.person:
        said.append(f"Of the connected mailboxes, {found.person} alone holds {found.share}% of their {found.total} "
                    "messages.")
    if found.only_contact:
        said.append(f"Only {found.only_contact} has written to us, in the mail the connected mailboxes hold.")
    return " ".join(said)


def contact_reader(sessions) -> Callable:
    """The ledger of these mailboxes as the contacts logic reads it."""
    mail, mailbox, result = MailMessage, Mailbox, PipelineResult

    async def read(mailbox_ids: list[str], client: str | None = None) -> list[Line]:
        if not mailbox_ids:
            return []
        query = select(mail, mailbox.owner_username).join(mailbox, mailbox.uuid == mail.mailbox_id).where(
            mail.mailbox_id.in_(mailbox_ids), mail.sent_at >= datetime.now(UTC) - HISTORY).order_by(mail.id)
        if client:
            query = query.where(mail.client == client)
        async with sessions() as session:
            rows = (await session.execute(query)).all()
            scores = {(box, message): score for box, message, score in await session.execute(select(
                result.mailbox_id, result.message_id, result.sentiment_score).where(
                result.mailbox_id.in_(mailbox_ids), result.superseded.is_(False), result.status == "done",
                result.direction == "in"))}
        return [Line(owner, row.client, row.message_id, row.thread_key, row.direction, _utc(row.sent_at), row.contact,
                     tuple((row.recipients or "").split()), row.recipients is not None,
                     scores.get((row.mailbox_id, row.message_id))) for row, owner in rows]

    return read


def _action_facts(mailbox_id: str, owner: str, name: str, standing, found: list,
                  lines: list[Line]) -> action_facts.Facts:
    """One client, from its standing and its opportunities, as the rules read it."""
    known = standing.facts
    said = {e.result_id: e.quote or e.summary or e.subject for e in known.emails}

    def email(e) -> action_facts.Email:
        return action_facts.Email(e.result_id, e.message_id, said[e.result_id], e.date)

    def latest(direction: str) -> datetime | None:
        return max((m.sent_at for m in known.messages if m.direction == direction), default=None)

    waiting = max((o for o in found if o.unanswered_since), key=lambda o: o.unanswered_since, default=None)
    fall = standing.fall
    return action_facts.Facts(
        mailbox_id, name, owner, latest("in"), latest("out"),
        [action_facts.Seen(o.kind, o.topic, o.value, o.note, o.quote, o.result_id, o.message_id, o.date)
         for o in known.observations],
        [email(e) for e in known.emails],
        [action_facts.Escalation(loop.subtype, loop.quote, loop.result_id, loop.message_id, loop.opened_at,
                                 loop.status == OPEN)
         for loop in known.loops if loop.kind == "escalation" and loop.status != DISMISSED],
        standing.health.score, standing.health.band,
        f"from {fall.before:+.2f} to {fall.recent:+.2f}" if fall else "",
        [email(e) for e in fall.emails] if fall else [], standing.gone_quiet, standing.slowing,
        waiting.unanswered_since if waiting else None,
        [action_facts.Email(s.result_id, s.message_id, s.quote, s.at)
         for s in sorted(waiting.signals, key=lambda s: s.at, reverse=True)] if waiting else [], _depends(lines))


def action_facts_reader(sessions, settings_service) -> Callable:
    """What the warnings and rules know of each client of these mailboxes, taken together."""
    health = health_service(sessions, settings_service)
    opportunities = opportunity_reader(sessions, leak_days(settings_service))
    people = contact_reader(sessions)

    async def read(mailbox_ids: list[str], owner: str = "", client: str | None = None) -> list[action_facts.Facts]:
        standings = await health.clients(mailbox_ids, client)
        found = (await opportunities(mailbox_ids)).opportunities
        mailbox_id = mailbox_ids[0] if len(mailbox_ids) == 1 else ""
        lines = await people(mailbox_ids, client)
        return [_action_facts(mailbox_id, owner, name, standing, [o for o in found if o.client == name],
                              [line for line in lines if line.client == name])
                for name, standing in standings.items()]

    return read


def action_refresher(sessions, settings_service, actions: ActionService, notify: Callable) -> Callable:
    """Bring the actions of these mailboxes up to date and tell each owner once about the new ones."""
    facts = action_facts_reader(sessions, settings_service)
    clients = ClientService(ClientRepository(sessions), None, None)

    async def refresh(mailboxes: list) -> int:
        created: dict[str, dict[str, int]] = {}
        for row in mailboxes:
            if not (row.is_active and row.track_loops):
                continue
            now = datetime.now(UTC)
            new = await actions.refresh(row.uuid, row.owner_username, {
                known.client: raised(known, now) for known in await facts([row.uuid], row.owner_username)},
                held=await clients.off_names(row.owner_username))
            if new:
                created.setdefault(row.owner_username, {})[row.name] = new
        for owner, named in created.items():
            body = ", ".join(f"{count} new in {name}" for name, count in named.items())
            await notify(owner, "New next best actions", f"{body}.", "success")
        return sum(count for named in created.values() for count in named.values())

    return refresh


def missing_reader(sessions, settings_service, actions: ActionService) -> Callable:
    """For a client's page: the early warnings, the opportunities left alone and what is waiting to be done."""
    facts = action_facts_reader(sessions, settings_service)
    opportunities = opportunity_reader(sessions, leak_days(settings_service))

    async def read(mailbox_ids: list[str], client: str, merged: bool) -> dict:
        if not mailbox_ids:
            return {"flags": [], "missed": [], "todo": []}
        now = datetime.now(UTC)
        found = [o for o in (await opportunities(mailbox_ids)).opportunities if o.client == client]
        if merged:
            found = merge(found)
        todo = ordered(await actions.listed(mailbox_ids, client), "open")
        return {"flags": [flag for known in await facts(mailbox_ids, client=client) for flag in flags(known, now)],
                "missed": [o for o in found if o.stage in OPEN_STAGES and (o.leak or not o.owner)],
                "todo": [(BY_KEY[row.rule], row) for row in (unique(todo) if merged else todo) if row.rule in BY_KEY]}

    return read


def narrative_facts_reader(sessions, settings_service, actions: ActionService) -> Callable:
    """The facts about one client of these mailboxes that a narrative may use, each with every stored copy of the
    email behind it. None when they hold no mail from the client."""
    health = health_service(sessions, settings_service)
    opportunities = opportunity_reader(sessions, leak_days(settings_service))
    result = PipelineResult

    async def read(mailbox_ids: list[str], client: str, kind: str, merged: bool) -> list[Fact] | None:
        standing = (await health.clients(mailbox_ids, client)).get(client) if mailbox_ids else None
        if standing is None:
            return None
        if kind == "follow_up":
            lines = narrative_facts.follow_up(standing)
        else:
            found = [o for o in (await opportunities(mailbox_ids)).opportunities if o.client == client]
            if merged:
                found = merge(found)
            todo = ordered(await actions.listed(mailbox_ids, client), "open")
            lines = narrative_facts.briefing(
                standing, [o for o in found if o.stage in OPEN_STAGES],
                [(BY_KEY[row.rule].action, row.due, row.quotes[0].result_id if row.quotes else "")
                 for row in (unique(todo) if merged else todo) if row.rule in BY_KEY])
        async with sessions() as session:
            named = dict((await session.execute(select(result.uuid, result.message_id).where(
                result.uuid.in_([result_id for _, result_id in lines if result_id])))).all())
            copies: dict[str, list[str]] = {}
            for message_id, box in await session.execute(select(result.message_id, result.mailbox_id).where(
                    result.mailbox_id.in_(mailbox_ids), result.message_id.in_(set(named.values()))).distinct()):
                copies.setdefault(message_id, []).append(box)
        return [Fact(text, result_id, tuple(sorted((box, named[result_id])
                                                   for box in copies.get(named.get(result_id), ()))))
                for text, result_id in lines]

    return read


def _gone_quiet(now: datetime) -> Callable:
    """The ledger's own judgement of silence, one contact at a time."""
    def silence(lines: list[tuple]) -> dict[str, bool]:
        found = clients((Message("", thread, direction, address, at) for address, thread, direction, at in lines), now)
        return {item.name: item.gone_quiet for item in found}

    return silence


def people_reader(sessions, contact_service: ContactService, opportunity_report: Callable) -> Callable:
    """For a client's People tab: the contacts, our colleagues who write with them and what connects them to
    others, from the mailboxes asked about."""
    lines_of = contact_reader(sessions)

    async def read(mailbox_ids: list[str], client: str, names: dict[str, tuple[str, str]], merged: bool) -> dict:
        lines = await lines_of(mailbox_ids, client)
        now = datetime.now(UTC)

        def name(username: str) -> str:
            return names.get(username, (username, ""))[0]

        exchanged: dict[str, dict[str, set[str]]] = {}  # address -> owner -> message ids
        messages: dict[str, set[str]] = {}
        for line in lines:
            messages.setdefault(line.owner, set()).add(line.message_id)
            for address in (line.contact, *line.recipients):
                if address:
                    exchanged.setdefault(address, {}).setdefault(line.owner, set()).add(line.message_id)
        closest = {address: name(max(sorted(owners), key=lambda owner: len(owners[owner])))
                   for address, owners in exchanged.items()}
        found = (await opportunity_report(mailbox_ids)) if mailbox_ids else PipelineReport()
        wanted = sorted({o.service for o in found.opportunities if o.client == client and o.service})
        services = [(service, sorted({o.client for o in found.opportunities if o.client != client
                                      and o.service.casefold() == service.casefold()})) for service in wanted]
        return {
            "contacts": contact_table(contacts(lines, now, _gone_quiet(now)), await contact_service.of([client]),
                                      closest, can_set=not merged),
            "colleagues": sorted((name(owner), names.get(owner, ("", ""))[1], len(ids))
                                 for owner, ids in messages.items()),
            "services": services,
            "competitors": sorted({m.name for m in found.competitors if m.client == client})}

    return read


def communication_reader(sessions) -> Callable:
    """What each owner of these mailboxes did, for the communication figures."""
    mail = MailMessage

    async def read(mailboxes: list) -> list[Person]:
        if not mailboxes:
            return []
        owners = {m.uuid: m.owner_username for m in mailboxes}
        ids = list(owners)
        async with sessions() as session:
            messages = list(await session.scalars(select(mail).where(
                mail.mailbox_id.in_(ids), mail.sent_at >= datetime.now(UTC) - HISTORY).order_by(mail.id)))
            loops = list(await session.scalars(select(OpenLoop).where(
                OpenLoop.mailbox_id.in_(ids), OpenLoop.status != DISMISSED, OpenLoop.verdict != NOT_REAL)))
            praise = list(await session.scalars(select(Observation).where(
                Observation.mailbox_id.in_(ids), Observation.kind == "appreciation",
                Observation.verdict != NOT_REAL).order_by(Observation.id)))
        found = []
        for owner in sorted(set(owners.values())):
            mine = {box for box, name in owners.items() if name == owner}
            found.append(Person(
                owner,
                [TeamMail(m.mailbox_id, m.thread_key, m.direction, _utc(m.sent_at),
                          m.direction == "out" and m.sent_here) for m in messages if m.mailbox_id in mine],
                [TeamLoop(row.loop_kind, _utc(row.opened_at), row.due, row.status == OPEN)
                 for row in loops if row.mailbox_id in mine],
                # One email in two of their mailboxes is praise received once.
                [_utc(row.observed_at) for row in once_per_email(
                    [row for row in praise if row.mailbox_id in mine])]))
        return found

    return read


MONTHS_SHOWN = 6


# How a promise stands, as the delivery timeline marks it.
PROMISE_MARKS = {"fulfilled": "done", "awaiting": "due", "unconfirmed": "unconfirmed", "overdue": "overdue",
                 "lapsed": "overdue"}


def overview_reader(sessions, settings_service) -> Callable:
    """What the dashboards and the briefing say about a set of mailboxes, each figure from the feature that counts
    it. `merged` is for reading across people: one opportunity for each client and service."""
    health = health_service(sessions, settings_service)
    opportunities = opportunity_reader(sessions, leak_days(settings_service))
    delivered = delivery_report(sessions, settings_service)
    actions = ActionService(ActionRepository(sessions))
    mail = MailMessage
    quiet_days = leak_days(settings_service)

    async def read(mailbox_ids: list[str], merged: bool, now: datetime) -> board.Overview:
        if not mailbox_ids:
            return board.Overview()
        standings = await health.clients(mailbox_ids)
        found = (await opportunities(mailbox_ids)).opportunities
        report = await delivered(mailbox_ids)
        todo = ordered(await actions.listed(mailbox_ids), "open")
        async with sessions() as session:
            where: dict[str, set[str]] = {}
            for client, box in await session.execute(select(mail.client, mail.mailbox_id).where(
                    mail.mailbox_id.in_(mailbox_ids)).distinct()):
                where.setdefault(client, set()).add(box)
            praise = list(await session.scalars(select(Observation).where(
                Observation.mailbox_id.in_(mailbox_ids), Observation.kind == "appreciation",
                Observation.verdict != NOT_REAL, Observation.observed_at >= now - DELIVERY_WINDOW
            ).order_by(Observation.observed_at.desc())))

        def clients_of(name: str, st) -> board.Client:
            fall = st.fall
            return board.Client(
                name, tuple(sorted(where.get(name, ()))), st.health.score, st.health.band,
                f"from {fall.before:+.2f} to {fall.recent:+.2f}" if fall else "", st.gone_quiet, st.slowing,
                fall.emails[0].result_id if fall and fall.emails else "")

        items = [board.Item(board.UNANSWERED, w.client, (w.mailbox_id,), w.subject, w.since, w.result_id)
                 for w in report.unanswered]
        items += [board.Item(board.REPEATED, w.client, (w.mailbox_id,), w.subject, w.since, w.result_id)
                  for w in report.repeated if not w.answered]

        def item(kind: str, i) -> board.Item:
            return board.Item(kind, i.client, (i.mailbox_id,), i.quote or i.note, i.opened_at, i.result_id, i.due)

        items += [item(board.LATE, i) for i in report.promises if i.state in ("overdue", "lapsed")]
        items += [item(board.ESCALATION, i) for i in report.asks if i.kind == "escalation" and i.state == "waiting"]
        items += [item(board.UNOWNED, i) for i in report.unowned]
        items += [board.Item(board.GAP, g.client, (g.mailbox_id,), g.expected, g.date, g.expected_result, g.due)
                  for g in report.gaps if g.level == "High"]

        today = now.date().isoformat()
        dated = [board.Milestone(i.client, (i.mailbox_id,), i.note or i.quote, i.due, PROMISE_MARKS[i.state],
                                 i.result_id) for i in report.promises if i.due and i.state in PROMISE_MARKS]
        dated += [board.Milestone(r.client, (r.mailbox_id,), BY_KEY[r.rule].action, r.due,
                                  "overdue" if r.due < today else "due")
                  for r in (unique(todo) if merged else todo) if r.due and r.rule in BY_KEY]

        boxes: dict[tuple, set[str]] = {}
        for row in todo:
            boxes.setdefault((row.client, row.rule), set()).add(row.mailbox_id)
        scored = [(e.date, e.score) for st in standings.values() for e in st.facts.emails if e.score is not None]
        sent = [m.sent_at for st in standings.values() for m in st.facts.messages]
        months = _months(now, MONTHS_SHOWN)

        def of_month(moment: datetime) -> str:
            return _utc(moment).strftime("%Y-%m")

        feeling = []
        for month in months:
            values = [value for at, value in scored if of_month(at) == month]
            feeling.append((month, sum(values) / len(values) if values else None))
        return board.Overview(
            [clients_of(name, st) for name, st in sorted(standings.items())],
            [_opportunity(o) for o in (merge(found) if merged else found)],
            items,
            [board.Praise(r.client, (r.mailbox_id,), r.quote, _utc(r.observed_at), r.result_id)
             for r in once_per_email(praise)],
            [board.Todo(r.client, tuple(sorted(boxes[r.client, r.rule])) if merged else (r.mailbox_id,),
                        BY_KEY[r.rule].action, r.due, r.owner, r.quotes[0].result_id if r.quotes else "")
             for r in (unique(todo) if merged else todo) if r.rule in BY_KEY],
            feeling, [(month, sum(of_month(at) == month for at in sent)) for month in months],
            dated, await quiet_days())

    return read


def _months(now: datetime, count: int) -> list[str]:
    """The last `count` months, oldest first, as YYYY-MM."""
    index = now.year * 12 + now.month - 1
    return [f"{(i // 12):04d}-{i % 12 + 1:02d}" for i in range(index - count + 1, index + 1)]


def _opportunity(o) -> board.Opportunity:
    last = o.signals[-1]
    return board.Opportunity(
        o.client, tuple(sorted({s.mailbox_id for s in o.signals})), o.service, o.stage, o.sale_type,
        min(_utc(s.at) for s in o.signals), o.owner, o.leak, o.expected,
        _utc(o.closed_at) if o.closed_at else None, last.quote, last.result_id,
        max(_utc(s.at) for s in o.signals))


def kpi_reader(sessions, settings_service) -> Callable:
    """The stored facts the KPIs are counted from, for a period of `days` and the one before."""
    read_clients = client_reader(sessions)
    opportunities = opportunity_reader(sessions, leak_days(settings_service))
    targets = health_targets(settings_service)

    async def read(mailbox_ids: list[str], days: int, now: datetime) -> KpiFacts:
        if not mailbox_ids:
            return KpiFacts()
        clients_found = await read_clients(mailbox_ids)
        limits = await targets()
        async with sessions() as session:
            loops = list(await session.scalars(select(OpenLoop).where(
                OpenLoop.mailbox_id.in_(mailbox_ids), OpenLoop.status != DISMISSED,
                OpenLoop.loop_kind.in_(("promise", "escalation", "question"))).order_by(OpenLoop.id)))
        promises, asks = [], []
        for loop in _one_of_each_loop(loops):
            if loop.loop_kind != "promise":
                asks.append(Ask(_utc(loop.opened_at), loop.status == OPEN))
            elif loop.due:
                state = fulfilment(loop, now.date())
                on_time = (not late(loop) if state == "fulfilled"
                           else False if state in ("overdue", "lapsed") else None)
                promises.append(Promise(date.fromisoformat(loop.due), on_time))
        messages = sorted((KpiMessage(name, m.thread_key, m.direction, m.sent_at)
                           for name, known in clients_found.items() for m in known.messages),
                          key=lambda m: m.sent_at)
        return KpiFacts(
            messages,
            [_opportunity(o) for o in merge((await opportunities(mailbox_ids)).opportunities)],
            [(e.date, e.score) for known in clients_found.values() for e in known.emails if e.score is not None],
            promises, asks,
            {back: {name: score(known, now - timedelta(days=back), limits).band
                    for name, known in clients_found.items()} for back in (0, days, 2 * days)})

    return read


def briefing_builder(sessions, settings_service, notify: Callable) -> Callable:
    """Build every briefing that is due: one for each Staff user with a tracked mailbox, from their own, and one
    for Management from the mailboxes not marked private."""
    service = BriefingService(BriefingRepository(sessions))
    overview = overview_reader(sessions, settings_service)

    async def build_due() -> int:
        live = await settings_service.live()
        async with sessions() as session:
            boxes = list(await session.scalars(select(Mailbox).where(
                Mailbox.is_active.is_(True), Mailbox.track_loops.is_(True)).order_by(Mailbox.id)))
            people = list(await session.scalars(select(Staff).where(Staff.is_active.is_(True)).order_by(Staff.id)))
        audiences = [Audience(p.username, own, [p.username]) for p in people
                     if (own := [m.uuid for m in boxes if m.owner_username == p.username])]
        managers = [p.username for p in people if p.role == MANAGEMENT_ROLE]
        shared = [m.uuid for m in boxes if not m.private]
        if managers and shared:
            audiences.append(Audience("", shared, managers))
        return await service.build_due(live.briefing_frequency, live.briefing_hour, live.briefing_timezone,
                                       audiences, overview, notify)

    return build_due
