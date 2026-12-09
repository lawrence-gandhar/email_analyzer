"""Split a reply into what its sender newly wrote and the earlier messages it carries.

In a mail chain every reply repeats the mails before it. Those were analyzed when they arrived, so only the new part
is sent to the model. The old part is kept (never thrown away) so a person can still read it."""

import hashlib
import re

_QUOTE_LINE = re.compile(r"^\s*>")
_RULE = re.compile(r"^\s*_{8,}\s*$")
_ORIGINAL = re.compile(r"^\s*-{2,}\s*(original message|original mail|ursprüngliche nachricht|message d'origine)\s*-{2,}\s*$",
                       re.I)
# "On <date>, <name> wrote:", and the same in French, German, Spanish and Italian; it may wrap over two or three lines.
_ATTRIBUTION = re.compile(r"^(on|le|am|el|il)\s.{0,300}?\b(wrote|a écrit|schrieb|escribió|scrisse)\b.{0,100}:\s*$",
                          re.I | re.S)
_FROM = re.compile(r"^\s*(from|von|de)\s*:\s*\S", re.I)
_HEADER_KEYS = re.compile(r"^\s*(sent|date|to|cc|subject|gesendet|an|betreff|envoyé|objet)\s*:", re.I)
_BLOCKQUOTE = re.compile(r"<blockquote\b[^>]*>(?:(?!<blockquote\b).)*?</blockquote\s*>", re.I | re.S)


def _attribution_lines(lines: list[str], i: int) -> int:
    """How many lines from `i` make up an "On … wrote:" line (0 when they are not one)."""
    for span in (1, 2, 3):
        if i + span <= len(lines) and _ATTRIBUTION.match(" ".join(part.strip() for part in lines[i:i + span])):
            return span
    return 0


def _is_header_block(lines: list[str], i: int) -> bool:
    if not _FROM.match(lines[i]):
        return False
    keys = {m.group(1).lower() for line in lines[i + 1:i + 6] if (m := _HEADER_KEYS.match(line))}
    ruled = i > 0 and bool(_RULE.match(lines[i - 1]))  # Outlook draws a line above the quoted header
    return len(keys) >= (1 if ruled else 2)  # a lone "From:" in a sentence is not a quoted header


def _starts_quote(lines: list[str], i: int) -> bool:
    for j in range(i, len(lines)):
        if lines[j].strip():
            return bool(_QUOTE_LINE.match(lines[j]))
    return False


def _cut_index(lines: list[str]) -> tuple[int, set[int]]:
    """Where the quoted tail starts (len(lines) when none), and the attribution lines that head ">" quotes."""
    attributions: set[int] = set()
    i = 0
    while i < len(lines):
        if _ORIGINAL.match(lines[i]):
            return i, attributions
        span = _attribution_lines(lines, i)
        if span:
            if _starts_quote(lines, i + span):  # answers may sit between the ">" lines: drop only the quoted lines
                attributions.update(range(i, i + span))
                i += span
                continue
            return i, attributions
        if _is_header_block(lines, i) and any(line.strip() for line in lines[:i]):
            while i > 0 and (not lines[i - 1].strip() or _RULE.match(lines[i - 1])):
                i -= 1
            return i, attributions
        i += 1
    return len(lines), attributions


def _tidy(lines: list[str]) -> str:
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in lines)).strip()


def split_reply(text: str) -> tuple[str, str]:
    """(what the sender newly wrote, the earlier messages). When nothing new is left the whole text is returned
    as new, so a mail made only of quotes is still analyzed rather than silently emptied."""
    lines = text.replace("\r", "").split("\n")
    cut, attributions = _cut_index(lines)
    kept: list[str] = []
    dropped: list[str] = []
    for n, line in enumerate(lines[:cut]):
        (dropped if n in attributions or _QUOTE_LINE.match(line) else kept).append(line)
    dropped.extend(lines[cut:])
    new = _tidy(kept)
    if not new or not dropped:
        return text, ""
    return new, _tidy(dropped)


def split_html(html: str) -> tuple[str, str]:
    """The HTML without its <blockquote>s, and the blocks that were taken out (innermost first)."""
    removed: list[str] = []

    def take(match: re.Match) -> str:
        removed.append(match.group(0))
        return ""

    while True:
        html, count = _BLOCKQUOTE.subn(take, html, count=1)
        if not count:
            break
    return html, "\n".join(removed)


def fingerprint(text: str) -> str:
    """Names a text regardless of case and spacing, so the same words under another Message-ID are recognised."""
    words = " ".join(text.lower().split())
    return hashlib.sha256(words.encode()).hexdigest() if words else ""
