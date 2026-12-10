"""What one analysis found that needs acting on, as the result page shows it."""

import json
from dataclasses import dataclass

from app.pipeline.models import PipelineResult
from app.promptspec import ESCALATIONS

LABELS = ESCALATIONS | {"question": "Question to answer", "opportunity": "Opportunity", "promise": "Promise made"}


@dataclass(frozen=True)
class Attention:
    frustration: str  # "", "mild" or "strong"
    frustration_quote: str
    items: list[tuple[str, str, str, str]]  # label, note, quote, due


def attention(row: PipelineResult) -> Attention | None:
    """None when nothing was found. A damaged value gives none rather than failing the page."""
    try:
        found = json.loads(row.signals or "{}")
        level = found.get("frustration", "none")
        items = [(LABELS.get(item["kind"], item["kind"]), item.get("note", ""), item["quote"], item.get("due", ""))
                 for item in found.get("items", [])]
        quote = found.get("frustration_quote", "")
    except (ValueError, AttributeError, KeyError, TypeError):
        return None
    level = "" if level == "none" else level
    return Attention(level, quote, items) if level or items else None


def observed(row: PipelineResult) -> list[str] | None:
    """The quotes of what was noticed about the client, or None when this analysis did not look for it."""
    try:
        return [item["quote"] for item in json.loads(row.signals or "{}")["observations"]]
    except (ValueError, KeyError, TypeError):
        return None


def signal_quotes(row: PipelineResult) -> list[str]:
    found = attention(row)
    acted = [found.frustration_quote, *(item[2] for item in found.items)] if found else []
    return [quote for quote in dict.fromkeys((*acted, *(observed(row) or []))) if quote]
