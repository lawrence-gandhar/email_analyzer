"""What the pipeline calls to say what it is doing: events go to Redis; the finished run goes to the database."""

import asyncio
import json
from datetime import UTC, datetime

from app.runs.models import PipelineRun
from app.runs.repository import RunRepository
from app.runs.store import RunStore
from app.runstate import NODES, PER_EMAIL, RUN


def _now() -> datetime:
    return datetime.now(UTC)


class Counts:
    """How many emails a box has started, finished and failed."""

    def __init__(self) -> None:
        self.running = self.done = self.failed = 0
        self.totals: dict[str, int] = {}  # batch of emails -> how many it holds; received and sent mail are batches
        self.paragraphs: dict[str, tuple[int, int]] = {}  # email -> (paragraphs processed, paragraphs in all)

    @property
    def total(self) -> int:
        return sum(self.totals.values())

    def caption(self) -> str:
        text = f"{self.done} of {self.total} done" if self.total else f"{self.done} done"
        text += f", {self.failed} failed" if self.failed else ""
        done, total = (sum(found) for found in zip(*self.paragraphs.values(), strict=True)) if self.paragraphs else (0, 0)
        return text + (f" · {done} of {total} paragraphs" if total else "")

    def state(self) -> str:
        if self.done + self.failed < self.total or self.running:
            return "running"
        return "failed" if self.failed else "done"


class RunTracker:
    """One per job: the counts and the order of events belong to the run this job is working on."""

    def __init__(self, store: RunStore, repository: RunRepository) -> None:
        self._store, self._repository = store, repository
        self._lock = asyncio.Lock()  # stream ids must only grow, so events are written one at a time
        self._seq: dict[str, int] = {}
        self._counts: dict[str, dict[str, Counts]] = {}
        self._graph: dict[str, dict[str, dict]] = {}
        self._items: dict[str, dict[str, dict]] = {}  # run -> message id -> that email's state

    async def meta(self, run_id: str) -> dict | None:
        return await self._store.meta(run_id)

    async def begin(self, run_id: str, *, owner: str, mailbox_id: str, mailbox_name: str, kind: str,
                    target: str = "") -> None:
        await self._store.create(owner=owner, mailbox_id=mailbox_id, mailbox_name=mailbox_name, kind=kind,
                                 target=target, run_id=run_id)
        self._counts[run_id] = {node: Counts() for node in PER_EMAIL}
        self._graph[run_id] = {key: {"state": "pending", "caption": ""} for key, _label in NODES}
        self._items[run_id] = {}
        await self._write(run_id, RUN, "running", "Run started.")

    async def queued(self, run_id: str, emails: list[dict]) -> None:
        """Emails about to be analyzed, each {key, subject, sender, direction, steps}."""
        for email in emails:
            item = {name: value for name, value in email.items() if name != "key"}
            self._items.setdefault(run_id, {})[email["key"]] = item = item | {"state": "waiting", "at": _now().isoformat()}
            await self._store.put_item(run_id, email["key"], item)

    async def _moved(self, run_id: str, key: str, state: str, failure: dict | None) -> None:
        """One box started, went on or ended for this email."""
        item = self._items.get(run_id, {}).get(key)
        if item is None:
            return
        if state == "done":
            item["steps"] -= 1
        if item["state"] != "failed":  # one failed box and the email has failed, whatever the others do
            if state == "failed":
                item["state"], item["reason"] = "failed", (failure or {}).get("reason", "")
            else:
                item["state"] = "done" if item["steps"] <= 0 else "running"
        item["at"] = _now().isoformat()
        await self._store.put_item(run_id, key, item)

    async def event(self, run_id: str, node: str, state: str, text: str = "", item: str = "",
                    total: int | None = None, progress: tuple[str, int, int] | None = None,
                    batch: str = "", failure: dict | None = None, key: str = "") -> None:
        node_state, caption = state, text
        counts = self._counts.get(run_id, {}).get(node)
        if counts is not None:
            if total is not None:
                counts.totals[batch] = total
            if progress is not None:
                counts.paragraphs[progress[0]] = (progress[1], progress[2])
            if state == "progress":
                pass  # still working: only the caption's paragraph count moves
            elif state == "running":
                counts.running += 1
            else:
                counts.running = max(counts.running - 1, 0)
                counts.done += state == "done"
                counts.failed += state == "failed"
            node_state, caption = counts.state(), counts.caption()
            await self._moved(run_id, key, state, failure)
        await self._write(run_id, node, state, text, item, node_state, caption, failure)

    async def finish(self, run_id: str, status: str, summary: str) -> list[tuple[str, int]]:
        """Keep the run; returns the steps that failed for some email, with how many."""
        names = dict(NODES)
        failed = [(names[node], counts.failed) for node, counts in self._counts.get(run_id, {}).items() if counts.failed]
        for node, entry in list(self._graph.get(run_id, {}).items()):
            if entry["state"] == "pending":  # never reached: say so instead of leaving it waiting
                await self._write(run_id, node, "skipped", "", "", "skipped", "Not needed in this run.")
            elif entry["state"] == "running":  # some email never got this far: the box is over all the same
                counts = self._counts[run_id].get(node)
                settled = "failed" if counts and counts.failed else "done"
                await self._write(run_id, node, settled, "", "", settled, entry["caption"])
        await self._write(run_id, RUN, status, summary)
        meta = await self._store.meta(run_id)
        if meta:  # None: its email was deleted while it ran, so there is nothing to keep
            events = await self._store.events(run_id)
            row = PipelineRun(
                uuid=run_id, owner_username=meta.get("owner", ""), mailbox_id=meta.get("mailbox_id", ""),
                mailbox_name=meta.get("mailbox_name", ""), kind=meta.get("kind", "mailbox"),
                target=meta.get("target", ""), status=status, summary=summary,
                started_at=datetime.fromisoformat(meta["started_at"]), finished_at=_now(),
                graph=json.dumps(self._graph.get(run_id, {})), log=json.dumps(events))
            await self._repository.add(row)  # the database first, so a reader always finds the run in one place or the other
            await self._store.delete(run_id)
        for table in (self._seq, self._counts, self._graph, self._items):
            table.pop(run_id, None)
        return failed

    async def _write(self, run_id: str, node: str, state: str, text: str, item: str = "",
                     node_state: str = "", caption: str = "", failure: dict | None = None) -> None:
        async with self._lock:
            seq = self._seq[run_id] = self._seq.get(run_id, 0) + 1
            if node_state and run_id in self._graph:
                self._graph[run_id][node] = {"state": node_state, "caption": caption}
            await self._store.add(run_id, {"seq": seq, "ts": _now().isoformat(), "node": node, "item": item,
                                           "state": state, "text": text, "node_state": node_state, "caption": caption}
                                          | ({"failure": failure} if failure else {}))
