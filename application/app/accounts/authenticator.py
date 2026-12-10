"""Who may sign in as Staff: enabled accounts, and nobody else."""

import asyncio

from service_kit.permissions import Actor

from app.accounts.models import Staff
from app.accounts.passwords import generate_password, hash_password, password_matches
from app.accounts.repository import StaffRepository
from app.accounts.service import normalise_username

# Checked when there is no such user, so the reply takes as long.
_NOBODY = hash_password(generate_password())


def _actor(row: Staff) -> Actor:
    return Actor(row.username, session_id=row.session_stamp, staff=True, display_name=row.display_name,
                 role=row.role)


class StaffAuthenticator:
    def __init__(self, repository: StaffRepository) -> None:
        self._repository = repository

    async def verify(self, username: str, password: str) -> Actor | None:
        row = await self._repository.by_username(normalise_username(username))
        matches = await asyncio.to_thread(password_matches, password, row.password_hash if row else _NOBODY)
        return _actor(row) if row and row.is_active and matches else None

    async def actor_for(self, session_id: str | None) -> Actor | None:
        if not session_id:
            return None
        row = await self._repository.active_by_stamp(session_id)  # re-checked on every request
        return _actor(row) if row else None

    async def known_name(self, username: str) -> str:
        row = await self._repository.by_username(normalise_username(username))
        return row.username if row else "unknown"
