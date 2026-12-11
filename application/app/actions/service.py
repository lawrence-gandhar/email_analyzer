"""Brings a mailbox's actions up to date with its rules and records what a person does with one."""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from app.actions.models import CLEARED, FINISHED, OPEN, Action, stored
from app.actions.repository import ActionRepository
from app.actions.rules import Raised
from app.replies import aware


class ActionService:
    def __init__(self, repository: ActionRepository, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._repository, self._clock = repository, clock

    async def refresh(self, mailbox_id: str, owner: str, found: Mapping[str, list[Raised]],
                      held: frozenset[str] | set[str] = frozenset()) -> int:
        """`found` is what the rules raise today, by client. The clients in `held` are left as they are. Gives back
        how many actions are new."""
        now = self._clock()
        wanted = {(client, item.rule.key): item for client, items in found.items() if client not in held
                  for item in items}
        open_ones, finished = {}, {}
        for row in await self._repository.of([mailbox_id]):
            if row.status == OPEN:
                open_ones[row.client, row.rule] = row
            elif row.status in FINISHED:
                key = row.client, row.rule
                finished[key] = max(aware(row.evidence_at), finished.get(key, aware(row.evidence_at)))
        for key, row in open_ones.items():
            if key not in wanted and row.client not in held:
                await self._repository.change(Action, row.uuid, status=CLEARED, closed_at=now)
        created = 0
        for (client, rule), item in wanted.items():
            values = {"reason": item.reason, "evidence": stored(item.evidence), "evidence_at": item.at}
            if (client, rule) in open_ones:
                await self._repository.change(Action, open_ones[client, rule].uuid, **values)
            elif (client, rule) not in finished or aware(item.at) > finished[client, rule]:
                due = (now + timedelta(days=item.rule.due_days)).date().isoformat()
                try:
                    await self._repository.add(Action(mailbox_id=mailbox_id, client=client, rule=rule, owner=owner,
                                                      due=due, **values))
                    created += 1
                except IntegrityError:  # another refresh raised it first
                    pass
        return created

    async def listed(self, mailbox_ids: list[str], client: str | None = None) -> list[Action]:
        if not mailbox_ids:
            return []
        return await self._repository.of(mailbox_ids, *([Action.client == client] if client else []))

    async def _open(self, mailbox_ids: list[str], action_id: str) -> Action:
        row = await self._repository.get(Action, action_id)
        if row is None or row.mailbox_id not in mailbox_ids or row.status != OPEN:
            raise LookupError(action_id)
        return row

    async def assign(self, mailbox_ids: list[str], action_id: str, owner: str) -> Action:
        row = await self._open(mailbox_ids, action_id)
        await self._repository.change(Action, row.uuid, owner=owner)
        return row

    async def finish(self, mailbox_ids: list[str], action_id: str, status: str, username: str) -> Action:
        """Done or dismissed."""
        row = await self._open(mailbox_ids, action_id)
        await self._repository.change(Action, row.uuid, status=status, closed_at=self._clock(), closed_by=username)
        return row
