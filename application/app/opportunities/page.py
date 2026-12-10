"""The tables of the opportunity pages. What the AI suggested is labelled apart from what a person chose."""

from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import quote, urlencode

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Stacked, Table

from app.opportunities.facts import Mention, Report
from app.opportunities.pipeline import CLOSED_STAGES, OPEN_STAGES, Opportunity
from app.promptspec import SALE_TYPES

VIEWS = (("pipeline", "Pipeline"), ("noowner", "No owner"), ("leakage", "Leakage"), ("renewals", "Renewals"),
         ("dormant", "Dormant"), ("competitors", "Competitors"), ("closed", "Won and lost"), ("forecast", "Forecast"))
ABOUT = {
    "pipeline": "Open opportunities, the latest discussed first. A reply moves one to Followed up, a quote or "
                "proposal sent to the client to Proposal sent.",
    "noowner": "Open opportunities with nobody named as looking after them.",
    "leakage": "Left without follow-up, or with a proposal unanswered, for longer than the days set on Settings.",
    "renewals": "Open renewals, the soonest first. A date comes from the email or from the owner.",
    "dormant": "Clients who have gone quiet and showed interest before.",
    "competitors": "Other suppliers your clients mentioned, as the AI read them.",
    "closed": "What was recorded as won or lost, and why.",
    "forecast": "Open opportunities counted by stage and by the quarter expected. No probability is guessed.",
}
STAGES = {"identified": ("Identified", "neutral"), "followed_up": ("Followed up", "warning"),
          "proposal_sent": ("Proposal sent", "warning"), "won": ("Won", "success"), "lost": ("Lost", "danger")}
UNNAMED = "Service not named"


@dataclass(frozen=True)
class Reader:
    """Who is looking: where pages and emails open, and the mailbox names to show."""

    path: str
    email_base: str
    names: dict[str, str]


def address(reader: Reader, item: Opportunity) -> str:
    query = {"box": item.mailbox_id, "service": item.service, "row": item.uuid if item.closed_at else ""}
    return (f"{reader.path}/{quote(item.client, safe='@.')}?"
            + urlencode({name: value for name, value in query.items() if value}, quote_via=quote))


def kind_of(item: Opportunity) -> str:
    named = SALE_TYPES.get(item.sale_type)
    if not named:
        return "Type not suggested"
    return named if item.set_type else f"{named} (AI suggestion)"


def quarter(day: str) -> str:
    return f"{day[:4]} Q{(int(day[5:7]) - 1) // 3 + 1}" if day else "No date"


def rows_of(view: str, report: Report, stage: str = "", sale_type: str = "") -> list:
    """What this view lists, in its order."""
    found = report.opportunities
    open_ones = sorted((o for o in found if o.stage in OPEN_STAGES), key=lambda o: o.last_discussed, reverse=True)
    if view == "pipeline":
        return [o for o in open_ones if (not stage or o.stage == stage) and (not sale_type or o.sale_type == sale_type)]
    if view == "noowner":
        return [o for o in open_ones if not o.owner]
    if view == "leakage":
        return sorted((o for o in open_ones if o.leak), key=lambda o: o.last_discussed)
    if view == "renewals":
        return sorted((o for o in open_ones if o.sale_type == "renewal"), key=lambda o: o.expected or "9999")
    if view == "dormant":
        return sorted((o for o in found if o.client in report.quiet), key=lambda o: o.client)
    if view == "closed":
        return sorted((o for o in found if o.stage in CLOSED_STAGES), key=lambda o: o.closed_at, reverse=True)
    if view == "competitors":
        named: dict[str, list[Mention]] = {}
        for mention in sorted(report.competitors, key=lambda m: m.at):
            named.setdefault(mention.name.casefold(), []).append(mention)
        return sorted(named.values(), key=len, reverse=True)
    quarters: dict[str, dict[str, int]] = {}
    for item in open_ones:
        counts = quarters.setdefault(quarter(item.expected), dict.fromkeys(OPEN_STAGES, 0))
        counts[item.stage] += 1
    return sorted(quarters.items(), key=lambda pair: (pair[0] == "No date", pair[0]))


def _client(reader: Reader, item: Opportunity) -> Stacked:
    return Stacked(item.client, reader.names.get(item.mailbox_id, ""))


def _list(reader: Reader, rows: list[Opportunity], empty: str) -> Table:
    shown = []
    for item in rows:
        under = [kind_of(item)]
        if item.interest:
            under.append(f"{item.interest} interest")
        when_expected = item.expected or "No date"
        shown.append({
            "client": _client(reader, item),
            "what": Stacked(item.service or UNNAMED, " · ".join(under)),
            "stage": Badge(*STAGES[item.stage]),
            "expected": Stacked(when_expected, item.timeline and f"“{item.timeline}”"),
            "owner": item.owner or "Nobody",
            "last": Stacked(when(item.last_discussed), item.reason if item.closed_at else item.leak),
            "actions": Actions([Action("Open", "la-folder-open", href=address(reader, item))])})
    return Table("opportunities", [Column("client", "Client"), Column("what", "Opportunity"), Column("stage", "Stage"),
                                   Column("expected", "Expected"), Column("owner", "Owner"),
                                   Column("last", "Last raised"), Column("actions", "")], shown, empty)


def _competitors(reader: Reader, rows: Iterable[list[Mention]], empty: str) -> Table:
    shown = []
    for mentions in rows:
        latest = mentions[-1]
        shown.append({
            "name": latest.name, "count": str(len(mentions)),
            "who": Stacked(", ".join(sorted({m.client for m in mentions})),
                           ", ".join(sorted({m.service for m in mentions if m.service}))),
            "why": Stacked(latest.note or "No reason given", f"“{latest.quote}”"),
            "actions": Actions([Action("Open the email", "la-envelope-open",
                                       href=f"{reader.email_base}/{latest.result_id}")])})
    return Table("opportunities", [Column("name", "Competitor"), Column("count", "Mentions"),
                                   Column("who", "Clients and services"), Column("why", "Latest, as the AI read it"),
                                   Column("actions", "")], shown, empty)


def _forecast(reader: Reader, rows: list, empty: str) -> Table:
    shown = [{"quarter": name, **{stage: str(counts[stage]) for stage in OPEN_STAGES},
              "all": str(sum(counts.values()))} for name, counts in rows]
    return Table("opportunities", [Column("quarter", "Expected"),
                                   *(Column(stage, STAGES[stage][0]) for stage in OPEN_STAGES),
                                   Column("all", "All")], shown, empty)


EMPTY = {"pipeline": "No open opportunity here.", "noowner": "Every open opportunity has an owner.",
         "leakage": "Nothing has leaked.", "renewals": "No renewal has been noticed.",
         "dormant": "No quiet client has shown interest.", "competitors": "No competitor has been mentioned.",
         "closed": "Nothing has been recorded as won or lost.", "forecast": "No open opportunity to count."}


def table(view: str, rows: list, reader: Reader) -> Table:
    build = {"competitors": _competitors, "forecast": _forecast}.get(view, _list)
    return build(reader, rows, f"{EMPTY[view]} This covers email only.")
