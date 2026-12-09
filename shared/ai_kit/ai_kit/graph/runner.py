"""Starting, pausing, resuming and retrying a batch, whatever the batch is made of.

The graph, its input and the saver are given in; nothing here knows about resumes."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from typing import Any, Protocol

from langgraph.types import Command

from ai_kit.graph.failures import failure_code
from ai_kit.graph.fanout import run_config
from ai_kit.jobs import STALE_AFTER

UNFINISHED = ("pending", "processing", "paused")
FINISHED = ("completed", "partial", "failed")


class BatchStore(Protocol):
    """A batch row has: id, status, paused, updated_at; a run also sets done, failed and finished_at."""

    async def get(self, batch_id: str) -> Any | None: ...

    async def change(self, batch_id: str, **values) -> bool: ...


def final_status(done: int, failed: int) -> str:
    if not failed:
        return "completed"
    return "failed" if not done else "partial"


class BatchRunner:
    def __init__(self, store: BatchStore, graph_factory: Callable[[Any], Any],
                 initial: Callable[[Any, list[str] | None], dict], concurrency: Callable[[], int],
                 saver: Callable[[], AbstractAsyncContextManager]) -> None:
        """`graph_factory(saver)` gives the compiled graph; `initial(batch, item_ids)` its input (all items when
        `item_ids` is None); `concurrency()` is read once each time a run starts or continues."""
        self._store, self._graph_factory, self._initial = store, graph_factory, initial
        self._concurrency, self._saver = concurrency, saver

    @staticmethod
    def can_resume(batch) -> bool:
        """Paused, or running so long ago that the worker must have been lost."""
        if batch.status == "paused":
            return True
        updated = batch.updated_at if batch.updated_at.tzinfo else batch.updated_at.replace(tzinfo=UTC)
        return batch.status == "processing" and datetime.now(UTC) - updated >= STALE_AFTER

    async def start(self, batch_id: str) -> None:
        batch = await self._store.get(batch_id)
        if batch is not None and batch.status in ("pending", "paused"):
            await self._drive(batch)

    async def pause(self, batch_id: str) -> None:
        """Stop at the next step. A step already talking to the model finishes first."""
        batch = await self._store.get(batch_id)
        if batch is not None and batch.status in ("pending", "processing"):
            # Only the flag: the status becomes paused when the run has really stopped, so a Resume pressed
            # while steps are still finishing cannot be lost or start a second run on the same thread.
            await self._store.change(batch_id, paused=True)

    async def resume(self, batch_id: str) -> None:
        batch = await self._store.get(batch_id)
        if batch is not None and self.can_resume(batch):
            await self._store.change(batch_id, paused=False)
            await self._drive(batch)

    async def retry_failed(self, batch_id: str) -> None:
        batch = await self._store.get(batch_id)
        if batch is not None and batch.status in (*FINISHED, "pending"):  # pending: a retry was requested
            await self._drive(batch, retry=True)

    async def _drive(self, batch, retry: bool = False) -> None:
        try:
            async with self._saver() as saver:
                graph = self._graph_factory(saver)
                config = run_config(batch.id, self._concurrency())
                state = await graph.aget_state(config)
                if retry:
                    outcomes = state.values.get("outcomes", [])
                    settled = {o["item_id"] for o in outcomes if o["status"] in ("done", "skipped")}
                    again = [item for item in batch.resume_ids if item not in settled]
                    if not again:
                        await self._record(batch.id, {"outcomes": outcomes})
                        return
                    await self._store.change(batch.id, status="processing", failed=0, finished_at=None)
                    result = await graph.ainvoke(self._initial(batch, again), config)
                else:
                    await self._store.change(batch.id, status="processing", finished_at=None)
                    result = await graph.ainvoke(self._input(batch, state), config)
        except Exception as error:
            failure_code(error, "batch")  # logged by type only
            # Whatever did not finish counts as failed, so Retry failed offers to run it again.
            current = await self._store.get(batch.id) or batch
            await self._store.change(batch.id, status="failed", finished_at=datetime.now(UTC),
                                     failed=max(len(current.resume_ids) - current.done, 1))
            return
        await self._record(batch.id, result)

    def _input(self, batch, state):
        """Where the run goes on from: the pauses it stopped at, the step it was cut off in, or the start."""
        pending = [interrupt.id for task in state.tasks for interrupt in task.interrupts]
        if pending:
            return Command(resume={identifier: True for identifier in pending})
        if state.next:
            return None
        return self._initial(batch, None)

    async def _record(self, batch_id: str, result: dict) -> None:
        outcomes = result.get("outcomes", [])
        done = sum(o["status"] == "done" for o in outcomes)
        failed = sum(o["status"] == "failed" for o in outcomes)
        if "__interrupt__" in result:
            await self._store.change(batch_id, status="paused", paused=True, done=done, failed=failed)
            return
        await self._store.change(batch_id, status=final_status(done, failed), paused=False, done=done, failed=failed,
                                 finished_at=datetime.now(UTC))
