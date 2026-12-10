"""A client's standing as the page shows it. Counted facts and the AI's suggestions are labelled apart."""

from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote

from service_kit.web import when
from ui_kit import Badge, Badges, ChartPoint, ColumnChart, Column, Stacked, Table

from app.health.service import Standing
from app.health.trend import over_time
from app.insight import Evidence, Insight
from app.promptspec import ESCALATIONS, OBSERVATIONS
from app.sentiment import TONES

BAND_TONES = {"Healthy": "success", "Needs attention": "warning", "At risk": "danger"}
WELL = ("appreciation", "confidence_up")
SHORT = ("unmet_requirement", "trust_concern", "confidence_down")
LEADERSHIP = ("leadership_feedback",)
LOOP_TITLES = {"escalation": "Escalation", "promise": "Promise made"}
WEEKS = 12
TIMELINE = 50
REVIEW = "Schedule a relationship review and address what is still open."


@dataclass(frozen=True)
class Entry:
    """One thing the AI found, with the words that show it."""

    title: str
    note: str
    quote: str
    date: datetime
    result_id: str


@dataclass(frozen=True)
class Event:
    """One line of the timeline."""

    tone: str
    title: str
    who: str
    when: str
    detail: str
    date: datetime


def address(base: str, client: str) -> str:
    return f"{base}/{quote(client, safe='@.')}"


def health_badge(standing: Standing, href: str = "") -> Badge:
    health = standing.health
    if health.score is None:
        return Badge("Not enough data", "neutral", href=href)
    return Badge(f"{health.score} · {health.band}", BAND_TONES[health.band], href=href)


def escalations(standing: Standing) -> int:
    return sum(loop.kind == "escalation" and loop.status == "open" for loop in standing.facts.loops)


def signals(standing: Standing) -> Badges | str:
    waiting = escalations(standing)
    found = ([Badge("Deteriorating", "danger")] if standing.fall else []) \
        + ([Badge("Gone quiet", "danger")] if standing.gone_quiet else []) \
        + ([Badge("Replies slowing", "warning")] if standing.slowing else []) \
        + ([Badge(f"{waiting} open escalation{'s' if waiting != 1 else ''}", "warning")] if waiting else [])
    return Badges(found) if found else "—"


def client_list(standings: list[Standing], base: str) -> Table:
    rows = [{"client": Stacked(s.facts.client, f"{len(s.facts.messages)} messages"),
             "health": health_badge(s, address(base, s.facts.client)), "signals": signals(s)} for s in standings]
    return Table("client-insights", [Column("client", "Client"), Column("health", "Health"),
                                     Column("signals", "Signals")], rows,
                 "No client mail recorded yet. It appears after a mailbox that tracks clients has run.")


def ranked(standings: list[Standing]) -> list[Standing]:
    """Lowest score first; those without one last."""
    return sorted(standings, key=lambda s: (s.health.score is None, s.health.score or 0, s.facts.client))


def score_insight(standing: Standing, now: datetime) -> Insight | None:
    health = standing.health
    if health.score is None:
        return None
    measured = ", ".join(d.name.lower() for d in health.dimensions if d.value is not None)
    return Insight(f"{health.score} of 100: {health.band}", reason=f"Counted from {measured}.", observed_at=now)


def fall_insight(standing: Standing, now: datetime) -> Insight | None:
    fall = standing.fall
    if fall is None:
        return None
    return Insight("Deteriorating", observed_at=now, action=REVIEW,
                   reason=(f"The mean sentiment score fell from {fall.before:+.2f} to {fall.recent:+.2f} between the "
                           f"{fall.days} days before and the last {fall.days}."),
                   evidence=[Evidence(e.result_id, e.message_id, e.quote, e.date)
                             for e in fall.emails if e.quote][:3])


def feeling_insights(standing: Standing, now: datetime) -> list[Insight]:
    """The emails behind a dimension of the score."""
    return [Insight(f"{d.name}: {d.value} of 100", reason=d.reason, observed_at=now, evidence=d.evidence)
            for d in standing.health.dimensions if d.value is not None and d.evidence]


def dimension_table(standing: Standing) -> Table:
    rows = [{"part": d.name, "weight": str(d.weight),
             "value": "Left out" if d.value is None else str(d.value), "why": d.reason}
            for d in standing.health.dimensions]
    return Table("health-parts", [Column("part", "Part"), Column("weight", "Weight"), Column("value", "Out of 100"),
                                  Column("why", "Why")], rows)


def chart(standing: Standing, now: datetime) -> ColumnChart:
    points = [ChartPoint(f"{p.start:%d %b}", 0 if p.mean is None else (p.mean + 1) * 50,
                         "no mail" if p.mean is None else f"{p.mean:+.2f} from {p.count}")
              for p in over_time(standing.facts.emails, "week", now)[-WEEKS:]]
    return ColumnChart("Sentiment by week", points, top=100, top_label="+1", middle_label="0", zero_label="-1",
                       empty="No analyzed email to draw yet.")


def _newest(entries: list[Entry]) -> list[Entry]:
    return sorted(entries, key=lambda e: e.date, reverse=True)


def observed(standing: Standing, kinds: tuple[str, ...]) -> list[Entry]:
    return _newest([Entry(OBSERVATIONS[o.kind][0], o.note or o.value, o.quote, o.date, o.result_id)
                    for o in standing.facts.observations if o.kind in kinds])


def short(standing: Standing) -> list[Entry]:
    raised = [Entry(ESCALATIONS.get(loop.subtype, "Escalation"), loop.note, loop.quote, loop.opened_at, loop.result_id)
              for loop in standing.facts.loops if loop.kind == "escalation"]
    return _newest(raised + observed(standing, SHORT))


def timeline(standing: Standing) -> list[Event]:
    client = standing.facts.client

    def event(tone: str, title: str, who: str, date: datetime, detail: str) -> Event:
        return Event(tone, title, who, when(date), detail, date)

    events = [event(TONES.get(e.label, "neutral"), e.subject or "(no subject)", client, e.date, e.summary)
              for e in standing.facts.emails]
    events += [event("warning", LOOP_TITLES[loop.kind], "We" if loop.kind == "promise" else client, loop.opened_at,
                     loop.note or loop.quote) for loop in standing.facts.loops if loop.kind in LOOP_TITLES]
    events += [event("neutral", OBSERVATIONS[o.kind][0], client, o.date,
                     f"AI suggestion: {o.value or o.note or o.quote}")
               for o in standing.facts.observations if o.kind in OBSERVATIONS]
    return sorted(events, key=lambda e: e.date, reverse=True)[:TIMELINE]


def context(standing: Standing, now: datetime) -> dict:
    """Everything `client.html` shows."""
    return {"standing": standing, "score": score_insight(standing, now), "fall": fall_insight(standing, now),
            "feelings": feeling_insights(standing, now), "parts": dimension_table(standing),
            "chart": chart(standing, now),
            "opportunities": sum(l.kind == "opportunity" and l.status == "open" for l in standing.facts.loops),
            "sections": (("What we do well", observed(standing, WELL), "No appreciation noticed yet."),
                         ("Where we fall short", short(standing), "Nothing of the kind noticed."),
                         ("Leadership feedback", observed(standing, LEADERSHIP), "No feedback about leadership noticed.")),
            "events": timeline(standing)}
