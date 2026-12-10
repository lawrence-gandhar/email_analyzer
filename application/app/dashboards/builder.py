"""The briefing, put together from counted facts. No model is asked. The sections are plain data, to be stored."""

from datetime import datetime

from app.dashboards.facts import ESCALATION, LATE, REPEATED, UNANSWERED, Overview

TITLES = {"risks": "Client risks", "opportunities": "Business opportunities", "actions": "Pending actions",
          "good": "Positive developments", "management": "Management attention required"}


def _line(client: str, mailboxes, text: str, quote: str = "", result_id: str = "") -> dict:
    return {"client": client, "mailboxes": list(mailboxes), "text": text, "quote": quote, "result_id": result_id}


def _risks(overview: Overview) -> list[dict]:
    found = []
    for c in overview.clients:
        said = []
        if c.band == "At risk":
            said.append(f"At risk: health {c.score} of 100.")
        if c.fall:
            said.append(f"Feeling fell {c.fall}.")
        if c.quiet:
            said.append("Gone quiet.")
        found += [_line(c.name, c.mailboxes, text, result_id=c.result_id) for text in said]
    for kind, text in ((UNANSWERED, "Waiting for our reply."), (REPEATED, "Wrote again before we answered.")):
        found += [_line(i.client, i.mailboxes, text, i.text, i.result_id) for i in overview.of(kind)]
    return found


def build(overview: Overview, since: datetime, now: datetime) -> list[dict]:
    """`since` is where "new" begins: a day or a week ago."""
    new = [o for o in overview.opportunities if o.open and o.first_seen > since]
    sections = {
        "risks": _risks(overview),
        "opportunities": [_line(o.client, o.mailboxes, f"New: {o.service or 'unnamed service'}.", o.quote,
                                o.result_id) for o in new],
        "actions": [_line(t.client, t.mailboxes, f"{t.what} Due {t.due}." if t.due else t.what,
                          result_id=t.result_id) for t in sorted(overview.todos, key=lambda t: t.due or "9999")],
        "good": [_line(p.client, p.mailboxes, "Appreciation.", p.quote, p.result_id)
                 for p in overview.praise if p.at > since]
        + [_line(o.client, o.mailboxes, f"Won: {o.service or 'unnamed service'}.") for o in overview.opportunities
           if o.stage == "won" and o.closed_at and o.closed_at > since],
        "management": [_line(i.client, i.mailboxes, "Escalation open.", i.text, i.result_id)
                       for i in overview.of(ESCALATION)]
        + [_line(i.client, i.mailboxes, f"Promise overdue since {i.due}.", i.text, i.result_id)
           for i in overview.of(LATE)]
        + [_line(o.client, o.mailboxes, f"{o.service or 'An'} opportunity has no owner.", o.quote, o.result_id)
           for o in overview.opportunities if o.open and not o.owner],
    }
    return [{"key": key, "title": TITLES[key], "lines": lines} for key, lines in sections.items()]


def shown(sections: list[dict], mailbox_ids: set[str]) -> list[dict]:
    """Without what came from a mailbox that may no longer be read."""
    return [{**section, "lines": [line for line in section["lines"] if set(line["mailboxes"]) <= mailbox_ids]}
            for section in sections]
