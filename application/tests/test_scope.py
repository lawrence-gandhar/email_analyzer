"""Which mailboxes a signed-in person's pages are about."""

import asyncio
from types import SimpleNamespace

from service_kit.permissions import Actor


def request_for(actor: Actor, mailboxes: dict[str, list[str]]):
    async def actor_for(session):
        return actor

    async def list_for_staff(who):
        return mailboxes.get(who.name, [])

    state = SimpleNamespace(authenticator=SimpleNamespace(actor_for=actor_for),
                            mailbox_service=SimpleNamespace(list_for_staff=list_for_staff))
    return SimpleNamespace(app=SimpleNamespace(state=state), session={"user": "stamp"})


def test_own_mailboxes_are_only_the_signed_in_persons():
    from app.scope import own_mailboxes

    request = request_for(Actor("sam", staff=True), {"sam": ["sams"], "alice": ["alices"]})
    assert asyncio.run(own_mailboxes(request)) == ["sams"]
