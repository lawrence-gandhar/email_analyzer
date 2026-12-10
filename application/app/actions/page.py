"""The table of next best actions: what is happening, why it matters, what to do, who, by when and what for."""

from datetime import date

from service_kit.web import when
from ui_kit import Action as Button, Actions, Badge, Choice, Column, Stacked, Table

from app.actions.models import CLEARED, DISMISSED, DONE, OPEN, Action
from app.actions.rules import BY_KEY

STATUSES = {DONE: ("Done", "success"), DISMISSED: ("Dismissed", "neutral"), CLEARED: ("No longer needed", "neutral")}


def unique(rows: list[Action]) -> list[Action]:
    """One for each client and rule, where several mailboxes hold the same."""
    found: dict[tuple, Action] = {}
    for row in rows:
        found.setdefault((row.client, row.rule, row.status), row)
    return list(found.values())


def ordered(rows: list[Action], view: str) -> list[Action]:
    """Open ones by what is due first, closed ones by what was closed last."""
    if view == "closed":
        return sorted((r for r in rows if r.status != OPEN), key=lambda r: r.closed_at, reverse=True)
    return sorted((r for r in rows if r.status == OPEN), key=lambda r: (r.due, r.client))


def due(row: Action, today: date) -> Stacked | Badge:
    if row.status != OPEN:
        return Stacked(STATUSES[row.status][0], " · ".join(part for part in (when(row.closed_at), row.closed_by) if part))
    return Badge(f"Overdue since {row.due}", "danger") if row.due < today.isoformat() else Stacked(row.due)


def owner(row: Action, path: str, staff: dict[str, str]) -> Choice:
    options = [("", "Nobody"), *sorted(staff.items(), key=lambda item: item[1])]
    if row.owner and row.owner not in staff:
        options.append((row.owner, row.owner))  # since disabled: still who was named
    return Choice("owner", f"{path}/{row.uuid}/assign", options, row.owner, f"Owner of this action for {row.client}")


def buttons(row: Action, path: str, email_base: str, can_act: bool) -> Actions:
    items = [Button("Open the email", "la-envelope-open", href=f"{email_base}/{row.quotes[0].result_id}")] \
        if row.quotes else []
    if can_act and row.status == OPEN:
        items += [Button("Done", "la-check", post=f"{path}/{row.uuid}/done", target="body"),
                  Button("Dismiss", "la-times", post=f"{path}/{row.uuid}/dismiss", target="body",
                         confirm="Dismiss this action? It returns only if something new calls for it.")]
    return Actions(items)


def proof(row: Action) -> Stacked:
    quotes = row.quotes
    more = f" and {len(quotes) - 1} more" if len(quotes) > 1 else ""
    return Stacked(f"“{quotes[0].quote}”" if quotes else "", f"{when(quotes[0].date)}{more}" if quotes else "")


def table(rows: list[Action], path: str, email_base: str, names: dict[str, str], staff: dict[str, str] | None,
          today: date, empty: str) -> Table:
    """`staff` is given to somebody who may change these; without it they are read only."""
    shown = []
    for row in rows:
        rule = BY_KEY.get(row.rule)
        if rule is None:
            continue  # raised by a rule that has since been removed
        shown.append({
            "client": Stacked(row.client, names.get(row.mailbox_id, "")),
            "do": Stacked(rule.action, f"For: {rule.outcome}"),
            "happening": Stacked(row.reason, rule.why),
            "evidence": proof(row),
            "owner": owner(row, path, staff) if staff is not None and row.status == OPEN else row.owner or "Nobody",
            "due": due(row, today),
            "actions": buttons(row, path, email_base, staff is not None)})
    return Table("actions", [Column("client", "Client"), Column("do", "What to do"),
                             Column("happening", "What is happening, and why it matters"),
                             Column("evidence", "Evidence"), Column("owner", "Who"), Column("due", "By when"),
                             Column("actions", "")], shown, empty)
