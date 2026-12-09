import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, TypedDict

from ai_kit.graph.fanout import dispatch
from ai_kit.graph.gate import gate
from ai_kit.graph.isolated import isolated
from ai_kit.graph.outcome import Outcome, collect
from ai_kit.graph.runner import BatchRunner
from ai_kit.llm.base import ModelError
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph


@dataclass
class Row:
    id: str
    resume_ids: list[str]
    status: str = "pending"
    paused: bool = False
    done: int = 0
    failed: int = 0
    finished_at: datetime | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class Store:
    def __init__(self, *rows):
        self.rows = {row.id: row for row in rows}

    async def get(self, batch_id):
        return self.rows.get(batch_id)

    async def change(self, batch_id, **values):
        row = self.rows.get(batch_id)
        if row is None:
            return False
        for name, value in values.items():
            setattr(row, name, value)
        row.updated_at = datetime.now(UTC)
        return True


class State(TypedDict):
    batch_id: str
    ids: list[str]
    outcomes: Annotated[list[Outcome], collect]


class Worker(TypedDict):
    batch_id: str
    item: str
    failed: bool
    outcomes: list[Outcome]


class World:
    def __init__(self, store, fail=(), limit=2):
        self.store, self.fail, self.limit = store, set(fail), limit
        self.crash, self.during = False, None
        self.saver, self.ran, self.running, self.peak, self.limit_reads = InMemorySaver(), [], 0, 0, 0

        async def paused(batch_id):
            return self.store.rows[batch_id].paused

        async def work(state):
            self.running += 1
            self.peak = max(self.peak, self.running)
            await asyncio.sleep(0.01)
            self.running -= 1
            self.ran.append(state["item"])
            if state["item"] in self.fail:
                raise ModelError("model_unauthorized")
            return {"outcomes": [{"item_id": state["item"], "status": "done", "code": ""}]}

        guarded = gate(paused)(isolated(work, item_key="item"))

        async def node(state):
            if self.crash:
                raise RuntimeError("database went away")  # outside isolated, as a lost connection would be
            if self.during:
                act, self.during = self.during, None
                await act()
            return await guarded(state)

        self.step = node
        self.runner = BatchRunner(store, self.build, self.initial, self.concurrency, self.saving)

    def build(self, saver):
        graph = StateGraph(State)
        graph.add_node("dispatch", lambda state: {})
        graph.add_node("worker", self.step)
        graph.add_conditional_edges(
            "dispatch", lambda s: dispatch("worker", [{"batch_id": s["batch_id"], "item": i} for i in s["ids"]]),
            ["worker"])
        graph.add_edge(START, "dispatch")
        graph.add_edge("worker", END)
        return graph.compile(checkpointer=saver)

    @staticmethod
    def initial(batch, item_ids=None):
        return {"batch_id": batch.id, "ids": batch.resume_ids if item_ids is None else item_ids, "outcomes": []}

    def concurrency(self):
        self.limit_reads += 1
        return self.limit

    @asynccontextmanager
    async def saving(self):
        yield self.saver


def world(*ids, fail=(), **row):
    store = Store(Row("b1", list(ids), **row))
    return World(store, fail), store.rows["b1"]


def test_start_marks_completed_when_all_items_pass():
    w, row = world("a", "b", "c")
    asyncio.run(w.runner.start("b1"))
    assert (row.status, row.done, row.failed) == ("completed", 3, 0) and row.finished_at is not None


def test_start_marks_partial_when_one_fails_and_counts_both():
    w, row = world("a", "b", "c", fail={"b"})
    asyncio.run(w.runner.start("b1"))
    assert (row.status, row.done, row.failed) == ("partial", 2, 1)


def test_all_failed_marks_failed():
    w, row = world("a", "b", fail={"a", "b"})
    asyncio.run(w.runner.start("b1"))
    assert (row.status, row.done, row.failed) == ("failed", 0, 2)


def test_pause_then_resume_finishes_the_batch():
    w, row = world("a", "b", "c")

    async def scenario():
        await w.runner.pause("b1")
        await w.runner.start("b1")
        stopped = (row.status, row.done, list(w.ran))
        await w.runner.resume("b1")
        return stopped

    assert asyncio.run(scenario()) == ("paused", 0, [])
    assert (row.status, row.done, row.paused) == ("completed", 3, False)


def test_pause_on_a_finished_batch_changes_nothing():
    w, row = world("a", status="completed")
    asyncio.run(w.runner.pause("b1"))
    assert (row.status, row.paused) == ("completed", False)


def test_resume_on_a_batch_not_paused_changes_nothing():
    w, row = world("a", status="processing")
    asyncio.run(w.runner.resume("b1"))
    assert row.status == "processing" and w.ran == []


def test_resume_continues_a_batch_cut_off_by_a_crash():
    w, row = world("a", "b", status="processing", updated_at=datetime.now(UTC) - timedelta(hours=2))
    assert w.runner.can_resume(row)
    asyncio.run(w.runner.resume("b1"))
    assert (row.status, row.done) == ("completed", 2)


def test_retry_failed_runs_only_the_failed_items():
    w, row = world("a", "b", "c", fail={"b"})

    async def scenario():
        await w.runner.start("b1")
        w.fail.clear()
        w.ran.clear()
        await w.runner.retry_failed("b1")

    asyncio.run(scenario())
    assert w.ran == ["b"] and (row.status, row.done, row.failed) == ("completed", 3, 0)


def test_a_missing_batch_is_ignored():
    w, _ = world("a")
    for call in (w.runner.start, w.runner.pause, w.runner.resume, w.runner.retry_failed):
        asyncio.run(call("missing"))
    assert w.ran == []


def test_concurrency_is_read_at_start_and_not_during_the_run():
    w, row = world("a", "b", "c", "d", "e", "f")
    asyncio.run(w.runner.start("b1"))
    assert w.limit_reads == 1 and w.peak == 2


def test_pause_leaves_the_status_alone_until_the_run_stops():
    w, row = world("a", status="processing")
    asyncio.run(w.runner.pause("b1"))
    assert (row.status, row.paused) == ("processing", True)


def test_pausing_mid_run_ends_paused_and_a_resume_click_during_the_drain_does_nothing():
    w, row = world("a", "b", "c", "d", "e", "f")
    seen = {}

    async def act():
        await w.runner.pause("b1")
        await w.runner.resume("b1")  # the run is still draining: nothing to resume yet
        seen["during"] = (row.status, row.paused)

    w.during = act
    asyncio.run(w.runner.start("b1"))
    assert seen["during"] == ("processing", True)
    assert (row.status, row.paused) == ("paused", True) and row.done < 6

    asyncio.run(w.runner.resume("b1"))
    assert (row.status, row.done, row.paused) == ("completed", 6, False)


def test_a_crash_inside_the_run_fails_the_batch_and_retry_runs_everything_not_done():
    w, row = world("a", "b", "c")
    w.crash = True
    asyncio.run(w.runner.start("b1"))
    assert (row.status, row.failed) == ("failed", 3)
    w.crash = False
    asyncio.run(w.runner.retry_failed("b1"))
    assert (row.status, row.done, row.failed) == ("completed", 3, 0)


def test_retry_failed_may_start_from_the_status_a_retry_request_leaves():
    w, row = world("a", "b", fail={"b"})
    asyncio.run(w.runner.start("b1"))
    w.fail.clear()
    row.status = "pending"  # what BatchService.retry_failed sets when it queues the job
    asyncio.run(w.runner.retry_failed("b1"))
    assert (row.status, row.done, row.failed) == ("completed", 2, 0)
