"""The report as tiles, charts, bar lists and tables."""

from collections.abc import Callable, Sequence
from decimal import Decimal

from ui_kit import Action, Actions, ChartPoint, Column, ColumnChart, DonutChart, Slice, Table, Tile

from app.analytics.service import Report, Totals, grouped, mix, tokens_by_task
from app.money import money
from app.promptspec import TITLES
from app.sentiment import TONES

RANGES = (("7", "7 days"), ("30", "30 days"), ("90", "90 days"), ("all", "All time"))


def days_of(choice: str) -> tuple[str, int | None]:
    """The chosen range as written in the address, and as a number of days (None for all time)."""
    choice = choice if choice in dict(RANGES) else "30"
    return choice, None if choice == "all" else int(choice)


def tiles(found: Totals) -> list[Tile]:
    failed = f" ({found.failed:,} failed)" if found.failed else ""
    return [
        Tile("Emails processed", f"{found.emails:,}", "la-envelope"),
        Tile("Analyses run" + failed, f"{found.analyses:,}", "la-redo", "danger" if found.failed else "neutral"),
        Tile("Input tokens", f"{found.input_tokens:,}", "la-sign-in-alt"),
        Tile("Output tokens", f"{found.output_tokens:,}", "la-sign-out-alt"),
        Tile("Total spend", money(found.cost), "la-coins"),
        Tile("Spend per email", money(found.per_email) if found.per_email is not None else "—", "la-calculator"),
    ]


def notes(found: Totals) -> list[str]:
    """Why a total may be lower than what was really spent."""
    out = []
    if found.without_tokens:
        out.append(f"{found.without_tokens:,} analyses have no recorded tokens (stored before tokens were recorded, "
                   "or not reported by the gateway), so tokens and spend are higher than shown.")
    if found.without_cost:
        out.append(f"{found.without_cost:,} analyses ran with no price set, so spend is higher than shown. "
                   "Set the prices on Settings; they apply to analyses from then on.")
    return out


def nice(peak: float, floor: float) -> float:
    """The next round number from 1, 2, 4 or 10 at or above `peak`, so half of it is round too."""
    step = floor
    while True:
        for factor in (1, 2, 4):
            if factor * step >= peak:
                return factor * step
        step *= 10


def chart(title: str, report: Report, value: Callable, written: Callable[[float], str], floor: float,
          empty: str) -> ColumnChart:
    points = [ChartPoint(f"{bucket.start:%b %Y}" if bucket.monthly else f"{bucket.start:%d %b}",
                         float(value(bucket)), written(value(bucket))) for bucket in report.buckets]
    top = nice(max((point.value for point in points), default=0), floor)
    return ColumnChart(title, points, top, written(top), written(top / 2), written(0), empty, style="area", height=300)


def _dollars(value) -> str:
    return money(Decimal(str(value)).quantize(Decimal("0.00000001")))


def charts(report: Report) -> list[ColumnChart]:
    monthly = bool(report.buckets) and report.buckets[0].monthly
    each = "month" if monthly else "day"
    return [
        chart(f"Spend per {each}", report, lambda b: b.spend, _dollars, 0.0001, "No spend recorded in this period."),
        chart(f"Emails processed per {each}", report, lambda b: b.emails, lambda v: f"{v:,.0f}", 2,
              "No emails processed in this period."),
    ]


def sentiment_ring(report: Report) -> DonutChart:
    slices = [Slice(row["label"], row["value"], row.get("tone") or "neutral") for row in mix_bars(report, "sentiment")]
    return DonutChart("Sentiment of processed emails", slices, "emails", "No finished results in this period.")


def task_bars(report: Report) -> list[dict]:
    return [{"label": TITLES[task], "value": count, "shown": f"{count:,}"}
            for task, count in tokens_by_task(report.rows).items()]


def mix_bars(report: Report, name: str) -> list[dict]:
    return [{"label": label.title(), "value": count, "tone": TONES.get(label, "") if name == "sentiment" else ""}
            for label, count in mix(report.rows, name)]


def group_table(ident: str, heading: str, report: Report, key: Callable) -> Table:
    rows = [{"name": name or "Not recorded", "emails": f"{found.emails:,}", "analyses": f"{found.analyses:,}",
             "tokens": f"{found.input_tokens:,} in, {found.output_tokens:,} out", "spend": money(found.cost)}
            for name, found in grouped(report.rows, key)]
    return Table(ident, [Column("name", heading), Column("emails", "Emails"), Column("analyses", "Analyses"),
                         Column("tokens", "Tokens"), Column("spend", "Spend")], rows, "Nothing in this period.")


def staff_table(report: Report, staff: Sequence, choice: str) -> Table:
    """Every Staff account, the biggest spender first, each with a button to its own page."""
    found = dict(grouped(report.rows, lambda row: row.owner))
    order = sorted(staff, key=lambda s: (-found.get(s.username, Totals()).cost,
                                         -found.get(s.username, Totals()).emails, s.username))
    rows = []
    for person in order:
        usage = found.get(person.username, Totals())
        rows.append({"name": person.display_name, "emails": f"{usage.emails:,}", "analyses": f"{usage.analyses:,}",
                     "tokens": f"{usage.input_tokens + usage.output_tokens:,}", "spend": money(usage.cost),
                     "actions": Actions([Action("Usage", "la-chart-bar",
                                                href=f"/staff/{person.uuid}/usage?days={choice}")])})
    for name, usage in found.items():  # what deleted accounts spent: no page left to open
        if name.endswith(" (deleted)"):
            rows.append({"name": name, "emails": f"{usage.emails:,}", "analyses": f"{usage.analyses:,}",
                         "tokens": f"{usage.input_tokens + usage.output_tokens:,}", "spend": money(usage.cost),
                         "actions": Actions([])})
    return Table("staff-spend", [Column("name", "Staff"), Column("emails", "Emails"), Column("analyses", "Analyses"),
                                 Column("tokens", "Tokens"), Column("spend", "Spend"), Column("actions", "")], rows,
                 "No Staff yet.")
