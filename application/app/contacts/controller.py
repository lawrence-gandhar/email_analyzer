"""Staff set the role and influence of a contact their own mail holds. The contacts themselves are shown on the
client's page."""

from typing import Annotated
from urllib.parse import quote

from litestar import Controller, Request, Response, post
from litestar.enums import RequestEncodingType
from litestar.exceptions import NotFoundException
from litestar.params import Body
from service_kit.auth.guards import require
from service_kit.web import redirect

from app.auth import current_actor
from app.contacts.page import PATH
from app.contacts.pipeline import INFLUENCE, ROLES
from app.scope import own_mailboxes

ALLOWED = {"role": ROLES, "influence": INFLUENCE}


class ContactController(Controller):
    path = PATH
    guards = [require("use_loops", "contacts")]

    @post("/set", status_code=200)
    async def set_one(self, request: Request, client: str, address: str,
                      data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]) -> Response:
        values = {name: data[name] for name in ALLOWED if name in data}
        mailboxes = [m.uuid for m in await own_mailboxes(request) if m.track_loops]
        lines = await request.app.state.contact_lines(mailboxes, client)
        if not values or any(value and value not in ALLOWED[name] for name, value in values.items()) \
                or not any(address in (line.contact, *line.recipients) for line in lines):
            raise NotFoundException()
        actor = await current_actor(request)
        await request.app.state.contact_service.set(client, address, actor.name, **values)
        await request.app.state.audit.record(actor.name, "contact.changed", client, "success", values)
        return redirect(f"/clients/{quote(client, safe='@.')}?tab=people")
