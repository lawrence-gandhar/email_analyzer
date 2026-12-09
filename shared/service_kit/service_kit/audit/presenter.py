from service_kit.audit.models import AuditEvent
from service_kit.web import when
from ui_kit import Badge, Column, Stacked, Table

SIGN_IN_ACTIONS = {"login": "Logged in", "logout": "Logged out"}
OUTCOMES = {"success": Badge("Succeeded", "success"), "failure": Badge("Failed", "danger"),
            "blocked": Badge("Blocked", "warning")}


def activity_table(events: list[AuditEvent], actions: dict[str, str], table_id: str = "activity") -> Table:
    names = SIGN_IN_ACTIONS | actions
    rows = [{
        "what": Stacked(names.get(e.action, e.action), "" if e.target == "session" else e.target),
        "who": e.actor, "result": OUTCOMES.get(e.outcome, Badge(e.outcome)), "when": when(e.occurred_at),
    } for e in events]
    columns = [Column("what", "Activity"), Column("who", "By"), Column("result", "Result"), Column("when", "When")]
    return Table(table_id, columns, rows, "No activity yet.")
