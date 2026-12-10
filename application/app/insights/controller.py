"""The email behind an insight, for Management: read-only, and every opening is written to the audit log."""

from dataclasses import dataclass, field
from datetime import datetime

from litestar import Controller, Request, get
from litestar.exceptions import NotFoundException
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, when

from app.auth import current_actor
from app.evidence import highlights
from app.scope import visible_mailboxes

USE = "use_insights"


@dataclass(frozen=True)
class OpenedEmail:
    """One analyzed email as this page needs it; `wiring.py` reads it, so this package knows no other."""

    mailbox_id: str
    mailbox: str
    owner: str
    subject: str
    sender: str
    received_at: datetime | None
    body: str  # what the sender newly wrote; the earlier messages it carried are not shown here
    sentiment: list[str] = field(default_factory=list)  # the quotes supporting each answer
    category: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)


class EvidenceController(Controller):
    path = "/insights"
    guards = [require(USE, "insights")]

    @get("/email/{result_id:str}")
    async def email(self, request: Request, result_id: str) -> Template:
        mailboxes = await visible_mailboxes(request)
        found = await request.app.state.evidence_reader(result_id, [m.uuid for m in mailboxes])
        if found is None:  # unknown, or in a mailbox this person may not see: the same answer
            raise NotFoundException()
        actor = await current_actor(request)
        await request.app.state.audit.record(actor.name, "insight.email_opened", result_id, "success",
                                             {"mailbox": found.mailbox_id, "owner": found.owner})
        return app_page(request, "insight_email.html", "/insights", title=found.subject or "Email", email=found,
                        received=when(found.received_at),
                        evidence=highlights(found.body, found.sentiment, found.category, found.signals))
