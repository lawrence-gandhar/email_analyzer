"""A run while it is going: its details, the state of each box and its log, all in Redis.

Keys: `run:{id}` (hash: the run), `run:{id}:nodes` (hash: box -> state and caption) and `run:{id}:events` (a stream
whose entry ids are `{seq}-0`, so an SSE client's Last-Event-ID is also its place in the stream)."""

import json
from datetime import UTC, datetime

from service_kit.columns import new_id

from app.runstate import NODES

KEEP_SECONDS = 24 * 3600  # only a safety net: a finished run is moved to the database and deleted
BLOCK_MS = 2000


def _text(value) -> str:
    return value.decode() if isinstance(value, bytes) else value


class RunStore:
    def __init__(self, redis) -> None:
        self._redis = redis

    @staticmethod
    def _keys(run_id: str) -> tuple[str, str, str]:
        base = f"run:{run_id}"
        return base, f"{base}:nodes", f"{base}:events"

    async def create(self, *, owner: str, mailbox_id: str, mailbox_name: str, kind: str, target: str = "",
                     run_id: str = "") -> str:
        run_id = run_id or new_id()
        meta, nodes, _ = self._keys(run_id)
        if not await self._redis.exists(meta):
            await self._redis.hset(meta, mapping={
                "owner": owner, "mailbox_id": mailbox_id, "mailbox_name": mailbox_name, "kind": kind, "target": target,
                "started_at": datetime.now(UTC).isoformat()})
            await self._redis.hset(nodes, mapping={
                key: json.dumps({"state": "pending", "caption": ""}) for key, _label in NODES})
            for key in self._keys(run_id):
                await self._redis.expire(key, KEEP_SECONDS)
        return run_id

    async def meta(self, run_id: str) -> dict | None:
        found = await self._redis.hgetall(self._keys(run_id)[0])
        return {_text(k): _text(v) for k, v in found.items()} if found else None

    async def nodes(self, run_id: str) -> dict[str, dict]:
        found = await self._redis.hgetall(self._keys(run_id)[1])
        return {_text(k): json.loads(_text(v)) for k, v in found.items()}

    async def add(self, run_id: str, event: dict) -> None:
        """Store one event (its `seq` is set by the caller) and, when it names a box, that box's new state."""
        _, nodes, events = self._keys(run_id)
        await self._redis.xadd(events, {"data": json.dumps(event)}, id=f"{event['seq']}-0")
        if event.get("node_state"):
            await self._redis.hset(nodes, event["node"], json.dumps(
                {"state": event["node_state"], "caption": event.get("caption", "")}))

    async def events(self, run_id: str, after: int = 0, block_ms: int | None = None) -> list[dict]:
        """The events after `after`, waiting up to `block_ms` for one when there are none yet."""
        found = await self._redis.xread({self._keys(run_id)[2]: f"{after}-0"}, block=block_ms)
        return [json.loads(_text(fields[b"data"] if b"data" in fields else fields["data"]))
                for _stream, entries in found for _id, fields in entries]

    async def delete(self, run_id: str) -> None:
        await self._redis.delete(*self._keys(run_id))
