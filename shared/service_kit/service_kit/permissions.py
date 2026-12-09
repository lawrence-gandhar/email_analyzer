"""The one permission interface. Auth will replace AdminOnlyChecker later."""

from dataclasses import dataclass
from typing import Protocol

# Shared by every service; each service defines the rest of its own permissions.
VIEW_AUDIT = "view_audit"


@dataclass(frozen=True)
class Actor:
    name: str
    is_admin: bool = False
    session_id: str = ""  # what the session keeps; empty means the name
    staff: bool = False  # signed in as staff: drives the menu only, the checker decides access


class PermissionChecker(Protocol):
    def allows(self, actor: Actor | None, permission: str, target: str) -> bool: ...


class AdminOnlyChecker:
    def allows(self, actor: Actor | None, permission: str, target: str) -> bool:
        return actor is not None and actor.is_admin
