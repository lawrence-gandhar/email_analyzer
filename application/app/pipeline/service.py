"""One run of one mailbox: fetch, filter, skip what is stored, analyze in parallel, store, move the bookmark."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol
from uuid import uuid4

from ai_kit.graph.failures import failure_code
from ai_kit.graph.fanout import run_config
from ai_kit.jobs import STALE_AFTER
from ai_kit.llm.base import LanguageModel
from service_kit.columns import new_id

from app.clientbook import BLOCKED, Book
from app.mail_providers.base import Connection, ProviderError, RawEmail
from app.pipeline.graph import build_parent_graph
from app.pipeline.models import PipelineResult
from app.pipeline.repository import ResultRepository
from app.pipeline.subgraph import build_email_subgraph
from app.promptspec import INBOUND_TASKS, RULES_VERSION, SENT_FULL, SENT_TASKS, Prompt, compose, digest
from app.mailrules import address_of
from app.money import cost_of
from app.runstate import KIND_BACKFILL, KIND_EMAIL, KIND_MAILBOX, RUNNING, RunTracker

FETCH_LIMIT = 50
BACKFILL_DAYS = 90  # how far back "Look back" reaches for mail that has no observations
LOCAL = "local"  # the mailbox kind whose mail the companion app sends
NO_RULES = "No filter rules are on, so nothing was read."
CLIENT_OFF = "This sender is ignored or their client is off, so their mail is not analyzed."
RuleSet = Sequence[Any]
# Tells a Staff member something: (username, title, text, tone).
Notify = Callable[..., Awaitable[None]]  # and where to read more
logger = logging.getLogger(__name__)


def backfill_since() -> datetime:
    return datetime.now(UTC) - timedelta(days=BACKFILL_DAYS)


class MailboxSources(Protocol):
    """What a run needs from the mailbox and filter features, handed in so the packages stay apart."""

    async def get(self, mailbox_id: str) -> Any | None: ...
    async def connection(self, row: Any) -> Connection: ...
    async def uploaded(self, row: Any) -> Any: ...
    async def rules(self, mailbox_id: str) -> RuleSet: ...
    async def record(self, mailbox_id: str, **values) -> None: ...
    async def due(self, now: datetime) -> list[Any]: ...
    async def prompts(self, mailbox_id: str) -> dict[str, Prompt]: ...
    def matches(self, email: RawEmail, rules: RuleSet, sent: bool = False) -> bool: ...
    async def book(self, row: Any) -> Book: ...
    async def track(self, row: Any, provider: Any) -> list: ...
    async def found(self, row: Any, records: list[dict]) -> None: ...
    async def noticed(self, row: Any, records: list[dict]) -> None: ...


@dataclass(frozen=True)
class _Analysis:
    """What one run analyzes with: the model, the prompts in force and the prices."""

    model: str
    categories: list[str]
    prompts: dict[str, Prompt]
    prices: tuple[Decimal | None, Decimal | None]
    tasks: tuple[str, ...] = INBOUND_TASKS
    services: tuple[str, ...] = ()

    @property
    def hashes(self) -> dict[str, str]:
        return {task: digest(compose(task, self.prompts[task].instructions, self.categories, self.services)) for task in self.tasks}

    @property
    def key(self) -> str:
        return digest(self.model, *self.hashes.values())

    def provenance(self, record: dict) -> dict:
        """The columns that say how this result came to be and what it cost."""
        source = record.get("source")  # set when the answers were copied from an earlier result
        used, hashes, tasks = record.get("usage") or {}, self.hashes, {}
        for task in self.tasks:
            # A copy cost nothing; it names the versions in force now, whose wording is the source's.
            spent = {"unreported": 0, "input_tokens": 0, "output_tokens": 0} if source else used.get(task)
            known = spent is not None and not spent["unreported"]
            tasks[task] = {"version_id": self.prompts[task].version_id, "label": self.prompts[task].label,
                           "hash": hashes[task], "rules": RULES_VERSION,
                           "input_tokens": spent["input_tokens"] if known else None,
                           "output_tokens": spent["output_tokens"] if known else None}
        made = json.dumps({"categories": self.categories, "tasks": tasks})
        if source:
            return {"model": self.model, "model_version": source["model_version"], "prompts": made,
                    "analysis_key": self.key, "input_tokens": 0, "output_tokens": 0, "cost": Decimal(0),
                    "reused_from": source["id"]}
        complete = bool(used) and not any(spent["unreported"] for spent in used.values())
        sent = sum(spent["input_tokens"] for spent in used.values()) if complete else None
        answered = sum(spent["output_tokens"] for spent in used.values()) if complete else None
        return {"model": self.model, "model_version": next((s["model"] for s in used.values() if s["model"]), ""),
                "prompts": made, "analysis_key": self.key,
                "input_tokens": sent, "output_tokens": answered, "cost": cost_of(sent, answered, *self.prices),
                "reused_from": ""}


@dataclass
class RunSummary:
    fetched: int = 0
    matched: int = 0
    done: int = 0
    failed: int = 0
    skipped: int = 0


class _Log:
    """Says what a run is doing to its tracker. A tracker that fails is logged and never fails the run."""

    def __init__(self, tracker: RunTracker | None, run_id: str) -> None:
        self._tracker, self._run_id = tracker, run_id

    async def __call__(self, node: str, state: str, text: str = "", item: str = "", total: int | None = None,
                       progress: tuple[str, int, int] | None = None, batch: str = "",
                       failure: dict | None = None, key: str = "") -> None:
        if self._tracker and self._run_id:
            await self.guard(self._tracker.event(self._run_id, node, state, text, item, total, progress, batch,
                                                 failure, key))

    async def queued(self, emails: list[dict]) -> None:
        if self._tracker and self._run_id:
            await self.guard(self._tracker.queued(self._run_id, emails))

    async def guard(self, call):
        try:
            return await call
        except Exception:  # noqa: BLE001
            logger.exception("could not record run activity for %s", self._run_id)
            return None


def _ours(mail: RawEmail, row: Any) -> bool:
    """Whether this mailbox sent it."""
    return address_of(mail.sender) == row.username.strip().lower()


def _recipients(mail: RawEmail) -> str:
    return " ".join(dict.fromkeys(filter(None, map(address_of, (*mail.to, *mail.cc)))))


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class PipelineService:
    def __init__(self, sources: MailboxSources, results: ResultRepository, provider_factory: Callable,
                 llm: LanguageModel, categories: list[str], *, max_concurrency: int = 2,
                 saver: Callable[[], AbstractAsyncContextManager] = lambda: nullcontext(None),
                 notify: Notify | None = None, tracker: RunTracker | None = None, model: str = "",
                 prices: tuple[Decimal | None, Decimal | None] = (None, None),
                 services: tuple[str, ...] = (),
                 follow_up: Callable[..., Awaitable] | None = None,
                 after_run: Callable[..., Awaitable] | None = None) -> None:
        self._sources, self._results, self._provider = sources, results, provider_factory
        self._llm, self._categories, self._concurrency, self._saver = llm, categories, max_concurrency, saver
        self._notify, self._tracker, self._follow_up = notify, tracker, follow_up
        self._model, self._prices, self._services = model, prices, services
        self._after_run = after_run

    async def run_mailbox(self, mailbox_id: str, run_id: str | None = None) -> RunSummary:
        """Never raises for a mailbox or model problem: the outcome is written on the mailbox's `last_status`.

        `run_id` names a run somebody already opened in the tracker; without one a run is made when there is a tracker."""
        summary = RunSummary()
        supplied = run_id
        row = await self._sources.get(mailbox_id)
        if row is None or not row.is_active:
            await self._abandon(row, supplied, "The mailbox is disabled or gone.")
            return summary
        if row.last_status == RUNNING and row.last_run_at and datetime.now(UTC) - _aware(row.last_run_at) < STALE_AFTER:
            await self._abandon(row, supplied, "Another run of this mailbox is already in progress.")
            return summary
        rules = await self._sources.rules(mailbox_id)
        if not any(rule.is_enabled for rule in rules) and not (await self._sources.book(row)).active:
            await self._sources.record(mailbox_id, last_status=NO_RULES, last_run_at=datetime.now(UTC))
            await self._abandon(row, supplied, NO_RULES)
            return summary
        run_id = run_id or (new_id() if self._tracker else "")
        log = await self._begin(row, run_id, KIND_MAILBOX)
        await self._sources.record(mailbox_id, last_status=RUNNING, last_run_at=datetime.now(UTC),
                                   **({"last_run_id": run_id} if run_id else {}))
        problem = False
        try:
            status = await self._run(row, rules, summary, log, run_id)
        except ProviderError as error:
            status, problem = str(error), True
        except Exception as error:  # noqa: BLE001 - the job must end cleanly; the mailbox says what happened
            status, problem = f"The run failed ({failure_code(error, 'pipeline')}). It will be tried again.", True
        await self._sources.record(mailbox_id, last_status=status, last_run_at=datetime.now(UTC))
        failed = await self._end(run_id, "failed" if problem else "done", status)
        trouble = bool(problem or summary.failed or failed)
        # A local mailbox runs once per batch; its good news is told once, when the app finishes its sync.
        if trouble or row.provider_kind != LOCAL:
            await self._tell(row, status, "danger" if trouble else "success", run_id, failed)
        await self._follow(row)
        if not problem and self._after_run is not None:
            try:
                await self._after_run(row)
            except Exception:  # noqa: BLE001 - the next sync tries again
                logger.exception("could not queue what is still waiting for mailbox %s", row.uuid)
        return summary

    async def _open(self, row) -> tuple[Any, str]:
        """The mailbox's mail, and how the log says it is ready."""
        if row.provider_kind == LOCAL:
            return await self._sources.uploaded(row), "Reading the mail the companion app sent."
        provider = self._provider(row.provider_kind, await self._sources.connection(row))
        return provider, f"Ready to read {row.host}:{row.port}."

    async def _tell(self, row, status: str, tone: str, run_id: str = "",
                    failed: Sequence[tuple[str, int]] = ()) -> None:
        """A finished run is reported to the mailbox's owner; failing to say so never fails the run."""
        if self._notify is None:
            return
        try:
            steps = "; ".join(f"{step} failed for {count} email{'s' if count != 1 else ''}" for step, count in failed)
            title = "Run finished with problems" if tone == "danger" else "Run finished"
            await self._notify(row.owner_username, f"{title}: {row.name}", f"{status} {steps}." if steps else status,
                               tone, *([f"/results?run={run_id}"] if run_id else []))
        except Exception:  # noqa: BLE001
            logger.exception("could not store the notification for mailbox %s", row.uuid)

    async def _follow(self, row) -> None:
        """What is worked out from a mailbox's results once they change; failing never fails the run."""
        if self._follow_up is None:
            return
        try:
            await self._follow_up(row)
        except Exception:  # noqa: BLE001
            logger.exception("could not follow up the run of mailbox %s", row.uuid)

    async def run_tracked(self, run_id: str) -> None:
        """A run somebody opened in the tracker: what to do is in its details."""
        meta = await self._tracker.meta(run_id) if self._tracker else None
        if meta is None:
            return  # the run expired before a worker got to it
        if meta.get("kind") == KIND_EMAIL:
            await self.analyze_one(meta["mailbox_id"], run_id, meta.get("target", ""))
        elif meta.get("kind") == KIND_BACKFILL:
            await self.backfill(meta["mailbox_id"], run_id)
        else:
            await self.run_mailbox(meta["mailbox_id"], run_id)

    async def backfill(self, mailbox_id: str, run_id: str | None = None) -> None:
        """Analyze again the recent mail that has no observations. Only observations are handed on: old asks are
        not put on the open loops queue, and the mailbox's bookmark stays where it is."""
        row = await self._sources.get(mailbox_id)
        reason = ""
        if row is None or not row.is_active:
            reason = "The mailbox is disabled or gone."
        elif not row.track_loops:
            reason = "Turn on Track open loops and clients first."
        elif row.last_status == RUNNING and row.last_run_at and datetime.now(UTC) - _aware(row.last_run_at) < STALE_AFTER:
            reason = "Another run of this mailbox is already in progress."
        if reason:
            await self._abandon(row, run_id, reason)
            return
        run_id = run_id or (new_id() if self._tracker else "")
        log = await self._begin(row, run_id, KIND_BACKFILL)
        await self._sources.record(mailbox_id, last_status=RUNNING, last_run_at=datetime.now(UTC),
                                   **({"last_run_id": run_id} if run_id else {}))
        problem, tally = False, {"done": 0, "failed": 0, "gone": 0}
        try:
            status = await self._look_back(row, log, run_id, tally)
        except ProviderError as error:
            status, problem = str(error), True
        except Exception as error:  # noqa: BLE001 - the job must end cleanly; the mailbox says what happened
            status, problem = f"Looking back failed ({failure_code(error, 'pipeline')}). Start it again.", True
        await self._sources.record(mailbox_id, last_status=status, last_run_at=datetime.now(UTC))
        failed = await self._end(run_id, "failed" if problem else "done", status)
        await self._tell(row, status, "danger" if problem or tally["failed"] else "success", run_id, failed)
        await self._follow(row)

    async def _look_back(self, row, log: "_Log", run_id: str, tally: dict[str, int]) -> str:
        await log("connect", "running", f"Preparing the connection to {row.host or row.name}.")
        provider, ready = await self._open(row)
        await log("connect", "done", ready)
        waiting = [result.message_id for result in await self._results.unobserved(row.uuid, backfill_since())]
        await log("fetch", "running", f"Looking for {len(waiting)} emails on the mail server.", total=len(waiting))
        for start in range(0, len(waiting), FETCH_LIMIT):
            wanted = waiting[start:start + FETCH_LIMIT]
            mails = [mail for message_id in wanted
                     if (mail := await asyncio.to_thread(provider.find, message_id)) is not None]
            tally["gone"] += len(wanted) - len(mails)
            book = await self._sources.book(row)
            mails = [mail for mail in mails if book.verdict(mail) != BLOCKED]
            if not mails:
                continue
            records = await self._analyze(row.uuid, mails, log, run_id, total=len(waiting), reuse=False)
            kept = await self._results.existing_ids(row.uuid, [r["message_id"] for r in records])  # not deleted since
            records = [r for r in records if r["message_id"] in kept]
            done = [r for r in records if r["status"] == "done"]
            await self._results.replace([self._row(row.uuid, record, run_id) for record in done])
            # A failed try never replaces a good result; it is filed as history so that its cost is still counted.
            failed = [self._row(row.uuid, r, run_id) for r in records if r["status"] != "done"]
            for result in failed:
                result.superseded = True
            await self._results.store(failed)
            tally["done"], tally["failed"] = tally["done"] + len(done), tally["failed"] + len(failed)
            try:
                await self._sources.noticed(row, done)
            except Exception as error:  # noqa: BLE001 - the results are stored
                logger.warning("could not store observations", extra={"context": {"error": type(error).__name__}})
                await log("store", "running", "The observations could not be updated.")
            await self._sources.record(row.uuid, last_run_at=datetime.now(UTC))  # still alive: nothing else starts
        await log("fetch", "done", f"Found {len(waiting) - tally['gone']} of {len(waiting)}.")
        await log("store", "done", f"Stored {tally['done']} result{'s' if tally['done'] != 1 else ''}.")
        return (f"Looked back at {len(waiting)} email{'s' if len(waiting) != 1 else ''}: {tally['done']} analyzed, "
                f"{tally['failed']} failed, {tally['gone']} no longer on the mail server.")

    async def analyze_one(self, mailbox_id: str, run_id: str, message_id: str) -> None:
        """Run one stored email through the pipeline again. The mailbox's bookmark and status are left alone."""
        row = await self._sources.get(mailbox_id)
        if row is None or not row.is_active:
            await self._abandon(row, run_id, "The mailbox is disabled or gone.")
            return
        if not await self._results.existing_ids(row.uuid, [message_id]):
            await self._abandon(row, run_id, "The email has been deleted.")
            return
        log = await self._begin(row, run_id, KIND_EMAIL, message_id)
        stage = "connect"
        try:
            await log("connect", "running", f"Preparing the connection to {row.host or row.name}.")
            provider, ready = await self._open(row)
            await log("connect", "done", ready)
            stage = "fetch"
            await log("fetch", "running", "Looking for the email on the mail server.")
            mail = await asyncio.to_thread(provider.find, message_id)
            if mail is None:
                await log("fetch", "failed", "The email is no longer on the mail server.")
                await self._end(run_id, "failed", "The email is no longer on the mail server.")
                return
            if (await self._sources.book(row)).verdict(mail, sent=_ours(mail, row)) == BLOCKED:
                await log("fetch", "failed", CLIENT_OFF)
                await self._end(run_id, "failed", CLIENT_OFF)
                return
            await log("fetch", "done", f"Found “{mail.subject or '(no subject)'}”.")
            records = await self._analyze(row.uuid, [mail], log, run_id, total=1, reuse=False)  # asked for: a real run
            if _ours(mail, row):
                records = [record | {"recipients": _recipients(mail)} for record in records]
            stage = "store"
            if not await self._results.existing_ids(row.uuid, [message_id]):  # deleted while the model worked
                await self._end(run_id, "failed", "The email has been deleted.")
                return
            await log("store", "running", "Replacing the stored result.")
            await self._results.replace([self._row(row.uuid, record, run_id) for record in records])
            await self._found(row, records, log)
            await log("store", "done", "Stored 1 result.")
            broke = any(record["status"] != "done" for record in records)
            said = "The email could not be analyzed." if broke else "The email was analyzed again."
            failed = await self._end(run_id, "failed" if broke else "done", said)
            if broke:
                await self._tell(row, said, "danger", run_id, failed)
            await self._follow(row)
        except Exception as error:  # noqa: BLE001 - the job must end cleanly; the run says what happened
            text = str(error) if isinstance(error, ProviderError) else f"The run failed ({failure_code(error, 'pipeline')})."
            await log(stage, "failed", text)
            await self._end(run_id, "failed", text)

    async def _run(self, row, rules: RuleSet, summary: RunSummary, log: "_Log", run_id: str) -> str:
        stage = "connect"
        try:
            await log("connect", "running", f"Preparing the connection to {row.host or row.name}.")
            provider, ready = await self._open(row)
            await log("connect", "done", ready if row.provider_kind == LOCAL
                      else f"{ready[:-1]} as {row.username}.")
            stage = "fetch"
            since = f" after message {row.last_uid}" if row.last_uid else ""
            await log("fetch", "running", f"Reading up to {FETCH_LIMIT} emails{since}.")
            fetched: list[RawEmail] = await asyncio.to_thread(provider.fetch, row.last_uid, FETCH_LIMIT)
            summary.fetched = len(fetched)
            await log("fetch", "done", f"Fetched {len(fetched)} email{'s' if len(fetched) != 1 else ''}.")
            stage = "filter"
            await log("filter", "running", f"Checking {len(fetched)} emails against your rules.")
            book = await self._sources.book(row)
            wanted = [mail for mail in fetched if book.reads(mail, self._sources.matches(mail, rules))]
            summary.matched = len(wanted)
            await log("filter", "done", f"{len(wanted)} of {len(fetched)} match your rules.")
            stage = "dedupe"
            known = await self._results.existing_ids(row.uuid, [mail.message_id for mail in wanted])
            fresh = [mail for mail in wanted if mail.message_id not in known]
            summary.skipped = len(wanted) - len(fresh)
            await log("dedupe", "done", f"{summary.skipped} already stored, {len(fresh)} new.", total=len(fresh))
            records = await self._analyze(row.uuid, fresh, log, run_id, total=len(fresh)) if fresh else []
            stage = "store"
            await log("store", "running", f"Storing {len(records)} result{'s' if len(records) != 1 else ''}.")
            await self._results.store([self._row(row.uuid, record, run_id) for record in records])
            sent = await self._sent(row, rules, provider, log, run_id)
            await self._found(row, records + sent, log)
            await log("store", "done", f"Stored {len(records)} result{'s' if len(records) != 1 else ''}.")
        except Exception as error:
            await log(stage, "failed", str(error) if isinstance(error, ProviderError) else
                      f"Failed ({failure_code(error, 'pipeline')}).")
            raise
        summary.done = sum(r["status"] == "done" for r in records)
        summary.failed = len(records) - summary.done
        if fetched:  # only now: a run that broke above is fetched again next time
            await self._sources.record(row.uuid, last_uid=max(mail.uid for mail in fetched))
        status = (f"Read {summary.fetched} new email{'s' if summary.fetched != 1 else ''}: {summary.done} analyzed, "
                  f"{summary.failed} failed, {summary.skipped} already known.")
        full = [r for r in sent if r["sentiment"] is not None or r["status"] != "done"]
        if full:
            status += f" {len(full)} sent email{'s' if len(full) != 1 else ''} analyzed."
        sent_failed = sum(r["status"] != "done" for r in sent)
        if sent_failed:
            status += f" {sent_failed} of your sent emails failed."
        checked = sum(r["promised"] for r in sent)
        if checked:
            status += f" {checked} of your replies checked for promises."
        summary.failed += sent_failed  # so that the owner is told
        return status

    async def _track(self, row, provider, log: "_Log") -> list:
        """Record who wrote to whom. The run's results are already stored, so a failure here only waits for the
        next run."""
        try:
            return await self._sources.track(row, provider)
        except Exception as error:  # noqa: BLE001
            logger.warning("could not update the mail ledger", extra={"context": {"error": type(error).__name__}})
            await log("store", "running", "The mail ledger could not be updated; the next run tries again.")
            return []

    async def _sent(self, row, rules: RuleSet, provider, log: "_Log", run_id: str) -> list[dict]:
        """Analyze the mail we sent: in full what matches the rules, and for its promises what we newly sent in a
        tracked conversation. One that is both is analyzed once. Nothing here fails the run: what arrived is
        already stored, and an unmoved bookmark has the Sent folder read again."""
        replies = {item.mail.message_id: item.mail for item in await self._track(row, provider, log)}
        try:
            fetched = await asyncio.to_thread(provider.fetch_sent, row.last_sent_uid, FETCH_LIMIT)
            mails = {mail.message_id: mail for mail in fetched} | replies
            groups: dict[tuple[str, ...], list[RawEmail]] = {}
            known = await self._results.existing_ids(row.uuid, list(mails))
            book = await self._sources.book(row)
            for message_id, mail in mails.items():
                if book.verdict(mail, sent=True) == BLOCKED:
                    continue
                tasks = (SENT_FULL if book.reads(mail, self._sources.matches(mail, rules, True), True) else ()) \
                    + (SENT_TASKS if message_id in replies else ())
                if tasks and message_id not in known:
                    groups.setdefault(tasks, []).append(mail)
            records = []
            for tasks, group in groups.items():
                found = await self._analyze(row.uuid, group, log, run_id, total=len(group), sent=True, tasks=tasks)
                records += [record | {"promised": "promises" in tasks,
                                      "recipients": _recipients(mails[record["message_id"]])} for record in found]
            await self._results.store([self._row(row.uuid, record, run_id) for record in records])
            if fetched:
                await self._sources.record(row.uuid, last_sent_uid=max(mail.uid for mail in fetched))
        except Exception as error:  # noqa: BLE001
            logger.warning("could not read sent mail", extra={"context": {"error": type(error).__name__}})
            await log("store", "running", "Your sent mail could not be checked; the next run tries again.")
            return []
        return records

    async def _found(self, row, records: list[dict], log: "_Log") -> None:
        """Hand on what needs acting on. The results are stored, so a failure here loses only the queue entry."""
        try:
            await self._sources.found(row, [record for record in records if record["status"] == "done"])
        except Exception as error:  # noqa: BLE001
            logger.warning("could not update the open loops", extra={"context": {"error": type(error).__name__}})
            await log("store", "running", "The open loops and observations could not be updated.")

    async def _analyze(self, mailbox_id: str, emails: list[RawEmail], log: "_Log", run_id: str,
                       total: int = 0, reuse: bool = True, sent: bool = False,
                       tasks: tuple[str, ...] | None = None) -> list[dict]:
        ids = {mail.message_id: new_id() for mail in emails}  # known early, so a failure can point at its result

        async def trace(box: str, state: str, text: str, subject: str, progress=None, failure=None, key="") -> None:
            if failure is not None:
                found = ids.get(failure["key"])
                failure = failure | {"href": f"/results/{found}" if found else ""}
            await log(box, state, text, subject, total=total, progress=progress, batch=batch, failure=failure, key=key)

        # Read once, so every email of the run is analyzed with the same versions.
        analysis = _Analysis(self._model, self._categories, await self._sources.prompts(mailbox_id), self._prices,
                             tasks or (SENT_TASKS if sent else INBOUND_TASKS), self._services)
        batch = ":".join(("out", *analysis.tasks) if sent else ("in",))

        async def lookup(body_hash: str) -> dict | None:
            found = await self._results.find_by_hash(mailbox_id, body_hash, analysis.key)
            return self._reusable(found) if found else None

        await log.queued([{"key": mail.message_id, "subject": mail.subject or "(no subject)", "sender": mail.sender,
                           "direction": "out" if sent else "in", "steps": 1 + len(analysis.tasks)} for mail in emails])
        subgraph = build_email_subgraph(self._llm, self._categories, trace if run_id else None,
                                        lookup if reuse else None, analysis.prompts, sent, self._services,
                                        analysis.tasks)
        async with self._saver() as saver:
            graph = build_parent_graph(subgraph, lambda: [asdict(mail) for mail in emails], saver)
            thread = f"mailbox-{mailbox_id}-{uuid4().hex}"
            try:
                final = await graph.ainvoke({}, run_config(thread, self._concurrency))
            finally:  # the progress holds whole bodies and nothing resumes it
                if saver is not None:
                    await saver.adelete_thread(thread)
        # Each result carries its id, so what was found in it can point back to it.
        return [record | {"provenance": analysis.provenance(record), "id": ids[record["message_id"]],
                          "direction": "out" if sent else "in"} for record in final.get("results", [])]

    async def _begin(self, row, run_id: str, kind: str, target: str = "") -> "_Log":
        log = _Log(self._tracker, run_id)
        if self._tracker and run_id:
            await log.guard(self._tracker.begin(run_id, owner=row.owner_username, mailbox_id=row.uuid,
                                                mailbox_name=row.name, kind=kind, target=target))
        return log

    async def _end(self, run_id: str, status: str, summary: str) -> list[tuple[str, int]]:
        """The steps that failed, as the tracker counted them."""
        if self._tracker and run_id:
            return await _Log(self._tracker, run_id).guard(self._tracker.finish(run_id, status, summary)) or []
        return []

    async def _abandon(self, row, run_id: str | None, reason: str) -> None:
        """A run somebody opened that cannot start still has to end, or its panel would wait for ever."""
        if run_id and self._tracker and row is not None:
            await self._begin(row, run_id, KIND_MAILBOX)
            await self._end(run_id, "failed", reason)

    @staticmethod
    def _reusable(row: PipelineResult) -> dict:
        """What a stored result says, in the shape the AI steps produce, for the same text arriving again."""
        return {"sentiment": {"label": row.sentiment_label, "score": row.sentiment_score,
                              "reason": row.sentiment_reason, "evidence": json.loads(row.sentiment_evidence or "[]")},
                "category": {"category": row.category, "confidence": row.confidence, "reason": row.category_reason,
                             "evidence": json.loads(row.category_evidence or "[]")},
                "summary": row.summary, "signals": json.loads(row.signals or "{}"),
                "source": {"id": row.uuid, "model_version": row.model_version}}

    @staticmethod
    def _row(mailbox_id: str, record: dict, run_id: str = "") -> PipelineResult:
        sentiment, category = record.get("sentiment") or {}, record.get("category") or {}
        return PipelineResult(
            uuid=record["id"], mailbox_id=mailbox_id, direction=record["direction"],
            signals=json.dumps(record.get("signals") or {}), message_id=record["message_id"], subject=record["subject"],
            sender=record["sender"], received_at=record.get("date"), sentiment_label=sentiment.get("label", ""),
            sentiment_score=sentiment.get("score"), category=category.get("category", ""),
            confidence=category.get("confidence"), status=record["status"], failure_code=record["code"],
            recipients=record.get("recipients", ""),
            run_id=run_id or None, uid=record.get("uid"), body=record.get("body", ""), quoted=record.get("quoted", ""),
            body_hash=record.get("body_hash", ""), summary=record.get("summary", ""),
            sentiment_reason=sentiment.get("reason", ""), sentiment_evidence=json.dumps(sentiment.get("evidence") or []),
            category_reason=category.get("reason", ""), category_evidence=json.dumps(category.get("evidence") or []),
            **record["provenance"])

    async def run_due(self, enqueue: Callable[[str], Any]) -> int:
        """Queue every active mailbox whose interval has passed; returns how many."""
        now, queued = datetime.now(UTC), 0
        for row in await self._sources.due(now):
            last = row.last_run_at and _aware(row.last_run_at)
            if last is None or now - last >= timedelta(minutes=row.interval_minutes):
                await enqueue(row.uuid)
                queued += 1
        return queued
