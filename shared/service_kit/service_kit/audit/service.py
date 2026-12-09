from service_kit.audit.models import AuditEvent
from service_kit.audit.repository import AuditRepository
from service_kit.logs import redact, request_id_var


class AuditService:
    def __init__(self, repository: AuditRepository) -> None:
        self._repository = repository

    async def record(
        self, actor: str, action: str, target: str, outcome: str, detail: dict | None = None
    ) -> None:
        values = {"actor": actor, "action": action, "target": target, "outcome": outcome,
                  "request_id": request_id_var.get()}
        await self._repository.add(
            AuditEvent(
                **values,
                detail=redact(detail) if detail else None,
            )
        )

    async def recent(self, limit: int, offset: int = 0) -> list[AuditEvent]:
        return await self._repository.recent(limit, offset)

    async def count(self) -> int:
        return await self._repository.count()
