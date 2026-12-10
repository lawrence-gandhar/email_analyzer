"""Records what a person decides. The caller has checked that the mailbox is theirs and the opportunity exists."""

from collections.abc import Callable
from datetime import UTC, datetime

from app.opportunities.models import OpportunityDecision
from app.opportunities.repository import OpportunityRepository


class OpportunityService:
    def __init__(self, repository: OpportunityRepository,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._repository, self._clock = repository, clock

    async def _open(self, mailbox_id: str, client: str, service: str) -> OpportunityDecision | None:
        return next((row for row in await self._repository.for_client(mailbox_id, client)
                     if row.closed_at is None and row.service.casefold() == service.casefold()), None)

    async def decide(self, mailbox_id: str, client: str, service: str, **values) -> None:
        """Set owner, sale_type or expected on the open one."""
        row = await self._open(mailbox_id, client, service)
        if row:
            await self._repository.change(OpportunityDecision, row.uuid, **values)
        else:
            await self._repository.add(OpportunityDecision(mailbox_id=mailbox_id, client=client, service=service,
                                                           **values))

    async def close(self, mailbox_id: str, client: str, service: str, stage: str, reason: str, username: str) -> None:
        await self.decide(mailbox_id, client, service, stage=stage, reason=reason, decided_by=username,
                          closed_at=self._clock())

    async def reopen(self, mailbox_ids: list[str], decision_id: str) -> OpportunityDecision:
        """Take back Won or Lost. Raises when a newer open one holds the same service."""
        row = await self._repository.get(OpportunityDecision, decision_id)
        if row is None or row.mailbox_id not in mailbox_ids:
            raise LookupError(decision_id)
        newer = await self._open(row.mailbox_id, row.client, row.service)
        if newer and newer.uuid != row.uuid:
            await self._repository.remove(OpportunityDecision, OpportunityDecision.uuid == newer.uuid)
        await self._repository.change(OpportunityDecision, row.uuid, stage="", reason="", closed_at=None,
                                      decided_by="")
        return row
