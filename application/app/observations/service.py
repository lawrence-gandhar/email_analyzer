"""Keeps what each email tells about the client. A second analysis updates it; a person's "not real" stays."""

import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime

from app.evidence import plain, same
from app.observations.models import Observation
from app.observations.repository import ObservationRepository

NOT_REAL = "not_real"


@dataclass(frozen=True)
class Noticed:
    """One thing an analysis noticed, with where it belongs."""

    kind: str
    topic: str
    value: str
    note: str
    quote: str
    confidence: float | None
    unlisted: bool
    client: str
    observed_at: datetime
    sale_type: str = ""
    interest: str = ""
    expected: str = ""


def _about(item) -> tuple[str, str, str]:
    return item.kind, item.value.casefold(), item.topic.casefold()


class ObservationService:
    def __init__(self, repository: ObservationRepository) -> None:
        self._repository = repository

    async def record(self, mailbox_id: str, message_id: str, result_id: str, items: list[Noticed]) -> None:
        """Make the email's rows say what its newest analysis noticed. The same thing found again keeps its row;
        a row nobody judged and no longer found is deleted; a judged one is kept as it is."""
        unmatched = await self._repository.for_email(mailbox_id, message_id)
        taken: list[Observation] = []
        for item in items:
            def twin(row, item=item):
                return _about(row) == _about(item) and same(row.quote, item.quote)

            found = next((row for row in unmatched if twin(row)), None)
            if found:
                unmatched.remove(found)
                taken.append(found)
                await self._repository.change(Observation, found.uuid, result_id=result_id, value=item.value,
                                              topic=item.topic, note=item.note, confidence=item.confidence,
                                              unlisted=item.unlisted, client=item.client, sale_type=item.sale_type,
                                              interest=item.interest, expected=item.expected)
            elif not any(twin(row) for row in taken):  # a longer quote of what is already kept
                fingerprint = hashlib.sha256("\x00".join(
                    (mailbox_id, message_id, *_about(item), plain(item.quote))).encode()).hexdigest()
                row = Observation(mailbox_id=mailbox_id, message_id=message_id, result_id=result_id,
                                  fingerprint=fingerprint, **asdict(item))
                await self._repository.add(row)
                taken.append(row)
        gone = [row.uuid for row in unmatched if not row.verdict]
        if gone:
            await self._repository.remove(Observation, Observation.uuid.in_(gone))

    async def for_email(self, mailbox_id: str, message_id: str) -> list[Observation]:
        return await self._repository.for_email(mailbox_id, message_id)

    async def not_real(self, mailbox_ids: list[str], observation_id: str, username: str) -> Observation:
        """The AI was wrong. The row stays, as a labelled example."""
        return await self._judge(mailbox_ids, observation_id, NOT_REAL, username)

    async def undo(self, mailbox_ids: list[str], observation_id: str) -> Observation:
        return await self._judge(mailbox_ids, observation_id, "", "")

    async def _judge(self, mailbox_ids: list[str], observation_id: str, verdict: str, username: str) -> Observation:
        row = await self._repository.get(Observation, observation_id)
        if row is None or row.mailbox_id not in mailbox_ids:
            raise LookupError(observation_id)
        await self._repository.change(Observation, row.uuid, verdict=verdict, verdict_by=username)
        return row
