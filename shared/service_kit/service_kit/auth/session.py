"""Server-side sessions that can be given a new ID at login."""

from dataclasses import dataclass

from litestar import Request
from litestar.middleware.session.server_side import ServerSideSessionBackend, ServerSideSessionConfig

_NEW_ID = "new_session_id"


class RotatingSessionBackend(ServerSideSessionBackend):
    def get_session_id(self, connection) -> str:
        return connection.scope.get(_NEW_ID) or super().get_session_id(connection)


@dataclass
class RotatingSessionConfig(ServerSideSessionConfig):
    _backend_class = RotatingSessionBackend


async def rotate_session(request: Request, config: RotatingSessionConfig) -> None:
    """Discard the presented session so a planted ID can never become logged in."""
    if old := request.cookies.get(config.key):
        await config.get_store_from_app(request.app).delete(old)
    request.scope[_NEW_ID] = RotatingSessionBackend(config).generate_session_id()
    request.clear_session()
