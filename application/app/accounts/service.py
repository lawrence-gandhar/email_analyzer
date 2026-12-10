"""What the Admin may do with Staff accounts."""

import asyncio
import re
from collections.abc import Collection

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id
from service_kit.permissions import Actor

from app.accounts.models import ROLES, STAFF_ROLE, Staff
from app.accounts.passwords import hash_password
from app.accounts.repository import StaffRepository

MIN_PASSWORD = 4
MAX_PASSWORD = 200
MAX_TEAM = 60
USERNAME = re.compile(r"[a-z0-9._-]{2,40}")


class Busy(Exception):
    """An account cannot be deleted while one of its mailboxes is being analyzed."""


def normalise_username(username: str) -> str:
    return username.strip().lower()


class StaffService:
    def __init__(self, repository: StaffRepository, audit: AuditService) -> None:
        self._repository, self._audit = repository, audit

    @staticmethod
    def _admin_only(actor: Actor) -> None:
        if not actor.is_admin:
            raise PermissionError("Only the Admin manages Staff")

    async def list(self, actor: Actor) -> list[Staff]:
        self._admin_only(actor)
        return await self._repository.all_staff()

    async def active_names(self) -> dict[str, str]:
        """Username to display name of the Staff who can be named as looking after something."""
        return {row.username: row.display_name for row in await self._repository.all_staff()
                if row.is_active and row.role == STAFF_ROLE}

    async def people(self) -> dict[str, tuple[str, str]]:
        """Username to display name and team, of every Staff account."""
        return {row.username: (row.display_name, row.team) for row in await self._repository.all_staff()}

    async def set_team(self, actor: Actor, staff_id: str, team: str) -> None:
        self._admin_only(actor)
        team = team.strip()
        if len(team) > MAX_TEAM:
            raise Rejected("invalid", {"team": f"Use up to {MAX_TEAM} characters."})
        row = await self._repository.get_staff(staff_id)
        if row is None:
            raise LookupError(staff_id)
        await self._repository.change(Staff, staff_id, team=team)
        await self._audit.record(actor.name, "staff.team_changed", row.username, "success", {"team": team})

    async def add(self, actor: Actor, username: str, display_name: str, password: str,
                  reserved: Collection[str] = (), role: str = STAFF_ROLE) -> Staff:
        self._admin_only(actor)
        name, shown = normalise_username(username), display_name.strip()
        errors: dict[str, str] = {}
        if not USERNAME.fullmatch(name):
            errors["username"] = "Use 2 to 40 letters, digits, dots, dashes or underscores."
        elif name in {item.lower() for item in reserved} or await self._repository.by_username(name):
            errors["username"] = "This username is taken."
        if not shown or len(shown) > 100:
            errors["display_name"] = "Enter a name of up to 100 characters."
        if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            errors["password"] = f"Use {MIN_PASSWORD} to {MAX_PASSWORD} characters."
        if role not in ROLES:
            errors["role"] = "Choose Staff or Management."
        if errors:
            await self._audit.record(actor.name, "staff.added", name or "?", "refused", {"fields": sorted(errors)})
            raise Rejected("invalid", errors)
        row = Staff(username=name, display_name=shown, role=role, password_hash=await asyncio.to_thread(hash_password, password))
        await self._repository.add(row)
        await self._audit.record(actor.name, "staff.added", name, "success", {"role": role})
        return row

    async def set_active(self, actor: Actor, staff_id: str, active: bool) -> None:
        self._admin_only(actor)
        row = await self._repository.get_staff(staff_id)
        if row is None:
            raise LookupError(staff_id)
        await self._repository.change(Staff, staff_id, is_active=active, session_stamp=new_id())
        await self._audit.record(actor.name, "staff.enabled" if active else "staff.disabled", row.username, "success")

    async def set_role(self, actor: Actor, staff_id: str, role: str) -> None:
        """A new stamp ends the person's sessions, so what they may see changes at their next sign-in."""
        self._admin_only(actor)
        if role not in ROLES:
            raise Rejected("invalid", {"role": "Choose Staff or Management."})
        row = await self._repository.get_staff(staff_id)
        if row is None:
            raise LookupError(staff_id)
        await self._repository.change(Staff, staff_id, role=role, session_stamp=new_id())
        await self._audit.record(actor.name, "staff.role_changed", row.username, "success", {"role": role})
