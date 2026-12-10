"""Where the mailbox and filter features are handed to the pipeline, which knows neither."""

from datetime import UTC, datetime

from sqlalchemy import select

from app.analytics.service import UsageRow
from app.filters.rules import matches
from app.filters.repository import FilterRepository
from app.ledger.service import LedgerService
from app.mailboxes.models import Mailbox
from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import MailboxService
from app.mailrules import our_domains
from app.notifications.models import Notification
from app.notifications.repository import NotificationRepository
from app.pipeline.models import PipelineResult
from app.prompts.repository import PromptRepository
from app.prompts.service import in_force
from app.promptspec import Prompt
from app.runs.repository import RunRepository
from app.runs.store import RunStore
from app.runs.tracker import RunTracker


class PipelineSources:
    def __init__(self, mailboxes: MailboxRepository, service: MailboxService, filters: FilterRepository,
                 prompts: PromptRepository, ledger: LedgerService, own_domains: tuple[str, ...] = ()) -> None:
        self._mailboxes, self._service, self._filters, self._prompts = mailboxes, service, filters, prompts
        self._ledger, self._own_domains = ledger, own_domains

    async def track(self, row, provider) -> list:
        """Bring the mail ledger up to date and give back what we sent since tracking began."""
        if not row.track_loops:
            return []
        synced = await self._ledger.sync(row, provider, our_domains(row.username, self._own_domains))
        await self._mailboxes.change(Mailbox, row.uuid, ledger_state=synced.state)
        return synced.new_sent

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


def usage_reader(sessions):
    """What the analytics read: figures and labels joined to the mailbox's owner, never subjects or text."""
    result, mailbox = PipelineResult, Mailbox

    async def read(since: datetime | None, owner: str | None) -> list[UsageRow]:
        query = select(mailbox.owner_username, mailbox.uuid, mailbox.name, result.message_id, result.status,
                       result.superseded, result.model, result.input_tokens, result.output_tokens, result.cost,
                       result.reused_from, result.prompts, result.sentiment_label, result.category,
                       result.created_at).join(mailbox, mailbox.uuid == result.mailbox_id)
        if since is not None:
            query = query.where(result.created_at >= since)
        if owner is not None:
            query = query.where(mailbox.owner_username == owner)
        async with sessions() as session:
            found = (await session.execute(query)).all()
        return [UsageRow(*row[:10], bool(row[10]), *row[11:14],
                         row[14] if row[14].tzinfo else row[14].replace(tzinfo=UTC)) for row in found]

    return read
