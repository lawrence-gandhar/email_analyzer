"""The tables of the delivery pages. Counted facts and what the AI read are labelled apart."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Choice, Column, Stacked, Table

from app.delivery.facts import Gap, Item, Report, Wait
from app.promptspec import ESCALATIONS
from app.replies import took

VIEWS = (("unanswered", "Unanswered"), ("delayed", "Delayed"), ("repeated", "Repeated follow-ups"),
         ("promises", "Promises"), ("asks", "Escalations and questions"), ("gaps", "Expectation gaps"),
         ("unowned", "No owner"))
ABOUT = {
    "unanswered": "Client mail with no later reply in its conversation after the target time.",
    "delayed": "Replies that took longer than the target time.",
    "repeated": "Conversations where the client wrote twice or more before you answered.",
    "promises": "Promises read from sent mail. A reply is not proof, so one closed by a reply stays unconfirmed.",
    "asks": "Came back means the client escalated again in the same conversation after our reply.",
    "gaps": "What the AI read as the client's expectation, beside what was promised in the same conversation.",
    "unowned": "Waiting for more than 2 days with nobody named as looking after it.",
}
STATES = {"overdue": ("Overdue", "danger"), "awaiting": ("Awaiting", "neutral"), "fulfilled": ("Fulfilled", "success"),
          "unconfirmed": ("Unconfirmed", "warning"), "lapsed": ("Lapsed", "danger"),
          "came back": ("Came back", "danger"), "waiting": ("Waiting", "neutral"),
          "replied": ("Replied, not confirmed", "warning"), "done": ("Done", "success")}
LEVELS = {"High": "danger", "Medium": "warning", "Low": "success"}
KINDS = {"escalation": "Escalation", "question": "Question", "promise": "Promise", "opportunity": "Opportunity"}


@dataclass(frozen=True)
class Reader:
    """Who is looking: which mailbox names to show, where an email opens, and whether they may act."""

    names: dict[str, str]
    email_base: str
    staff: dict[str, str] | None = None  # who can be named owner; None for someone who may only read


def _open(reader: Reader, result_id: str, label: str = "Open the email") -> list[Action]:
    return [Action(label, "la-envelope-open", href=f"{reader.email_base}/{result_id}")] if result_id else []


def _client(reader: Reader, row) -> Stacked:
    return Stacked(row.client, reader.names.get(row.mailbox_id, ""))


def _badge(state: str) -> Badge:
    return Badge(*STATES[state])


def _what(item: Item) -> Stacked:
    return Stacked(ESCALATIONS.get(item.subtype) or item.note or KINDS[item.kind], f"“{item.quote}”")


def waits(reader: Reader, rows: list[Wait], empty: str) -> Table:
    shown = [{"client": _client(reader, w),
              "email": Stacked(w.subject or ("(no subject)" if w.result_id else "Not analyzed"), when(w.since)),
              "waited": Stacked(took(w.waited), "" if w.answered else "still unanswered"),
              "messages": f"{w.messages} message{'s' if w.messages != 1 else ''}",
              "actions": Actions(_open(reader, w.result_id))} for w in rows]
    return Table("delivery", [Column("client", "Client"), Column("email", "Their email"), Column("waited", "Waited"),
                              Column("messages", "Sent"), Column("actions", "")], shown, empty)


def promises(reader: Reader, rows: list[Item], empty: str) -> Table:
    shown = []
    for item in rows:
        actions = _open(reader, item.result_id)
        if reader.staff is not None and item.state == "unconfirmed":
            actions.append(Action("Mark fulfilled", "la-check-double",
                                  post=f"/loops/{item.loop_id}/done?view=delivery", target="body"))
        shown.append({"client": _client(reader, item), "what": _what(item), "due": item.due or "No date",
                      "state": _badge(item.state), "owner": item.owner or "Nobody", "actions": Actions(actions)})
    return Table("delivery", [Column("client", "Client"), Column("what", "Promise"), Column("due", "Due"),
                              Column("state", "State"), Column("owner", "Owner"), Column("actions", "")], shown, empty)


def asks(reader: Reader, rows: list[Item], empty: str) -> Table:
    shown = [{"client": _client(reader, item), "what": _what(item), "asked": when(item.opened_at),
              "state": _badge(item.state), "owner": item.owner or "Nobody",
              "actions": Actions(_open(reader, item.result_id))} for item in rows]
    return Table("delivery", [Column("client", "Client"), Column("what", "What they raised"), Column("asked", "When"),
                              Column("state", "State"), Column("owner", "Owner"), Column("actions", "")], shown, empty)


def gaps(reader: Reader, rows: list[Gap], empty: str) -> Table:
    shown = [{"client": _client(reader, gap), "expected": Stacked(f"“{gap.expected}”", when(gap.date)),
              "promised": Stacked(f"“{gap.promised}”", f"Due {gap.due}" if gap.due else "No date")
              if gap.promised else "Nothing promised",
              "state": _badge(gap.state) if gap.state else "—",
              "level": Badge(gap.level, LEVELS[gap.level]) if gap.level else "Not due yet",
              "actions": Actions(_open(reader, gap.expected_result, "Open their email")
                                 + _open(reader, gap.promised_result, "Open our promise"))} for gap in rows]
    return Table("delivery", [Column("client", "Client"), Column("expected", "They expected"),
                              Column("promised", "We promised"), Column("state", "State"), Column("level", "Gap"),
                              Column("actions", "")], shown, empty)


def unowned(reader: Reader, rows: list[Item], empty: str) -> Table:
    def owner(item: Item):
        if reader.staff is None:
            return "Nobody"
        return Choice("owner", f"/loops/{item.loop_id}/assign?view=delivery",
                      [("", "Nobody"), *sorted(reader.staff.items(), key=lambda pair: pair[1])], "",
                      f"Owner of this item from {item.client}")

    shown = [{"client": _client(reader, item), "what": _what(item), "since": when(item.opened_at),
              "owner": owner(item), "actions": Actions(_open(reader, item.result_id))} for item in rows]
    return Table("delivery", [Column("client", "Client"), Column("what", "What is waiting"), Column("since", "Since"),
                              Column("owner", "Owner"), Column("actions", "")], shown, empty)


TABLES = {"unanswered": (waits, "Nothing is waiting longer than the target."),
          "delayed": (waits, "No reply took longer than the target."),
          "repeated": (waits, "No client had to write twice."),
          "promises": (promises, "No promise has been read from sent mail."),
          "asks": (asks, "No escalation or question has been found."),
          "gaps": (gaps, "No expectation has been noticed."),
          "unowned": (unowned, "Everything waiting has an owner, or is not 2 days old.")}


def table(view: str, report: Report, rows: list, reader: Reader) -> Table:
    build, empty = TABLES[view]
    return build(reader, rows, f"{empty} This covers email from the last 90 days only.")
