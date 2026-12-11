"""The companion app's API. Token sign-in only: no browser session and so no CSRF token."""

from dataclasses import dataclass

from litestar import Controller, Request, Response, post
from service_kit.errors import AppError, ErrorCode

from app.companion.sessions import CompanionSessions, NotSignedIn, Tokens

PATH = "/api/companion/v1"
TARGET = "companion"  # what the audit log says was signed in to


@dataclass
class LoginBody:
    username: str
    password: str
    device_name: str = ""
    platform: str = ""
    app_version: str = ""


@dataclass
class RefreshBody:
    refresh_token: str


def sessions(request: Request) -> CompanionSessions:
    return request.app.state.companion_sessions


def not_signed_in(message: str = "Sign in again.") -> AppError:
    return AppError(ErrorCode.PERMISSION_DENIED, message, 401)


async def signed_in(request: Request):
    """(actor, device) of the bearer token."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        raise not_signed_in()
    try:
        return await sessions(request).actor(token.strip())
    except NotSignedIn:
        raise not_signed_in() from None


class CompanionController(Controller):
    path = PATH
    opt = {"skip_session": True, "exclude_from_csrf": True}

    @post("/login", status_code=200)
    async def login(self, request: Request, data: LoginBody) -> Tokens:
        """Counted with the web sign-in, so the API is not a second way to guess passwords."""
        state = request.app.state
        client = request.client.host if request.client else "unknown"

        async def record(name: str, outcome: str) -> None:
            await state.audit.record(name, "login", TARGET, outcome, {"client": client})

        limits = state.product.login_limits(client, data.username)
        for key, limit in limits:
            if not await state.limiter.attempt(key, limit):
                await record(await state.authenticator.known_name(data.username), "blocked")
                raise AppError(ErrorCode.TOO_MANY_ATTEMPTS, "Too many attempts. Try again later.", 429)
        try:
            tokens = await sessions(request).login(data.username, data.password, data.device_name,
                                                   data.platform, data.app_version)
        except NotSignedIn:
            await record(await state.authenticator.known_name(data.username), "failure")
            raise not_signed_in("Incorrect username or password.") from None
        own, *shared = [key for key, _ in limits]
        await state.limiter.reset(own)
        for key in shared:
            await state.limiter.release(key)
        await record(await state.authenticator.known_name(data.username), "success")
        return tokens

    @post("/refresh", status_code=200)
    async def refresh(self, request: Request, data: RefreshBody) -> Tokens:
        try:
            return await sessions(request).refresh(data.refresh_token)
        except NotSignedIn:
            raise not_signed_in() from None

    @post("/logout", status_code=204)
    async def logout(self, request: Request) -> None:
        actor, device = await signed_in(request)
        await sessions(request).revoke(actor.name, device.uuid)
        await request.app.state.audit.record(actor.name, "companion.logout", device.name, "success")
