"""How each client of a set of mailboxes stands today."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from app.health.facts import ClientFacts
from app.health.score import Health, Targets, score
from app.health.trend import Fall, deteriorating


@dataclass(frozen=True)
class Standing:
    facts: ClientFacts
    health: Health
    fall: Fall | None
    gone_quiet: bool
    slowing: bool


class HealthService:
    def __init__(self, reader: Callable[..., Awaitable[dict[str, ClientFacts]]],
                 targets: Callable[[], Awaitable[Targets]], silence: Callable,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        """`silence` says which of the clients have gone quiet or are slower to be answered, from their mail."""
        self._reader, self._targets, self._silence, self._clock = reader, targets, silence, clock

    async def clients(self, mailbox_ids: list[str], client: str | None = None) -> dict[str, Standing]:
        found = await self._reader(mailbox_ids, client)
        targets, now = await self._targets(), self._clock()
        flags = self._silence(found, now)
        return {name: Standing(facts, score(facts, now, targets), deteriorating(facts.emails, now),
                               flags[name].gone_quiet, flags[name].slowing) for name, facts in found.items()}
