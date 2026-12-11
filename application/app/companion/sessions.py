"""Signing a companion app in, keeping it signed in and ending that."""

import hashlib
import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from service_kit.columns import new_id, now
from service_kit.permissions import Actor

from app.companion import tokens
from app.companion.models import CompanionDevice
from app.companion.repository import CompanionRepository

REFRESH_DAYS = 30


class NotSignedIn(Exception):
    """No valid session. Says nothing about why."""


class Accounts(Protocol):
    async def verify(self, username: str, password: str) -> Actor | None: ...
    async def actor_for(self, session_id: str | None) -> Actor | None: ...


@dataclass(frozen=True)
class Tokens:
    access_token: str
    expires_in: int
    refresh_token: str


def _digest(refresh_token: str) -> str:
    return hashlib.sha256(refresh_token.encode()).hexdigest()


def _refresh_token(device_id: str) -> str:
    return f"{device_id}.{secrets.token_urlsafe(32)}"


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class CompanionSessions:
    def __init__(self, repository: CompanionRepository, accounts: Accounts, key: bytes,
                 *, clock: Callable[[], datetime] = now) -> None:
        self._repository, self._accounts, self._key, self._now = repository, accounts, key, clock

    async def login(self, username: str, password: str, device_name: str, platform: str,
                    app_version: str) -> Tokens:
        actor = await self._accounts.verify(username, password)
        if actor is None:
            raise NotSignedIn
        moment, device_id = self._now(), new_id()
        refresh = _refresh_token(device_id)
        await self._repository.add(CompanionDevice(
            uuid=device_id, owner_username=actor.name, name=device_name.strip()[:100], platform=platform[:40],
            app_version=app_version[:40], refresh_hash=_digest(refresh), session_stamp=actor.session_id,
            expires_at=moment + timedelta(days=REFRESH_DAYS), last_seen_at=moment))
        return self._tokens(device_id, refresh)

    async def refresh(self, refresh_token: str) -> Tokens:
        """Each refresh token works once. Seeing an old one again means two holders, so the session ends."""
        device = await self._live(refresh_token.partition(".")[0])
        if not hmac.compare_digest(_digest(refresh_token), device.refresh_hash):
            await self._end(device.uuid)
            raise NotSignedIn
        await self._account(device)
        replacement, moment = _refresh_token(device.uuid), self._now()
        if not await self._repository.rotate(device.uuid, device.refresh_hash, _digest(replacement),
                                             moment + timedelta(days=REFRESH_DAYS), moment):
            await self._end(device.uuid)  # two refreshes at once
            raise NotSignedIn
        return self._tokens(device.uuid, replacement)

    async def actor(self, access_token: str) -> tuple[Actor, CompanionDevice]:
        """Who is asking. The session and the account are checked on every request, not only at sign-in."""
        device_id = tokens.read(access_token, self._key, self._now())
        if device_id is None:
            raise NotSignedIn
        device = await self._live(device_id)
        actor = await self._account(device)
        await self._repository.change(CompanionDevice, device.uuid, last_seen_at=self._now())
        return actor, device

    async def revoke(self, owner: str, device_id: str) -> None:
        device = await self._repository.get(CompanionDevice, device_id)
        if device is not None and device.owner_username == owner:
            await self._end(device_id)

    async def _live(self, device_id: str) -> CompanionDevice:
        device = await self._repository.get(CompanionDevice, device_id)
        if device is None or device.revoked_at or _aware(device.expires_at) <= self._now():
            raise NotSignedIn
        return device

    async def _account(self, device: CompanionDevice) -> Actor:
        actor = await self._accounts.actor_for(device.session_stamp)
        if actor is None:
            raise NotSignedIn
        return actor

    async def _end(self, device_id: str) -> None:
        await self._repository.change(CompanionDevice, device_id, revoked_at=self._now())

    def _tokens(self, device_id: str, refresh: str) -> Tokens:
        return Tokens(tokens.issue(device_id, self._key, self._now()), tokens.ACCESS_SECONDS, refresh)
