import hmac
from typing import Protocol

from service_kit.permissions import Actor


class Authenticator(Protocol):
    """Who may sign in to one service."""

    async def verify(self, username: str, password: str) -> Actor | None: ...

    async def actor_for(self, session_id: str | None) -> Actor | None:
        """The account a session belongs to, if it may still use the service."""

    async def known_name(self, username: str) -> str:
        """Name safe to record: people sometimes type a password as the username."""


class EnvAdminAuthenticator:
    """The single admin whose login comes from the environment."""

    def __init__(self, username: str, password: str) -> None:
        self._username, self._password = username, password

    async def verify(self, username: str, password: str) -> Actor | None:
        # Compare both, as bytes: constant time, and safe for non-ASCII input.
        name_ok = hmac.compare_digest(username.encode(), self._username.encode())
        password_ok = hmac.compare_digest(password.encode(), self._password.encode())
        return Actor(self._username, is_admin=True) if name_ok and password_ok else None

    async def known_name(self, username: str) -> str:
        return username if username == self._username else "unknown"

    async def actor_for(self, session_id: str | None) -> Actor | None:
        return Actor(self._username, is_admin=True) if session_id == self._username else None
