"""One sign-in for the Admin and for Staff, and what Staff may do."""

from service_kit.auth.service import Authenticator, EnvAdminAuthenticator
from litestar import Request
from service_kit.permissions import Actor

from app.accounts.models import MANAGEMENT_ROLE

STAFF_ALLOWED = frozenset({"view_dashboard", "use_mailboxes", "use_results", "use_prompts", "use_loops"})
# Staff's own work: the Admin has no mailboxes or results of their own, so is refused too.
STAFF_ONLY = frozenset({"use_mailboxes", "use_results", "use_prompts", "use_loops"})
# Reading across mailboxes: Staff with the Management role, and nobody else, the Admin included.
MANAGEMENT_ONLY = frozenset({"use_insights"})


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

    def __init__(self, staff_allowed: frozenset[str], staff_only: frozenset[str] = STAFF_ONLY) -> None:
        self._staff_allowed, self._staff_only = staff_allowed, staff_only

    def allows(self, actor: Actor | None, permission: str, target: str) -> bool:
        if actor is None:
            return False
        if permission in MANAGEMENT_ONLY:
            return actor.staff and not actor.is_admin and actor.role == MANAGEMENT_ROLE
        if permission in self._staff_only:
            return actor.staff and not actor.is_admin
        return actor.is_admin or (actor.staff and permission in self._staff_allowed)


async def current_actor(request: Request) -> Actor:
    """Who this session belongs to; the guards have already checked they may be here."""
    return await request.app.state.authenticator.actor_for(request.session["user"])
