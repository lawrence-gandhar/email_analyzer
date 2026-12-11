"""The notification bell: what finished while Staff were away. Each person only ever sees their own."""

from litestar import Controller, Request, get, post
from litestar.datastructures import Cookie
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import page, when

from app.auth import current_actor
from app.notifications.repository import NotificationRepository

PATH = "/notifications"
USE = "use_mailboxes"
SEEN = "toasted"  # the newest notification this browser has been told about
POPPED = 3  # no more pop-ups than this at once; the bell has them all


def repository(request: Request) -> NotificationRepository:
    return request.app.state.notification_repository


async def username(request: Request) -> str:
    return (await current_actor(request)).name


async def menu(request: Request) -> Template:
    name = await username(request)
    rows = await repository(request).latest(name)
    return page(request, "notifications_menu.html", url=PATH, count=await repository(request).unread_count(name),
                items=[(row, when(row.created_at)) for row in rows])


class NotificationController(Controller):
    path = PATH
    guards = [require(USE, "notifications")]

    @get()
    async def index(self, request: Request) -> Template:
        return await menu(request)

    @get("/count")
    async def count(self, request: Request) -> Template:
        name = await username(request)
        rows = await repository(request).latest(name)
        seen = request.cookies.get(SEEN, "")
        newer = [row for row in rows if seen.isdigit() and row.id > int(seen)]
        response = page(request, "notifications_count.html", url=PATH,
                        count=await repository(request).unread_count(name),
                        failures=[row for row in newer if row.tone == "danger" and not row.is_read][:POPPED])
        response.cookies = [Cookie(key=SEEN, value=str(rows[0].id if rows else 0), httponly=True, samesite="lax")]
        return response

    @post("/read", status_code=200)
    async def read(self, request: Request) -> Template:
        await repository(request).mark_all_read(await username(request))
        return await menu(request)
