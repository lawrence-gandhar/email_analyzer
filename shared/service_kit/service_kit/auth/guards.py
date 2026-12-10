import re
from urllib.parse import urlencode

from litestar import Request, Response
from litestar.response import Redirect

from service_kit.errors import AppError, ErrorCode

LOGIN_PATH = "/login"


class LoginRequired(Exception):
    pass


async def ensure(connection, permission: str, target: str) -> None:
    """Refuse the request unless the signed-in user may do this."""
    state = connection.app.state
    actor = await state.authenticator.actor_for(connection.session.get("user"))
    if actor is None:
        raise LoginRequired
    if not state.permissions.allows(actor, permission, target):
        raise AppError(ErrorCode.PERMISSION_DENIED, "Not allowed", 403)
    connection.state.actor_role = getattr(actor, "role", "")  # which menu entries the page shows


def require(permission: str, target: str):
    """Route guard: the single place web requests are permission checked."""

    async def guard(connection, _) -> None:
        await ensure(connection, permission, target)

    return guard


def return_path(request: Request, asked: str) -> str:
    """The page to return to after signing in, only if the service allows that address."""
    pattern = request.app.state.product.return_to
    return asked if pattern and re.fullmatch(pattern, asked) else ""


def redirect_to_login(request: Request, _: LoginRequired) -> Response:
    wanted = return_path(request, request.url.path) if request.method == "GET" else ""
    target = f"{LOGIN_PATH}?{urlencode({'next': wanted})}" if wanted else LOGIN_PATH
    if request.headers.get("hx-request"):
        return Response(None, status_code=204, headers={"HX-Redirect": target})
    return Redirect(target, status_code=303)
