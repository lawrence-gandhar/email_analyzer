"""One sign-in for the Admin and for Staff, and what Staff may do."""

from service_kit.auth.service import Authenticator, EnvAdminAuthenticator
from service_kit.permissions import Actor

STAFF_ALLOWED = frozenset({"view_dashboard", "use_mailboxes", "use_results"})


class StaffAdminAuthenticator:
    """The Admin from the environment, or an enabled Staff member; a session says which it is."""

    def __init__(self, admin: EnvAdminAuthenticator, staff: Authenticator) -> None:
        self._admin, self._staff = admin, staff

    async def verify(self, username: str, password: str) -> Actor | None:
        return await self._admin.verify(username, password) or await self._staff.verify(username, password)

    async def actor_for(self, session_id: str | None) -> Actor | None:
        return await self._admin.actor_for(session_id) or await self._staff.actor_for(session_id)

    async def known_name(self, username: str) -> str:
        known = await self._admin.known_name(username)
        return known if known != "unknown" else await self._staff.known_name(username)


class RoleChecker:
    """The Admin may do anything; Staff only what is listed; anyone else nothing."""

    def __init__(self, staff_allowed: frozenset[str]) -> None:
        self._staff_allowed = staff_allowed

    def allows(self, actor: Actor | None, permission: str, target: str) -> bool:
        if actor is None:
            return False
        return actor.is_admin or (actor.staff and permission in self._staff_allowed)
