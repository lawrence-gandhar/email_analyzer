"""One task per node: read the email, score its sentiment, classify it."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from html import unescape
from typing import Literal

from ai_kit.llm.base import LanguageModel, ModelError
from pydantic import BaseModel, Field, field_validator

from app.evidence import appears
from app.pipeline.progress import report
from app.promptspec import DEFAULTS, INTERESTS, OBSERVATIONS, SALE_TYPES, compose, compose_join
from app.pipeline.quotes import fingerprint, split_html, split_reply

NO_SUBJECT = "(no subject)"

_DROP = re.compile(r"<(script|style)\b.*?</\1\s*>", re.I | re.S)
_BREAK = re.compile(r"<\s*(br|/p|/div|/li|/tr|/h[1-6])\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]*>")


class SentimentReply(BaseModel):
    label: Literal["positive", "neutral", "negative", "mixed"]
    score: float = Field(ge=-1, le=1)
    reason: str = ""
    evidence: list[str] = []  # passages copied from the email; every one the model gives is kept


class CategoryReply(BaseModel):
    category: str
    confidence: float = Field(ge=0, le=1)
    reason: str = ""
    evidence: list[str] = []


class SummaryReply(BaseModel):
    summary: str


def _said(found) -> str:
    return "" if found is None else str(found).strip()


class Sales(BaseModel):
    """What the model suggests about a possible sale. A value it gets wrong is emptied, never refused."""

    sale_type: str = Field(default="", json_schema_extra={"enum": ["", *SALE_TYPES]})
    interest: str = Field(default="", json_schema_extra={"enum": ["", *INTERESTS]})
    expected: str = ""  # YYYY-MM-DD

    @field_validator("sale_type", "interest", "expected", mode="before")
    @classmethod
    def _word(cls, found) -> str:
        return _said(found)

    @field_validator("sale_type")
    @classmethod
    def _type(cls, found: str) -> str:
        return found if found in SALE_TYPES else ""

    @field_validator("interest")
    @classmethod
    def _interest(cls, found: str) -> str:
        return found if found in INTERESTS else ""


class Signal(Sales):
    kind: Literal["manager_request", "cancellation_threat", "formal_complaint", "question", "opportunity"]
    note: str = ""
    quote: str


class Observation(Sales):
    """One thing the email tells about the client. A value the model gets wrong is emptied, never refused: one bad
    observation must not fail the email's escalations."""

    kind: str = Field(json_schema_extra={"enum": list(OBSERVATIONS)})
    topic: str = ""
    value: str = ""
    note: str = ""
    quote: str = ""
    confidence: float | None = None

    @field_validator("kind", "topic", "value", "note", "quote", mode="before")
    @classmethod
    def _text(cls, found) -> str:
        return _said(found)

    @field_validator("confidence", mode="before")
    @classmethod
    def _share(cls, found) -> float | None:
        return found if isinstance(found, (int, float)) and 0 <= found <= 1 else None


class SignalsReply(BaseModel):
    frustration: Literal["none", "mild", "strong"] = "none"
    frustration_quote: str = ""
    items: list[Signal] = []
    observations: list[Observation] = []


class Promise(BaseModel):
    note: str = ""
    quote: str
    due: str = ""


class PromisesReply(BaseModel):
    promises: list[Promise] = []


def _tidy(text: str) -> str:
    lines = [line.strip() for line in text.replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _html_to_text(html: str) -> str:
    return unescape(_TAG.sub("", _BREAK.sub("\n", _DROP.sub("", html))))


Lookup = Callable[[str], Awaitable[dict | None]]  # a text's fingerprint -> the results already stored for it


def make_read_email(lookup: Lookup | None = None):
    """Turn the raw message into a clean subject and the plain text its sender newly wrote.

    The earlier messages a reply carries are set aside in `quoted` (they were analyzed when they arrived). With a
    `lookup`, a text already analyzed in this mailbox hands back its results in `reused` and no model is asked."""

    async def read_email(state: dict) -> dict:
        raw = state["raw"]
        if raw.get("text"):
            text, quoted = split_reply(raw["text"])
        elif raw.get("html"):
            html, quoted_html = split_html(raw["html"])
            if not _tidy(_html_to_text(html)):  # nothing but quotes: read it all, as with plain text
                html, quoted_html = raw["html"], ""
            text, quoted = split_reply(_html_to_text(html))
            quoted = _tidy("\n".join(part for part in (_html_to_text(quoted_html), quoted) if part))
        else:
            text, quoted = "", ""
        body = _tidy(text)
        update = {"subject": (raw.get("subject") or "").strip() or NO_SUBJECT, "body": body,
                  "quoted": _tidy(quoted), "body_hash": fingerprint(body)}
        if lookup and update["body_hash"] and (found := await lookup(update["body_hash"])):
            update["reused"] = found
        return update

    return read_email


read_email = make_read_email()


CHUNK_CHARS = 3000  # how much text one model call gets; the email itself is never cut, only sent in parts
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Part:
    text: str
    paragraphs: int  # paragraphs whose last words are in this part: adding them up gives the paragraphs of the email


def plan(body: str, size: int = CHUNK_CHARS) -> list[Part]:
    """The email in order as parts of about `size` characters. Paragraphs stay whole and are packed together
    until a part is full; a single paragraph longer than `size` is cut at sentence ends (and, failing those, at
    `size`). Every character of every paragraph is in some part, so nothing is lost."""
    pieces: list[tuple[str, int]] = []  # (text, 1 when it is the end of a paragraph)
    for paragraph in re.split(r"\n\s*\n", body):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            pieces.append((paragraph, 1))
            continue
        current = ""
        for sentence in _SENTENCE.split(paragraph):
            while len(sentence) > size:
                if current:
                    pieces.append((current, 0))
                    current = ""
                pieces.append((sentence[:size], 0))
                sentence = sentence[size:]
            if current and len(current) + 1 + len(sentence) > size:
                pieces.append((current, 0))
                current = ""
            current = f"{current} {sentence}".strip()
        pieces.append((current, 1))
    parts: list[Part] = []
    for text, ends in pieces:
        if parts and len(parts[-1].text) + 2 + len(text) <= size:
            parts[-1] = Part(parts[-1].text + "\n\n" + text, parts[-1].paragraphs + ends)
        else:
            parts.append(Part(text, ends))
    return parts or [Part("", 0)]


def chunks(body: str, size: int = CHUNK_CHARS) -> list[str]:
    return [part.text for part in plan(body, size)]


def paragraph_count(body: str) -> int:
    return sum(part.paragraphs for part in plan(body))


def _part_text(state: dict, part: str, number: int, total: int) -> str:
    where = f"\n(Part {number} of {total} of one long email; judge only this part.)" if total > 1 else ""
    return f"Subject: {state['subject']}{where}\n\n{part}"


async def _ask_each(llm: LanguageModel, system: str, state: dict, schema,
                    header: str = "") -> tuple[list, list[int]]:
    """Every part in turn, waiting for each reply; with the parts' sizes. One failing part fails the lot."""
    parts = plan(state["body"])
    total, done, replies = sum(part.paragraphs for part in parts), 0, []
    await report(0, total)
    for n, part in enumerate(parts, 1):
        try:
            replies.append(await llm.generate(system, header + _part_text(state, part.text, n, len(parts)), schema))
        except ModelError as error:
            if len(parts) > 1 and error.detail:
                raise ModelError(error.code, f"{error.detail} (part {n} of {len(parts)})") from None
            raise
        done += part.paragraphs
        await report(done, total)
    return replies, [max(len(part.text), 1) for part in parts]


def _label(score: float) -> str:
    return "positive" if score >= 0.2 else "negative" if score <= -0.2 else "neutral"


CLEAR = 0.4  # how strong a feeling is "clear": parts this far apart on both sides make a long email mixed


def _combined(replies: list, score: float) -> str:
    if any(r.label == "mixed" for r in replies) or (
            max(r.score for r in replies) >= CLEAR and min(r.score for r in replies) <= -CLEAR):
        return "mixed"
    return _label(score)


def _unique(quotes) -> list[str]:
    return list(dict.fromkeys(quote for quote in quotes if quote))


def make_analyze_sentiment(llm: LanguageModel, instructions: str = DEFAULTS["sentiment"]):
    system = compose("sentiment", instructions, [])

    async def analyze_sentiment(state: dict) -> dict:
        if state.get("reused"):
            return {"sentiment": state["reused"]["sentiment"]}
        replies, sizes = await _ask_each(llm, system, state, SentimentReply)
        if len(replies) == 1:
            reply = replies[0]
            return {"sentiment": {"label": reply.label, "score": reply.score, "reason": reply.reason.strip(),
                                  "evidence": reply.evidence}}
        score = sum(r.score * size for r, size in zip(replies, sizes, strict=True)) / sum(sizes)
        strongest = max(replies, key=lambda r: abs(r.score))  # the part that says most about the feeling
        return {"sentiment": {"label": _combined(replies, score), "score": round(score, 3), "reason": strongest.reason.strip(),
                              "evidence": _unique(q for r in replies for q in r.evidence)}}

    return analyze_sentiment


def make_classify_email(llm: LanguageModel, categories: list[str], instructions: str = DEFAULTS["category"]):
    allowed = [c.strip().lower() for c in categories]
    system = compose("category", instructions, allowed)

    async def classify_email(state: dict) -> dict:
        if state.get("reused"):
            return {"category": state["reused"]["category"]}
        replies, sizes = await _ask_each(llm, system, state, CategoryReply)
        names = [reply.category.strip().lower() for reply in replies]
        for number, name in enumerate(names, 1):
            if name not in allowed:
                where = f" (part {number} of {len(names)})" if len(names) > 1 else ""
                said = " ".join(name.split())[:40]
                raise ModelError("model_bad_reply", f'the model answered "{said}", which is not one of: '
                                                    f'{", ".join(allowed)}{where}')
        weight: dict[str, float] = {}
        for name, reply, size in zip(names, replies, sizes, strict=True):
            weight[name] = weight.get(name, 0) + reply.confidence * size
        winner = max(weight, key=weight.get)
        votes = [(reply, size) for name, reply, size in zip(names, replies, sizes, strict=True) if name == winner]
        confidence = sum(r.confidence * size for r, size in votes) / sum(size for _, size in votes)
        if len(replies) > 1:  # the share of the email that agrees counts against the confidence
            confidence *= sum(size for _, size in votes) / sum(sizes)
        best = max((r for r, _ in votes), key=lambda r: r.confidence)
        return {"category": {"category": winner, "confidence": round(confidence, 3), "reason": best.reason.strip(),
                             "evidence": _unique(q for r, _ in votes for q in r.evidence)}}

    return classify_email


def make_summarize_email(llm: LanguageModel, instructions: str = DEFAULTS["summary"]):
    system = compose("summary", instructions, [])
    join = compose_join(instructions)

    async def summarize_email(state: dict) -> dict:
        if state.get("reused"):
            return {"summary": state["reused"]["summary"]}
        replies, _ = await _ask_each(llm, system, state, SummaryReply)
        if len(replies) == 1:
            return {"summary": replies[0].summary.strip()}
        parts = "\n".join(f"{n}. {reply.summary.strip()}" for n, reply in enumerate(replies, 1))
        await report(sum(p.paragraphs for p in plan(state["body"])), sum(p.paragraphs for p in plan(state["body"])),
                     "Combining the summaries of the parts into one.")
        final = await llm.generate(join, f"Subject: {state['subject']}\n\n{parts}", SummaryReply)
        return {"summary": final.summary.strip()}

    return summarize_email


FRUSTRATION = ("none", "mild", "strong")


def _proven(body: str, items: list[dict]) -> list[dict]:
    """Only what the email itself says, each once: a quote that is not in the new text drops the claim."""
    kept: dict[tuple[str, ...], dict] = {}
    for item in items:
        quote = item["quote"].strip()
        if len(quote) > 2 and appears(body, quote):
            about = (item.get("value", "").lower(), item.get("topic", "").lower())  # observations only
            kept.setdefault((item["kind"], " ".join(quote.lower().split()), *about), item | {"quote": quote})
    return list(kept.values())


SERVICE_FIELD = {"service_interest": "value", "competitor": "topic"}  # where each kind names a service


def _listed(item: dict, services: tuple[str, ...]) -> dict:
    """A service on the Admin's list takes its spelling there; any other keeps the model's name and says so."""
    field = SERVICE_FIELD.get(item["kind"])
    if not services or not field or not item[field]:
        return item
    known = {name.casefold(): name for name in services}
    found = known.get(item[field].casefold())
    return item | ({field: found} if found else {"unlisted": True})


def make_detect_signals(llm: LanguageModel, instructions: str = DEFAULTS["signals"],
                        services: tuple[str, ...] = ()):
    system = compose("signals", instructions, [], services)

    async def detect_signals(state: dict) -> dict:
        if state.get("reused"):
            return {"signals": state["reused"]["signals"]}
        sent = _sent_on(state.get("raw") or {})
        header = f"Sent on: {sent:%A} {sent.isoformat()}\n" if sent else ""
        replies, _ = await _ask_each(llm, system, state, SignalsReply, header)
        level, quote = "none", ""
        for reply in replies:
            if FRUSTRATION.index(reply.frustration) > FRUSTRATION.index(level) \
                    and appears(state["body"], reply.frustration_quote):
                level, quote = reply.frustration, reply.frustration_quote.strip()
        items = [{"kind": i.kind, "note": i.note.strip(), "quote": i.quote, "due": "", "sale_type": i.sale_type,
                  "interest": i.interest, "expected": _due(i.expected, sent)} for r in replies for i in r.items]
        seen = [_listed(o.model_dump(), services) | {"expected": _due(o.expected, sent)}
                for r in replies for o in r.observations if o.kind in OBSERVATIONS]
        # "observations" is there even when empty: a result without it was made before they were looked for.
        return {"signals": {"frustration": level, "frustration_quote": quote,
                            "items": _proven(state["body"], items),
                            "observations": _proven(state["body"], seen)}}

    return detect_signals


def _due(text: str, sent: date | None) -> str:
    """The date as YYYY-MM-DD, or nothing when it is not a date or falls before the email was sent."""
    try:
        found = date.fromisoformat(text.strip())
    except ValueError:
        return ""
    return "" if sent and found < sent else found.isoformat()


def _sent_on(raw: dict) -> date | None:
    value = raw.get("date")
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return value.date() if value else None


def make_detect_promises(llm: LanguageModel, instructions: str = DEFAULTS["promises"]):
    system = compose("promises", instructions, [])

    async def detect_promises(state: dict) -> dict:
        sent = _sent_on(state.get("raw") or {})
        header = f"Sent on: {sent:%A} {sent.isoformat()}\n" if sent else ""
        replies, _ = await _ask_each(llm, system, state, PromisesReply, header)
        items = [{"kind": "promise", "note": p.note.strip(), "quote": p.quote, "due": _due(p.due, sent)}
                 for r in replies for p in r.promises]
        return {"signals": {"frustration": "none", "frustration_quote": "", "items": _proven(state["body"], items)}}

    return detect_promises
