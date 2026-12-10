"""One writer for every narrative: facts in, cited text out, kept until its facts change."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from ai_kit.errors import Rejected
from ai_kit.llm.base import LanguageModel, ModelError
from ai_kit.llm.usage import metering
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError

from app.money import cost_of, money
from app.narratives.cite import Fact, keep, numbered
from app.narratives.models import Narrative, NarrativeUsage
from app.narratives.repository import NarrativeRepository
from app.promptspec import Prompt, compose, digest


class Statement(BaseModel):
    text: str
    cites: list[int]


class BriefingReply(BaseModel):
    where_we_stand: list[Statement]
    to_raise: list[Statement]
    hypotheses: list[Statement]


class FollowUpReply(BaseModel):
    subject: str
    paragraphs: list[Statement]


KINDS: dict[str, type[BaseModel]] = {"client_briefing": BriefingReply, "follow_up": FollowUpReply}


@dataclass(frozen=True)
class Limits:
    monthly: Decimal | None  # None: no limit
    price_input: Decimal | None
    price_output: Decimal | None


@dataclass(frozen=True)
class Written:
    """A narrative as it is read back."""

    uuid: str
    sections: dict
    facts: list[Fact]
    digest: str
    created_at: datetime

    @property
    def sources(self) -> set[tuple[str, str]]:
        return {source for fact in self.facts for source in fact.sources}


def _read(row: Narrative) -> Written:
    facts = [Fact(f["text"], f["result_id"], tuple(tuple(source) for source in f["sources"]))
             for f in json.loads(row.facts)]
    return Written(row.uuid, json.loads(row.sections), facts, row.digest, row.created_at)


class NarrativeService:
    def __init__(self, repository: NarrativeRepository, *, model_for: Callable[[], Awaitable[LanguageModel]],
                 limits: Callable[[], Awaitable[Limits]], prompt: Callable[[str], Awaitable[Prompt]],
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._repository, self._model_for, self._limits = repository, model_for, limits
        self._prompt, self._clock = prompt, clock

    async def kept(self, owner: str, view: str, kind: str, client: str, mailbox_ids: list[str]) -> Written | None:
        """The stored one, unless it drew on a mailbox this person may no longer read."""
        row = await self._repository.one(owner, view, kind, client)
        if row is None:
            return None
        found = _read(row)
        return found if {box for box, _ in found.sources} <= set(mailbox_ids) else None

    async def fingerprint(self, kind: str, facts: list[Fact]) -> str:
        prompt = await self._prompt(kind)
        return digest(prompt.instructions, *(fact.text for fact in facts))

    async def write(self, *, actor: str, kind: str, view: str, client: str,
                    facts: list[Fact]) -> tuple[Written, bool]:
        """The narrative and whether it was just written. Rejected, in words for the page, when it cannot be."""
        if not facts:
            raise Rejected("Not enough mail from this client to write from.")
        name = await self.fingerprint(kind, facts)
        row = await self._repository.one(actor, view, kind, client)
        if row is not None and row.digest == name and _read(row).facts == facts:
            return _read(row), False
        limits = await self._limits()
        await self._within(limits)
        sections = await self._ask(actor, kind, client, facts, limits)
        stored = Narrative(owner_username=actor, view=view, kind=kind, client=client, digest=name,
                           sections=json.dumps(sections), created_at=self._clock(),
                           facts=json.dumps([{"text": f.text, "result_id": f.result_id, "sources": f.sources}
                                             for f in facts]))
        try:
            await self._repository.replace(stored)
        except IntegrityError:
            raise Rejected("This is already being written. Reload the page in a moment.") from None
        return _read(stored), True

    async def _within(self, limits: Limits) -> None:
        if limits.monthly is None:
            return
        if limits.price_input is None or limits.price_output is None:
            raise Rejected("A monthly spend limit is set but the model prices are not, so spend cannot be "
                           "counted. Ask the Admin to set the prices on Settings.")
        month = self._clock().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if await self._repository.spent_since(month) >= limits.monthly:
            raise Rejected(f"The monthly spend limit for narratives ({money(limits.monthly)}) is used up. "
                           "It starts again on the 1st.")

    async def _ask(self, actor: str, kind: str, client: str, facts: list[Fact], limits: Limits) -> dict:
        model = await self._model_for()
        system = compose(kind, (await self._prompt(kind)).instructions, [])
        status = "failed"
        with metering() as used:
            try:
                reply = await model.generate(system, f"Client: {client}\n\nFacts:\n{numbered(facts)}", KINDS[kind])
                status = "done"
            except ModelError as error:
                raise Rejected(f"The AI could not write this ({error.code}). Try again, or tell the Admin.") from None
            finally:
                if used.calls:
                    sent, answered = ((used.input_tokens, used.output_tokens) if used.complete else (None, None))
                    await self._repository.add(NarrativeUsage(
                        owner_username=actor, kind=kind, status=status, model=used.model, input_tokens=sent,
                        output_tokens=answered, created_at=self._clock(),
                        cost=cost_of(sent, answered, limits.price_input, limits.price_output)))
        found = reply.model_dump()
        return {part: keep(value, len(facts)) if isinstance(value, list) else value for part, value in found.items()}
