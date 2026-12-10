"""Where the mailbox and filter features are handed to the pipeline, which knows neither."""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import literal, select

from app.analytics.service import UsageRow
from app.evidence import plain, quotes
from app.delivery.facts import Gap, Item, Report, Wait
from app.filters.rules import matches
from app.filters.repository import FilterRepository
from app.health.facts import ClientFacts, EmailFact, LoopFact, MessageFact, SeenFact
from app.health.score import Targets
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
from app.mailboxes.service import MailboxService
from app.mailrules import address_of, client_of, is_automated, our_domains
from app.notifications.models import Notification
from app.notifications.repository import NotificationRepository
from app.observations.models import Observation
from app.observations.service import NOT_REAL, Noticed, ObservationService
from app.pipeline.findings import signal_quotes
from app.pipeline.models import ClearedUsage, PipelineResult
from app.prompts.repository import PromptRepository
from app.prompts.service import in_force
from app.promptspec import ESCALATIONS, Prompt
from app.runs.repository import RunRepository
from app.runs.store import RunStore
from app.runs.tracker import RunTracker
from app.scope import once_per_email

class PipelineSources:
    def __init__(self, mailboxes: MailboxRepository, service: MailboxService, filters: FilterRepository,
                 prompts: PromptRepository, ledger: LedgerService, mail: LedgerRepository, loops: LoopService,
                 observations: ObservationService, analyzed: Callable, own_domains: tuple[str, ...] = ()) -> None:
        self._mailboxes, self._service, self._filters, self._prompts = mailboxes, service, filters, prompts
        self._ledger, self._mail, self._loops, self._own_domains = ledger, mail, loops, own_domains
        self._observations, self._analyzed = observations, analyzed

    async def track(self, row, provider) -> list:
        """Bring the mail ledger up to date and give back what we newly sent in conversations that are analyzed.

        Mail we sent in any other conversation is never given to the model."""
        if not row.track_loops:
            return []
        synced = await self._ledger.sync(row, provider, our_domains(row.username, self._own_domains))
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
        placed = []
        for record in records:
            mail = known.get(record["message_id"])
            if mail:
                client, thread, moment = mail.client, mail.thread_key, mail.sent_at
            else:  # the ledger missed it (a failed sync): go by the sender, unless nobody is waiting there
                sender = address_of(record.get("sender", ""))
                if not sender or is_automated(sender, False) or sender.rsplit("@", 1)[-1] in ours:
                    continue
                client, thread = client_of(sender), record["message_id"]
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
                                   record["id"], item["note"], item["quote"], item["due"], moment))
        await self._loops.record(row.uuid, items)

    async def _notice(self, row, records: list[dict]) -> None:
        for record, client, _, moment, one_way in await self._placed(row, records):
            seen = [] if one_way else record["signals"]["observations"]
            await self._observations.record(row.uuid, record["message_id"], record["id"], [
                Noticed(item["kind"], item["topic"], item["value"], item["note"], item["quote"], item["confidence"],
                        item.get("unlisted", False), client, moment) for item in seen])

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
        return await self._mailboxes.find(Mailbox, Mailbox.is_active.is_(True))

    async def prompts(self, mailbox_id: str) -> dict[str, Prompt]:
        return await in_force(self._prompts, mailbox_id)

    def matches(self, email, rules) -> bool:
        return matches(email, rules)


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
    async def notify(username: str, title: str, body: str, tone: str) -> None:
        await notifications.add(Notification(owner_username=username, title=title, body=body, tone=tone))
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
        return [UsageRow(*row[:10], bool(row[10]), *row[11:14],
                         row[14] if row[14].tzinfo else row[14].replace(tzinfo=UTC), row[15] == "out") for row in found]

    return read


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
    async def targets() -> Targets:
        live = await settings_service.live()
        return Targets(live.reply_hours, live.healthy_at, live.attention_at, await settings_service.client_hours())

    def silence(found: dict[str, ClientFacts], now: datetime) -> dict:
        messages = (Message(m.mailbox_id, m.thread_key, m.direction, name, m.sent_at)
                    for name, facts in found.items() for m in facts.messages)
        return {client.name: client for client in clients(messages, now)}

    return HealthService(client_reader(sessions), targets, silence)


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
