"""Rows of observations."""

from service_kit.repository import Repository

from app.observations.models import Observation


class ObservationRepository(Repository):
    async def for_email(self, mailbox_id: str, message_id: str) -> list[Observation]:
        return await self.find(Observation, Observation.mailbox_id == mailbox_id,
                               Observation.message_id == message_id, order=Observation.id)
