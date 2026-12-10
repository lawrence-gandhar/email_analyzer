"""The few Redis commands a run's store uses, kept in memory and answering as the real client does (bytes)."""


from fnmatch import fnmatch


def _b(value) -> bytes:
    return value if isinstance(value, bytes) else str(value).encode()


class FakeRedis:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[bytes, bytes]] = {}
        self.streams: dict[str, list[tuple[int, dict[bytes, bytes]]]] = {}

    async def exists(self, key: str) -> int:
        return int(key in self.hashes or key in self.streams)

    async def scan_iter(self, match: str = "*"):
        for key in [*self.hashes, *(k for k in self.streams if k not in self.hashes)]:
            if fnmatch(key, match):
                yield _b(key)

    async def hset(self, key: str, field=None, value=None, mapping=None) -> int:
        entries = dict(mapping or {})
        if field is not None:
            entries[field] = value
        self.hashes.setdefault(key, {}).update({_b(k): _b(v) for k, v in entries.items()})
        return len(entries)

    async def hgetall(self, key: str) -> dict[bytes, bytes]:
        return dict(self.hashes.get(key, {}))

    async def expire(self, key: str, seconds: int) -> bool:
        return True

    async def xadd(self, key: str, fields: dict, id: str = "*") -> str:
        seq = int(id.split("-")[0])
        entries = self.streams.setdefault(key, [])
        if entries and seq <= entries[-1][0]:
            raise ValueError("The ID specified in XADD is equal or smaller than the target stream top item")
        entries.append((seq, {_b(k): _b(v) for k, v in fields.items()}))
        return id

    async def xread(self, streams: dict, block: int | None = None, count: int | None = None):
        found = []
        for key, last in streams.items():
            after = int(str(last).split("-")[0])
            entries = [(f"{seq}-0".encode(), fields) for seq, fields in self.streams.get(key, []) if seq > after]
            if entries:
                found.append((key.encode(), entries))
        return found

    async def delete(self, *keys: str) -> int:
        return sum((self.hashes.pop(key, None) is not None) + (self.streams.pop(key, None) is not None)
                   for key in keys)
