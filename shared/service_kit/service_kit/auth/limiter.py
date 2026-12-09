"""Limits repeated login attempts."""

import time
from typing import Protocol

from redis.asyncio import Redis

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 900


class LoginLimiter(Protocol):
    async def attempt(self, key: str, limit: int = MAX_ATTEMPTS) -> bool:
        """Count an attempt and say whether it may proceed."""

    async def release(self, key: str) -> None:
        """Take back one counted attempt: it turned out to be a good one."""

    async def reset(self, key: str) -> None: ...


class MemoryLoginLimiter:
    def __init__(self) -> None:
        self._counts: dict[str, tuple[int, float]] = {}

    async def attempt(self, key: str, limit: int = MAX_ATTEMPTS) -> bool:
        count, expires = self._counts.get(key, (0, 0.0))
        now = time.monotonic()
        if now >= expires:
            count, expires = 0, now + WINDOW_SECONDS
        self._counts[key] = (count + 1, expires)
        return count < limit

    async def release(self, key: str) -> None:
        if key in self._counts:
            count, expires = self._counts[key]
            self._counts[key] = (count - 1, expires)

    async def reset(self, key: str) -> None:
        self._counts.pop(key, None)


class RedisLoginLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def attempt(self, key: str, limit: int = MAX_ATTEMPTS) -> bool:
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.incr(f"login:{key}")
            pipe.expire(f"login:{key}", WINDOW_SECONDS, nx=True)
            count, _ = await pipe.execute()
        return count <= limit

    async def release(self, key: str) -> None:
        await self._redis.decr(f"login:{key}")

    async def reset(self, key: str) -> None:
        await self._redis.delete(f"login:{key}")
