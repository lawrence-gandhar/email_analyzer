"""Opening a run's panel and following it. While a run goes it is read from Redis; once it has ended, from the database."""

import json
import re
from collections.abc import AsyncIterator

from litestar import Controller, Request, get
from litestar.exceptions import NotFoundException
from litestar.response import ServerSentEvent, ServerSentEventMessage, Template
from service_kit.auth.guards import require
from service_kit.web import page

from app.auth import current_actor
from app.failures import explain
from app.runs.repository import RunRepository
from app.runs.store import BLOCK_MS, RunStore
from app.runstate import RUN
from app.runview import run_view, subtitle_for

USE = "use_results"
HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}  # no proxy may hold the events back


BARE = re.compile(r"Failed \((\w+)\)\.")  # all an earlier version kept of a failure


def message(event: dict) -> ServerSentEventMessage:
    if found := BARE.fullmatch(event.get("text", "")):
        event = event | {"text": f"Failed: {explain(found[1])} ({found[1]})."}
    return ServerSentEventMessage(data=json.dumps(event), id=str(event["seq"]))


def finished(status: str, summary: str) -> ServerSentEventMessage:
    return ServerSentEventMessage(data=json.dumps({"status": status, "summary": summary}), event="done")


async def feed(store: RunStore, runs: RunRepository, run_id: str, after: int) -> AsyncIterator[ServerSentEventMessage]:
    last = after
    while True:
        if await store.meta(run_id) is None:  # not in Redis: it has ended and now lives in the database
            stored = await runs.stored(run_id)
            if stored is None:
                yield finished("failed", "This run was not found.")
                return
            for event in json.loads(stored.log):
                if event["seq"] > last:
                    yield message(event)
            yield finished(stored.status, stored.summary)
            return
        for event in await store.events(run_id, last, block_ms=BLOCK_MS):
            last = event["seq"]
            yield message(event)
            if event["node"] == RUN and event["state"] in ("done", "failed"):
                yield finished(event["state"], event["text"])
                return


class RunController(Controller):
    path = "/runs"
    guards = [require(USE, "runs")]

    @staticmethod
    async def _mine(request: Request, run_id: str) -> tuple[str, str, str]:
        """The run's (mailbox name, kind, target); another Staff member's run is a 404."""
        name = (await current_actor(request)).name
        live = await request.app.state.run_store.meta(run_id)
        if live is not None:
            found = (live["owner"], live["mailbox_name"], live["kind"], live.get("target", ""))
        else:
            stored = await request.app.state.run_repository.stored(run_id)
            found = (stored.owner_username, stored.mailbox_name, stored.kind, stored.target) if stored else None
        if found is None or found[0] != name:
            raise NotFoundException()
        return found[1:]

    @get("/{run_id:str}")
    async def panel(self, request: Request, run_id: str) -> Template:
        mailbox_name, kind, target = await self._mine(request, run_id)
        return page(request, "run_panel.html", runs=[run_view(run_id, mailbox_name, subtitle_for(kind, target))])

    @get("/{run_id:str}/stream")
    async def stream(self, request: Request, run_id: str) -> ServerSentEvent:
        await self._mine(request, run_id)
        after = int(request.headers.get("last-event-id") or 0) if (request.headers.get("last-event-id") or "").isdigit() else 0
        return ServerSentEvent(feed(request.app.state.run_store, request.app.state.run_repository, run_id, after),
                               headers=HEADERS)
