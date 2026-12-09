"""One run of one mailbox: fetch, filter, skip what is stored, analyze in parallel, store, move the bookmark."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import uuid4

from ai_kit.graph.failures import failure_code
from ai_kit.graph.fanout import run_config
from ai_kit.jobs import STALE_AFTER
from ai_kit.llm.base import LanguageModel

from app.mail_providers.base import Connection, ProviderError, RawEmail
from app.pipeline.graph import build_parent_graph
from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.pipeline.subgraph import build_email_subgraph
from app.runstate import RUNNING

FETCH_LIMIT = 50
NO_RULES = "No filter rules are on, so nothing was read."
RuleSet = Sequence[Any]
# Tells a Staff member something: (username, title, text, tone).
Notify = Callable[[str, str, str, str], Awaitable[None]]
logger = logging.getLogger(__name__)


class MailboxSources(Protocol):
    """What a run needs from the mailbox and filter features, handed in so the packages stay apart."""

    async def get(self, mailbox_id: str) -> Any | None: ...
    async def connection(self, row: Any) -> Connection: ...
    async def rules(self, mailbox_id: str) -> RuleSet: ...
    async def record(self, mailbox_id: str, **values) -> None: ...
    async def due(self, now: datetime) -> list[Any]: ...
    def matches(self, email: RawEmail, rules: RuleSet) -> bool: ...


@dataclass
class RunSummary:
    fetched: int = 0
    matched: int = 0
    done: int = 0
    failed: int = 0
    skipped: int = 0


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class PipelineService:
    def __init__(self, sources: MailboxSources, results: ResultRepository, provider_factory: Callable,
                 llm: LanguageModel, categories: list[str], *, max_concurrency: int = 2,
                 saver: Callable[[], AbstractAsyncContextManager] = lambda: nullcontext(None),
                 notify: Notify | None = None) -> None:
        self._sources, self._results, self._provider = sources, results, provider_factory
        self._llm, self._categories, self._concurrency, self._saver = llm, categories, max_concurrency, saver
        self._notify = notify

    async def run_mailbox(self, mailbox_id: str) -> RunSummary:
        """Never raises for a mailbox or model problem: the outcome is written on the mailbox's `last_status`."""
        summary = RunSummary()
        row = await self._sources.get(mailbox_id)
        if row is None or not row.is_active:
            return summary
        if row.last_status == RUNNING and row.last_run_at and datetime.now(UTC) - _aware(row.last_run_at) < STALE_AFTER:
            return summary  # another run of this mailbox is in progress
        rules = await self._sources.rules(mailbox_id)
        if not any(rule.is_enabled for rule in rules):
            await self._sources.record(mailbox_id, last_status=NO_RULES, last_run_at=datetime.now(UTC))
            return summary
        await self._sources.record(mailbox_id, last_status=RUNNING, last_run_at=datetime.now(UTC))
        problem = False
        try:
            status = await self._run(row, rules, summary)
        except ProviderError as error:
            status, problem = str(error), True
        except Exception as error:  # noqa: BLE001 - the job must end cleanly; the mailbox says what happened
            status, problem = f"The run failed ({failure_code(error, 'pipeline')}). It will be tried again.", True
        await self._sources.record(mailbox_id, last_status=status, last_run_at=datetime.now(UTC))
        await self._tell(row, status, "danger" if problem or summary.failed else "success")
        return summary

    async def _tell(self, row, status: str, tone: str) -> None:
        """A finished run is reported to the mailbox's owner; failing to say so never fails the run."""
        if self._notify is None:
            return
        try:
            await self._notify(row.owner_username, f"Run finished: {row.name}", status, tone)
        except Exception:  # noqa: BLE001
            logger.exception("could not store the notification for mailbox %s", row.uuid)

    async def _run(self, row, rules: RuleSet, summary: RunSummary) -> str:
        connection = await self._sources.connection(row)
        provider = self._provider(row.provider_kind, connection)
        fetched: list[RawEmail] = await asyncio.to_thread(provider.fetch, row.last_uid, FETCH_LIMIT)
        summary.fetched = len(fetched)
        wanted = [mail for mail in fetched if self._sources.matches(mail, rules)]
        summary.matched = len(wanted)
        known = await self._results.existing_ids(row.uuid, [mail.message_id for mail in wanted])
        fresh = [mail for mail in wanted if mail.message_id not in known]
        summary.skipped = len(wanted) - len(fresh)
        records = await self._analyze(row.uuid, fresh) if fresh else []
        await self._results.store([self._row(row.uuid, record) for record in records])
        summary.done = sum(r["status"] == "done" for r in records)
        summary.failed = len(records) - summary.done
        if fetched:  # only now: a run that broke above is fetched again next time
            await self._sources.record(row.uuid, last_uid=max(mail.uid for mail in fetched))
        return (f"Read {summary.fetched} new email{'s' if summary.fetched != 1 else ''}: {summary.done} analyzed, "
                f"{summary.failed} failed, {summary.skipped} already known.")

    async def _analyze(self, mailbox_id: str, emails: list[RawEmail]) -> list[dict]:
        subgraph = build_email_subgraph(self._llm, self._categories)
        async with self._saver() as saver:
            graph = build_parent_graph(subgraph, lambda: [asdict(mail) for mail in emails], saver)
            config = run_config(f"mailbox-{mailbox_id}-{uuid4().hex}", self._concurrency)
            final = await graph.ainvoke({}, config)
        return final.get("results", [])

    @staticmethod
    def _row(mailbox_id: str, record: dict) -> PipelineResult:
        sentiment, category = record.get("sentiment") or {}, record.get("category") or {}
        return PipelineResult(
            mailbox_id=mailbox_id, message_id=record["message_id"], subject=record["subject"],
            sender=record["sender"], received_at=record.get("date"), sentiment_label=sentiment.get("label", ""),
            sentiment_score=sentiment.get("score"), category=category.get("category", ""),
            confidence=category.get("confidence"), status=record["status"], failure_code=record["code"])

    async def run_due(self, enqueue: Callable[[str], Any]) -> int:
        """Queue every active mailbox whose interval has passed; returns how many."""
        now, queued = datetime.now(UTC), 0
        for row in await self._sources.due(now):
            last = row.last_run_at and _aware(row.last_run_at)
            if last is None or now - last >= timedelta(minutes=row.interval_minutes):
                await enqueue(row.uuid)
                queued += 1
        return queued
