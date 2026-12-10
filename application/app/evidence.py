"""Where in an email the AI's quotes are, so the page can highlight what supports its answers."""

import json
import re

from ui_kit import EmailSegment, HighlightedEmail

_SPACE = re.compile(r"\s+")


def quotes(text: str) -> list[str]:
    """The stored quotes. A damaged value gives none rather than failing the page."""
    try:
        found = json.loads(text or "[]")
    except ValueError:
        return []
    return [quote for quote in found if isinstance(quote, str)] if isinstance(found, list) else []


def plain(text: str) -> str:
    """A quote as it is compared: case, spacing and closing marks aside."""
    return " ".join(text.lower().split()).strip(" .?!")


def same(first: str, second: str) -> bool:
    """Two quotes of the same words, one of which may be longer than the other."""
    first, second = plain(first), plain(second)
    return first in second or second in first


def _squeezed(text: str) -> tuple[str, list[int]]:
    """Lower-case text with every run of whitespace as one space, and where each of its characters began in `text`."""
    out, starts, pending = [], [], False
    for index, char in enumerate(text):
        if char.isspace():
            pending = bool(out)
            if pending:
                out_space = (" ", index)
            continue
        if pending:
            out.append(out_space[0])
            starts.append(out_space[1])
            pending = False
        out.append(char.lower())
        starts.append(index)
    return "".join(out), starts


def _find(body: str, squeezed: str, starts: list[int], quote: str) -> tuple[int, int] | None:
    quote = quote.strip()
    if not quote:
        return None
    at = body.find(quote)
    if at != -1:
        return at, at + len(quote)
    needle = _SPACE.sub(" ", quote).lower()
    at = squeezed.find(needle)
    if at == -1:
        return None
    last = at + len(needle) - 1
    return starts[at], starts[last] + 1


def appears(body: str, quote: str) -> bool:
    """The quote is in the email, as written or ignoring case and spacing. A claim without one is not shown."""
    squeezed, starts = _squeezed(body)
    return _find(body, squeezed, starts, quote) is not None


def highlights(body: str, sentiment: list[str], category: list[str],
               signal: list[str] | None = None) -> HighlightedEmail:
    """`body` cut into segments, each knowing which answers it supports. A quote is found as written or, failing
    that, ignoring case and spacing; its first place in the email is the one marked. Quotes that are not in the
    email are returned apart, because an AI quoting what is not there is something to see."""
    squeezed, starts = _squeezed(body)
    spans: list[tuple[int, int, str]] = []
    missing: list[tuple[str, str]] = []
    for kind, quotes in (("sentiment", sentiment), ("category", category), ("signal", signal or [])):
        for quote in quotes:
            found = _find(body, squeezed, starts, quote)
            if found:
                spans.append((*found, kind))
            elif quote.strip():
                missing.append((kind, quote.strip()))
    cuts = sorted({0, len(body), *(edge for start, end, _ in spans for edge in (start, end))})
    segments: list[EmailSegment] = []
    for start, end in zip(cuts, cuts[1:], strict=False):
        kinds = tuple(sorted({kind for s, e, kind in spans if s <= start and end <= e}))
        if segments and segments[-1].kinds == kinds:
            segments[-1] = EmailSegment(segments[-1].text + body[start:end], kinds)
        else:
            segments.append(EmailSegment(body[start:end], kinds))
    return HighlightedEmail(segments, missing)
