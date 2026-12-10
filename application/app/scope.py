"""The one place that says which mailboxes a signed-in person's pages are about."""

from litestar import Request

from app.auth import current_actor


async def own_mailboxes(request: Request) -> list:
    """The mailboxes this person connected themselves."""
    return await request.app.state.mailbox_service.list_for_staff(await current_actor(request))
