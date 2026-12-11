"""The dashboards as tiles, charts and short tables. Counting is done elsewhere; this only picks and orders."""

from datetime import date, datetime, timedelta

from service_kit.web import when
from ui_kit import (Action, Actions, Bubble, ChartPoint, Column, ColumnChart, DonutChart, Dot, Flow, FlowChart, HealthMap,
                    Mark, MomentumChart, Runway, Slice, Stacked, Table, Tile, ViewTab)

from app.dashboards.facts import ESCALATION, GAP, LATE, REPEATED, UNANSWERED, UNOWNED, Item, Overview

VIEWS = (("leadership", "Overview"), ("business", "Pipeline"), ("delivery", "Delivery"))
VIEW_TABS = {"leadership": ("What is waiting", "la-th-large"), "business": ("Opportunities", "la-chart-line"),
             "delivery": ("Promises and clients", "la-truck")}
# The figures the line under a headline names, when they are not zero.
SUMMED = {"Open loops": ("open loop", "open loops"), "Escalations": ("escalation", "escalations"),
          "Open escalations": ("open escalation", "open escalations"),
          "Clients gone quiet": ("client gone quiet", "clients gone quiet"),
          "Pending replies": ("pending reply", "pending replies"), "Late promises": ("late promise", "late promises"),
          "Actions due": ("action due", "actions due"), "At risk": ("client at risk", "clients at risk"),
          "Need attention": ("client needing attention", "clients needing attention"),
          "Open opportunities": ("open opportunity", "open opportunities"),
          "New opportunities, 30 days": ("new opportunity", "new opportunities"),
          "Left without follow-up": ("opportunity left without follow-up",
                                     "opportunities left without follow-up")}
SHOWN = 10
NEW = timedelta(days=30)
SALES = {"upsell": "Upsell", "cross_sell": "Cross-sell", "renewal": "Renewal"}
BANDS = (("Healthy", "success"), ("Needs attention", "warning"), ("At risk", "danger"))
KINDS = (("upsell", "Upsell", "series-1"), ("cross_sell", "Cross-sell", "series-2"),
         ("renewal", "Renewal", "series-3"), ("", "Not stated", "series-4"))
STAGE_NAMES = {"identified": "Identified", "followed_up": "Followed up", "proposal_sent": "Proposal sent"}
OUTCOMES = {"won": "Won", "lost": "Lost"}
MAP_SHOWN, RUNWAY_SHOWN = 30, 15


def _count(label: str, found: int, icon: str, tone: str = "neutral") -> Tile:
    return Tile(label, str(found), icon, tone if found else "neutral")


def staff_tiles(overview: Overview, now: datetime) -> list[Tile]:
    """What is added to the Staff dashboard beside the three it had."""
    today = now.date().isoformat()
    return [
        _count("Pending replies", len(overview.of(UNANSWERED)), "la-reply", "warning"),
        _count("Late promises", len(overview.of(LATE)), "la-clock", "danger"),
        _count("Actions due", sum(bool(t.due) and t.due <= today for t in overview.todos), "la-bolt", "warning"),
        _count("Appreciation, last 30 days", sum(p.at > now - NEW for p in overview.praise), "la-thumbs-up", "success")]


def view_tabs(chosen: str, path: str) -> list[ViewTab]:
    """The first view is the page itself, without a query."""
    return [ViewTab(name, *VIEW_TABS[key], path if key == VIEWS[0][0] else f"{path}?view={key}", key == chosen)
            for key, name in VIEWS]


def summed_up(lead: str, tiles: list[Tile]) -> str:
    """One line naming the figures that are not zero, after a few words saying what they are."""
    parts = [f"{tile.value} {SUMMED[tile.label][tile.value != '1']}" for tile in tiles
             if tile.label in SUMMED and tile.value != "0"]
    if not parts:
        return "Nothing is waiting for you."
    named = " and ".join(([", ".join(parts[:-1])] if len(parts) > 1 else []) + parts[-1:])
    return f"{lead}: {named}."


def _open(base: str, result_id: str) -> Actions:
    return Actions([Action("Open the email", "la-envelope-open", href=f"{base}/{result_id}")] if result_id else [])


def _table(ident: str, headings: tuple[str, ...], rows: list[dict], empty: str) -> Table:
    keys = ["client", "what", "since", "actions"][:len(headings)]
    return Table(ident, [Column(key, heading) for key, heading in zip(keys, headings)], rows[:SHOWN], empty)


def _items(ident: str, items: list[Item], empty: str, base: str) -> dict:
    rows = [{"client": item.client, "what": item.text, "since": when(item.at), "actions": _open(base, item.result_id)}
            for item in sorted(items, key=lambda item: item.at)]
    more = f" The {SHOWN} oldest of {len(rows)}." if len(rows) > SHOWN else ""
    return {"table": _table(ident, ("Client", "What", "Since", ""), rows, empty), "more": more}


def _chart(title: str, points: list[tuple[str, float | None]], top: float, written, empty: str) -> ColumnChart:
    named = [ChartPoint(f"{date.fromisoformat(month + '-01'):%b %Y}", float(value), written(value))
             for month, value in points if value is not None]
    return ColumnChart(title, named, top, written(top), written(top / 2), written(0), empty, height=300)


def _clients(overview: Overview) -> dict:
    risky = [c for c in overview.clients if c.band == "At risk" or c.fall or c.quiet]
    rows = [{"client": c.name,
             "what": Stacked(c.band or "Not enough mail to score",
                             " · ".join(part for part in (f"feeling fell {c.fall}" if c.fall else "",
                                                          "gone quiet" if c.quiet else "") if part)),
             "since": "—" if c.score is None else str(c.score)}
            for c in sorted(risky, key=lambda c: (c.score is None, c.score or 0, c.name))]
    return {"title": "Clients to watch", "about": "At risk, feeling less happy or gone quiet", "more": "",
            "table": _table("watch", ("Client", "How they stand", "Health"), rows, "No client needs watching.")}


def _kind(sale_type: str) -> tuple[str, str]:
    return next(((name, tone) for key, name, tone in KINDS if key == sale_type), (KINDS[-1][1], KINDS[-1][2]))


def _flow(overview: Overview) -> FlowChart:
    ways: dict[tuple, int] = {}
    for o in overview.opportunities:
        name, tone = _kind(o.sale_type)
        path = (name, STAGE_NAMES.get(o.stage, "Closed"), OUTCOMES.get(o.stage, "Still open"))
        ways[path, tone] = ways.get((path, tone), 0) + 1
    return FlowChart("Opportunity flow", ("Kind of sale", "Where it is", "Outcome"),
                     (tuple(name for _, name, _ in KINDS), (*STAGE_NAMES.values(), "Closed"),
                      ("Won", "Still open", "Lost")),
                     [Flow(path, count, tone) for (path, tone), count in ways.items()],
                     "No opportunity has been identified yet.")


def _momentum(overview: Overview, now: datetime) -> MomentumChart:
    bubbles = [Bubble(STAGE_NAMES[o.stage], max((now - (o.last_seen or o.first_seen)).days, 0), o.client,
                      _kind(o.sale_type)[1]) for o in overview.opportunities if o.stage in STAGE_NAMES]
    return MomentumChart("Momentum", tuple(STAGE_NAMES.values()), sorted(bubbles, key=lambda b: b.days),
                         overview.quiet_after)


def _health_map(overview: Overview) -> HealthMap:
    scored = sorted((c for c in overview.clients if c.score is not None), key=lambda c: (c.score, c.name))
    waiting: dict[str, int] = {}
    for thing in (*overview.items, *overview.todos):
        waiting[thing.client] = waiting.get(thing.client, 0) + 1
    tones = dict(BANDS)
    left = len(overview.clients) - len(scored)
    note = " ".join(part for part in (
        f"Showing the {MAP_SHOWN} lowest of {len(scored)}." if len(scored) > MAP_SHOWN else "",
        f"{left} without a score {'is' if left == 1 else 'are'} not drawn." if left else "") if part)
    return HealthMap("Client health map", [Dot(c.name, c.score, tones.get(c.band, "neutral"), waiting.get(c.name, 0))
                                           for c in scored[:MAP_SHOWN]], note=note)


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _runway(overview: Overview, now: datetime) -> Runway:
    today = now.date()
    marks = [Mark(m.client, (day - today).days, m.state, m.what) for m in overview.milestones
             if (day := _day(m.due))]
    marks.sort(key=lambda m: (m.state != "overdue", m.offset, m.row))
    clients = list(dict.fromkeys(m.row for m in marks))
    note = f"Showing {RUNWAY_SHOWN} of {len(clients)} clients, late ones first." if len(clients) > RUNWAY_SHOWN else ""
    shown = set(clients[:RUNWAY_SHOWN])
    ticks = [(offset, "Today" if not offset else f"{today + timedelta(days=offset):%d %b}")
             for offset in range(-14, 43, 7)]
    return Runway("Delivery timeline", [m for m in marks if m.row in shown], ticks,
                  "No promise or action has a date.", note=note)


def _leadership(overview: Overview, now: datetime, base: str) -> dict:
    bands = {band: sum(c.band == band for c in overview.clients)
             for band in ("Healthy", "Needs attention", "At risk")}
    new = [o for o in overview.opportunities if o.open and o.first_seen > now - NEW]
    missed = [o for o in overview.opportunities
              if o.leak or (o.stage == "lost" and o.closed_at and o.closed_at > now - NEW)]
    traffic_top = max((count for _, count in overview.traffic), default=0) or 1
    traffic_top += traffic_top % 2  # so the middle label is a whole number
    return {
        "tiles": [_count("Healthy clients", bands["Healthy"], "la-smile", "success"),
                  _count("Need attention", bands["Needs attention"], "la-meh", "warning"),
                  _count("At risk", bands["At risk"], "la-frown", "danger"),
                  _count("New opportunities, 30 days", len(new), "la-lightbulb", "success"),
                  _count("Missed opportunities", len(missed), "la-hourglass-end", "warning"),
                  _count("Open opportunities", sum(o.open for o in overview.opportunities), "la-funnel-dollar"),
                  _count("Open escalations", len(overview.of(ESCALATION)), "la-exclamation-triangle", "danger")],
        "charts": [_chart("Client feeling by month", [(m, None if v is None else (v + 1) * 50)
                                                      for m, v in overview.feeling],
                          100, lambda v: f"{v:.0f}", "No analyzed email in these months."),
                   _chart("Messages by month", [(m, count or None) for m, count in overview.traffic], traffic_top,
                          lambda v: f"{v:,.0f}", "No mail in these months.")],
        "note": "Feeling runs from 0 (very negative) to 100 (very positive). No money amounts are estimated.",
        "ring": DonutChart("Client health", [Slice(band, bands[band], tone) for band, tone in BANDS], "clients",
                           "No client has a health score yet."),
        "panels": [],
        "tables": [_clients(overview),
                   {"title": "Open escalations", "about": "The oldest first",
                    **_items("escalations", overview.of(ESCALATION), "No escalation is open.", base)}],
        "links": [("/insights/clients", "Client insights"), ("/insights/opportunities", "Opportunity insights")]}


def _business(overview: Overview, now: datetime, base: str) -> dict:
    open_ones = [o for o in overview.opportunities if o.open]
    new = [o for o in open_ones if o.first_seen > now - NEW]
    soon = (now + timedelta(days=90)).date().isoformat()
    rows = [{"client": o.client,
             "what": Stacked(o.service or "Unnamed service",
                             " · ".join(part for part in (SALES.get(o.sale_type, ""), o.leak,
                                                          "" if o.owner else "no owner") if part)),
             "since": when(o.first_seen), "actions": _open(base, o.result_id)}
            for o in sorted(open_ones, key=lambda o: (not o.leak, bool(o.owner), o.first_seen))]
    return {
        "tiles": [_count("New opportunities, 30 days", len(new), "la-lightbulb", "success"),
                  _count("Upsell and cross-sell", sum(o.sale_type in ("upsell", "cross_sell") for o in open_ones),
                         "la-level-up-alt"),
                  _count("Dormant clients", sum(c.quiet for c in overview.clients), "la-user-clock", "warning"),
                  _count("Proposals pending", sum(o.stage == "proposal_sent" for o in open_ones), "la-file-signature"),
                  _count("Left without follow-up", sum(bool(o.leak) for o in open_ones), "la-hourglass-end", "warning"),
                  _count("Renewals in 90 days",
                         sum(o.sale_type == "renewal" and o.expected <= soon for o in open_ones), "la-sync"),
                  _count("Without an owner", sum(not o.owner for o in open_ones), "la-user-slash", "warning")],
        "charts": [], "note": "A renewal with no date named counts as coming up.",
        "panels": [_flow(overview), _momentum(overview, now)],
        "tables": [{"title": "Open opportunities", "more": "",
                    "table": _table("opps", ("Client", "Opportunity", "First seen", ""), rows,
                                    "No opportunity is open.")}],
        "links": [("/insights/opportunities", "Opportunity insights")]}


def _delivery(overview: Overview, now: datetime, base: str) -> dict:
    sections = (("late", "Late promises", LATE, "No promise is late."),
                ("replies", "Pending replies", UNANSWERED, "Nobody is waiting for a reply."),
                ("escalations", "Open escalations", ESCALATION, "No escalation is open."),
                ("gaps", "Expectations we are not meeting", GAP, "No high gap."))
    return {
        "tiles": [_count("Late promises", len(overview.of(LATE)), "la-clock", "danger"),
                  _count("Open escalations", len(overview.of(ESCALATION)), "la-exclamation-triangle", "danger"),
                  _count("Repeated follow-ups", len(overview.of(REPEATED)), "la-redo", "warning"),
                  _count("Pending replies", len(overview.of(UNANSWERED)), "la-reply", "warning"),
                  _count("High expectation gaps", len(overview.of(GAP)), "la-not-equal", "warning"),
                  _count("Without an owner", len(overview.of(UNOWNED)), "la-user-slash", "warning")],
        "charts": [], "note": "Mail is not linked to projects, so nothing here is split by project.",
        "panels": [_health_map(overview), _runway(overview, now)],
        "tables": [{"title": title, **_items(ident, overview.of(kind), empty, base)}
                   for ident, title, kind, empty in sections],
        "links": [("/insights/delivery", "Delivery insights")]}


BUILDERS = {"leadership": _leadership, "business": _business, "delivery": _delivery}


def dashboard_of(view: str, overview: Overview, now: datetime, base: str) -> dict:
    return BUILDERS[view](overview, now, base)
