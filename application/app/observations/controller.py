"""Calling an observation wrong, and taking that back. Only the person's own mailboxes."""

from litestar import Controller, Request, post
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import page

from app.auth import current_actor
from app.observations.models import Observation
from app.observations.service import ObservationService
from app.promptspec import OBSERVATIONS
from app.scope import own_mailboxes


def service(request: Request) -> ObservationService:
    return request.app.state.observation_service


async def judged(request: Request, observation_id: str, wrong: bool) -> Template:
    """Make the judgement and answer with the email's card as it now is."""
    mailbox_ids = [m.uuid for m in await own_mailboxes(request)]
    try:
        if wrong:
            row = await service(request).not_real(mailbox_ids, observation_id, (await current_actor(request)).name)
        else:
            row = await service(request).undo(mailbox_ids, observation_id)
    except LookupError:
        raise NotFoundException() from None
    return page(request, "observations_card.html", observation_note="",
                observations=await service(request).for_email(row.mailbox_id, row.message_id),
                observation_names={kind: name for kind, (name, _) in OBSERVATIONS.items()})


class ObservationController(Controller):
    path = "/observations"
    guards = [require("use_results", "results")]

    @post("/{observation_id:str}/not-real", status_code=200)
    async def not_real(self, request: Request, observation_id: str) -> Template:
        return await judged(request, observation_id, True)

    @post("/{observation_id:str}/undo", status_code=200)
    async def undo(self, request: Request, observation_id: str) -> Template:
        return await judged(request, observation_id, False)
