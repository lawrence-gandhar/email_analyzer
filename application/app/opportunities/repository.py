"""Rows of decisions about opportunities."""

from service_kit.repository import Repository

from app.opportunities.models import OpportunityDecision


class OpportunityRepository(Repository):
    async def for_client(self, mailbox_id: str, client: str) -> list[OpportunityDecision]:
        return await self.find(OpportunityDecision, OpportunityDecision.mailbox_id == mailbox_id,
                               OpportunityDecision.client == client, order=OpportunityDecision.id)
