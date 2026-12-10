"""The one place that says which mailboxes a signed-in person's pages are about."""

from litestar import Request

from app.auth import current_actor


async def own_mailboxes(request: Request) -> list:
    """The mailboxes this person connected themselves."""
    return await request.app.state.mailbox_service.list_for_staff(await current_actor(request))


async def visible_mailboxes(request: Request) -> list:
    """The mailboxes this person may read across: their own, and for Management every one not marked private."""
    return await request.app.state.mailbox_service.list_visible(await current_actor(request))


def once_per_email(rows) -> list:
    """The same email can sit in several mailboxes: every cross-mailbox count takes each Message-ID once.
    One without a Message-ID cannot be matched with another, so it stays."""
    seen: set[str] = set()
    found = []
    for row in rows:
        if row.message_id not in seen:
            found.append(row)
        if row.message_id:
            seen.add(row.message_id)
    return found
