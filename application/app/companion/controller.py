"""The companion app's API. Token sign-in only: no browser session and so no CSRF token."""

import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from litestar import Controller, Request, Response, get, post
from litestar.response import File
from service_kit.errors import AppError, ErrorCode

from app.companion.intake import Intake
from app.companion.log import CompanionLogger, LogRefusals
from app.companion.schemas import (BATCH_LIMIT, LOG_LIMIT, MAX_BATCH_BYTES, Batch, Logs, Received, SyncDone)
from app.companion.sessions import CompanionSessions, NotSignedIn, Tokens

PATH = "/api/companion/v1"
TARGET = "companion"  # what the audit log says was signed in to
SELF_UPDATING = ("nsis", "appimage")  # a .deb cannot replace itself; its owner downloads the new one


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
        actor, device = await sessions(request).actor(token.strip())
    except NotSignedIn:
        raise not_signed_in() from None
    request.state.companion = (actor.name, device.uuid)  # whose the log entry is
    return actor, device


def log(request: Request) -> CompanionLogger:
    return request.app.state.companion_log


async def own_mailbox(request: Request, actor, mailbox_id: str) -> Any:
    """The signed-in person's Local mailbox; anything else is a 404, so nothing else is revealed."""
    row = await request.app.state.companion_mailboxes.get(actor.name, mailbox_id)
    if row is None:
        raise AppError(ErrorCode.NOT_FOUND, "No such mailbox.", 404)
    return row


def intake(request: Request) -> Intake:
    return request.app.state.companion_intake


class CompanionController(Controller):
    path = PATH
    opt = {"skip_session": True, "exclude_from_csrf": True}
    middleware = [LogRefusals()]

    @post("/login", status_code=200)
    async def login(self, request: Request, data: LoginBody) -> Tokens:
        """Counted with the web sign-in, so the API is not a second way to guess passwords."""
        state = request.app.state
        client = request.client.host if request.client else "unknown"

        async def record(name: str, outcome: str) -> None:
            await state.audit.record(name, "login", TARGET, outcome, {"client": client})
            owner = "" if name == "unknown" else name  # what was typed as a name is never kept
            event = {"success": "login", "failure": "login_failed", "blocked": "login_blocked"}[outcome]
            await log(request).record(owner, "", "info" if outcome == "success" else "warning", event,
                                      {"platform": data.platform, "version": data.app_version})
            request.state.logged = True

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
        await log(request).record(actor.name, device.uuid, "info", "logout")
        await request.app.state.audit.record(actor.name, "companion.logout", device.name, "success")

    @get("/version")
    async def version(self, request: Request) -> Response:
        """Public, so an app that is signed out can still say it is old. `platforms` is what Tauri's updater reads."""
        release = request.app.state.releases.current()
        if release is None:
            return Response(None, status_code=204)
        base = str(request.base_url).rstrip("/")
        platforms = {f"{row.platform}-x86_64": {"signature": row.signature,
                                                "url": f"{base}{PATH}/files/{quote(row.name)}"}
                     for row in release.files if row.signature and row.kind in SELF_UPDATING}
        files = [{key: getattr(row, key) for key in ("platform", "kind", "name", "sha256", "signature")}
                 for row in release.files]
        return Response({"version": release.version, "files": files, "platforms": platforms})

    @get("/files/{name:str}")
    async def file(self, request: Request, name: str) -> File:
        actor, device = await signed_in(request)
        path = request.app.state.releases.path(name)
        if path is None:
            raise AppError(ErrorCode.NOT_FOUND, "No such file.", 404)
        await log(request).record(actor.name, device.uuid, "info", "update_download",
                                  {"platform": device.platform, "bytes": path.stat().st_size})
        return File(path=path, filename=name, media_type="application/octet-stream")

    @get("/mailboxes")
    async def mailboxes(self, request: Request) -> list[dict]:
        actor, _ = await signed_in(request)
        return [{"id": row.uuid, "name": row.name, "address": row.username}
                for row in await request.app.state.companion_mailboxes.all(actor.name)]

    @get("/mailboxes/{mailbox_id:str}/config")
    async def config(self, request: Request, mailbox_id: str) -> dict:
        actor, _ = await signed_in(request)
        return await intake(request).config(await own_mailbox(request, actor, mailbox_id))

    @post("/mailboxes/{mailbox_id:str}/messages", status_code=200, request_max_body_size=MAX_BATCH_BYTES)
    async def messages(self, request: Request, mailbox_id: str, data: Batch) -> Received:
        actor, device = await signed_in(request)
        mailbox = await own_mailbox(request, actor, mailbox_id)
        if len(data.messages) > BATCH_LIMIT:
            raise AppError(ErrorCode.REQUEST_REJECTED, f"Send at most {BATCH_LIMIT} messages at a time.", 413)
        started = time.monotonic()
        received = await intake(request).receive(mailbox, device, data.messages)
        await log(request).record(actor.name, device.uuid, "info", "batch", {
            "count": len(data.messages), "accepted": received.accepted, "matched": received.matched,
            "duplicates": received.duplicates, "bytes": int(request.headers.get("content-length") or 0),
            "duration_ms": int((time.monotonic() - started) * 1000)})
        return received

    @post("/mailboxes/{mailbox_id:str}/sync/finish", status_code=204)
    async def finish(self, request: Request, mailbox_id: str, data: SyncDone) -> None:
        actor, device = await signed_in(request)
        await intake(request).finish(await own_mailbox(request, actor, mailbox_id), device, data)
        await log(request).record(actor.name, device.uuid, "warning" if data.failed else "info", "sync_finished", {
            "sent": data.sent, "matched": data.matched, "failed": data.failed, "duration_ms": data.duration_ms})

    @post("/logs", status_code=204)
    async def logs(self, request: Request, data: Logs) -> None:
        """What the app saw, also while the server could not be reached, with the time it happened."""
        actor, device = await signed_in(request)
        if len(data.entries) > LOG_LIMIT:
            raise AppError(ErrorCode.REQUEST_REJECTED, f"Send at most {LOG_LIMIT} entries at a time.", 413)
        for entry in data.entries:
            await log(request).record(actor.name, device.uuid, entry.level, f"app.{entry.event}", entry.detail,
                                      entry.at)
