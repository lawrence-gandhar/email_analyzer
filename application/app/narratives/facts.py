"""The facts a narrative may use, one sentence each, with the analysis it came from. Counted and stored things only;
`wiring.py` hands over what the other features read."""

EMAILS = 8
RECENT = 5  # for a follow-up
LOOPS = 10
OBSERVATIONS = 12
LOOP_NAMES = {"escalation": "Escalation", "question": "Question from them", "promise": "Promise we made",
              "opportunity": "Request that could be a sale"}


def _day(moment) -> str:
    return f"{moment:%d %b %Y}"


def _said(email) -> str:
    return f"{_day(email.date)}: they wrote \"{email.subject}\". {email.summary or email.quote}".strip()


def _loop(loop) -> str:
    stands = loop.state or loop.status
    return f"{_day(loop.opened_at)}: {LOOP_NAMES.get(loop.kind, loop.kind)} ({stands}): \"{loop.quote}\" {loop.note}".strip()


def _history(known) -> list[tuple[str, str]]:
    found = []
    for direction, words in (("in", "Last heard from them on"), ("out", "We last wrote to them on")):
        moments = [m.sent_at for m in known.messages if m.direction == direction]
        if moments:
            found.append((f"{words} {_day(max(moments))}.", ""))
    return found


def briefing(standing, opportunities: list, todo: list[tuple[str, str, str]]) -> list[tuple[str, str]]:
    """`todo` is each waiting action as (what to do, by when, the analysis behind it)."""
    known, health = standing.facts, standing.health
    found = []
    if health.score is not None:
        found.append((f"Client health is {health.score} of 100: {health.band}.", ""))
    found += _history(known)
    emails = sorted(known.emails, key=lambda e: e.date, reverse=True)[:EMAILS]
    found += [(_said(e), e.result_id) for e in emails]
    loops = sorted((x for x in known.loops if x.status != "dismissed"), key=lambda x: x.opened_at, reverse=True)
    found += [(_loop(x), x.result_id) for x in loops[:LOOPS]]
    seen = sorted(known.observations, key=lambda o: o.date, reverse=True)[:OBSERVATIONS]
    found += [(f"{_day(o.date)}: noticed {o.kind.replace('_', ' ')} {o.value or o.topic}: \"{o.quote}\"", o.result_id)
              for o in seen]
    found += [(f"Open opportunity ({o.stage}): {o.service or 'service not named'}: \"{o.signals[-1].quote}\"",
               o.signals[-1].result_id) for o in opportunities]
    found += [(f"Suggested action, due {due}: {action}.", result_id) for action, due, result_id in todo]
    return found


def follow_up(standing) -> list[tuple[str, str]]:
    """What is still open, and the last few things they wrote."""
    known = standing.facts
    emails = sorted(known.emails, key=lambda e: e.date, reverse=True)[:RECENT]
    loops = sorted((x for x in known.loops if x.status == "open" and x.kind != "opportunity"),
                   key=lambda x: x.opened_at, reverse=True)
    return (_history(known) + [(_said(e), e.result_id) for e in emails]
            + [(_loop(x), x.result_id) for x in loops[:LOOPS]])
