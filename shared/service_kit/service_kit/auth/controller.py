from typing import Annotated

from litestar import Request, get, post
from litestar.enums import RequestEncodingType
from litestar.params import Body
from litestar.response import Redirect, Template

from service_kit.auth.guards import LOGIN_PATH, return_path
from service_kit.auth.session import rotate_session
from service_kit.web import page
from ui_kit import Field


def _login_page(request: Request, username: str = "", error: str = "", status_code: int = 200,
                next_path: str = "") -> Template:
    fields = [
        Field("username", "Username", value=username, required=True, autocomplete="username"),
        Field("password", "Password", "password", required=True, autocomplete="current-password"),
    ]
    return page(request, "login.html", status_code, title="Log in", fields=fields, error=error,
                login=request.app.state.product.login, next_path=next_path)


@get(LOGIN_PATH)
async def show_login(request: Request) -> Template | Redirect:
    next_path = return_path(request, request.query_params.get("next", ""))
    if await request.app.state.authenticator.actor_for(request.session.get("user")):
        return Redirect(next_path or "/", status_code=303)
    return _login_page(request, next_path=next_path)


@post(LOGIN_PATH, status_code=200)
async def log_in(
    request: Request,
    data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)],
) -> Template | Redirect:
    state = request.app.state
    username, password = str(data.get("username", "")), str(data.get("password", ""))
    next_path = return_path(request, str(data.get("next", "")))
    client = request.client.host if request.client else "unknown"
    target = state.product.sign_in_target

    async def record(name: str, outcome: str) -> None:
        await state.audit.record(name, "login", target, outcome, {"client": client})

    limits = state.product.login_limits(client, username)
    for key, limit in limits:
        # Stops at the first refusal, so a blocked name does not use up what others share.
        if not await state.limiter.attempt(key, limit):
            await record(await state.authenticator.known_name(username), "blocked")
            return _login_page(request, error="Too many attempts. Try again later.", status_code=429,
                               next_path=next_path)

    actor = await state.authenticator.verify(username, password)
    if actor is None:
        await record(await state.authenticator.known_name(username), "failure")
        return _login_page(request, username, "Incorrect username or password", 401, next_path)

    own, *shared = [key for key, _ in limits]
    await state.limiter.reset(own)
    for key in shared:
        await state.limiter.release(key)
    await record(actor.name, "success")
    await rotate_session(request, state.session_config)
    request.set_session({"user": actor.session_id or actor.name, "staff": actor.staff,
                         "name": actor.display_name or actor.name})
    return Redirect(next_path or "/", status_code=303)


@post("/logout", status_code=303)
async def log_out(request: Request) -> Redirect:
    state = request.app.state
    if actor := await state.authenticator.actor_for(request.session.get("user")):
        await state.audit.record(actor.name, "logout", state.product.sign_in_target, "success")
    request.clear_session()
    return Redirect(LOGIN_PATH, status_code=303)
