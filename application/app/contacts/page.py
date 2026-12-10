"""The table of a client's contacts: counted from mail, with the role and influence Staff set."""

from urllib.parse import urlencode

from service_kit.web import when
from ui_kit import Badge, Choice, Column, Stacked, Table

from app.contacts.models import Contact as Said
from app.contacts.pipeline import INFLUENCE, ROLES, Contact

PATH = "/contacts"


def _choice(name: str, contact: Contact, options: dict[str, str], selected: str) -> Choice:
    query = urlencode({"client": contact.client, "address": contact.address})
    return Choice(name, f"{PATH}/set?{query}", [("", "Not set"), *options.items()], selected,
                  f"{name.title()} of {contact.address}")


def _feeling(contact: Contact) -> Stacked:
    if contact.mean_score is None:
        return Stacked("Not known", "no analyzed email")
    return Stacked(f"{contact.mean_score:+.2f}", f"from {contact.scored} email{'s' if contact.scored != 1 else ''}")


def contact_table(found: list[Contact], said: dict[tuple[str, str], Said], closest: dict[str, str],
                  can_set: bool) -> Table:
    """`closest` is who of ours exchanges most mail with each address."""
    rows = []
    for contact in found:
        row = said.get((contact.client, contact.address))
        role, influence = (row.role, row.influence) if row else ("", "")
        wrote = when(contact.last_wrote) if contact.last_wrote else "Never wrote"
        rows.append({
            "who": Stacked(contact.address, f"wrote {contact.wrote}, included in {contact.included}"),
            "role": _choice("role", contact, ROLES, role) if can_set else ROLES.get(role, "Not set"),
            "influence": (_choice("influence", contact, INFLUENCE, influence) if can_set
                          else INFLUENCE.get(influence, "Not set")),
            "last": Badge("Gone quiet", "danger") if contact.silent else wrote,
            "feeling": _feeling(contact),
            "closest": closest.get(contact.address, "—")})
    return Table("contacts", [Column("who", "Contact"), Column("role", "Role"), Column("influence", "Influence"),
                              Column("last", "Last wrote"), Column("feeling", "Feeling"),
                              Column("closest", "Closest colleague")], rows,
                 "No contact recorded yet. Addresses appear after the mailbox's next runs.")
