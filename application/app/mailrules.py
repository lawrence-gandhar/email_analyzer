"""Who is on which side of an email, and whether it sends a quote. Counted and matched, never guessed by a model.

Shared by the mail ledger and the pipeline."""

import re
from collections.abc import Iterable
from email.utils import parseaddr

# At these, a domain is not a company: each address is its own client, and the domain is never "ours".
FREE_MAIL = frozenset({"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.uk", "yahoo.co.in", "hotmail.com",
                       "hotmail.co.uk", "outlook.com", "live.com", "msn.com", "icloud.com", "me.com", "aol.com",
                       "proton.me", "protonmail.com", "gmx.com", "gmx.net", "mail.com", "zoho.com", "yandex.com",
                       "rediffmail.com"})
_MACHINE = re.compile(r"^(no[-_.]?reply|do[-_.]?not[-_.]?reply|notifications?|mailer-daemon|postmaster|bounces?)\b",
                      re.I)
_QUOTE_FILE = re.compile(r"propos|quot|estimat|\bsow\b|statement of work", re.I)
_DOCUMENT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|odt|ods|odp)$", re.I)


def address_of(value: str) -> str:
    """The bare lower-case address in a header value, or nothing."""
    found = parseaddr(value or "")[1].strip().lower()
    return found if "@" in found else ""


def domain_of(address: str) -> str:
    return address.rpartition("@")[2] if "@" in address else ""


def our_domains(mailbox_username: str, extra: Iterable[str] = ()) -> frozenset[str]:
    """The domains whose people are us: the mailbox's own and the ones the Admin lists."""
    found = {domain_of(mailbox_username.strip().lower()), *(d.strip().lower().lstrip("@") for d in extra)}
    return frozenset(d for d in found if d and d not in FREE_MAIL)


def client_of(address: str) -> str:
    domain = domain_of(address)
    return address if domain in FREE_MAIL else domain


def side(sender: str, recipients: Iterable[str], mailbox_username: str,
         ours: frozenset[str]) -> tuple[str, str] | None:
    """("in", client) or ("out", client); None for mail that never left us or names nobody."""
    me = mailbox_username.strip().lower()

    def is_us(address: str) -> bool:
        return address == me or domain_of(address) in ours

    sender = address_of(sender)
    if not sender:
        return None
    if not is_us(sender):
        return "in", client_of(sender)
    others = [a for a in map(address_of, recipients) if a and not is_us(a)]
    return ("out", client_of(others[0])) if others else None


def is_automated(sender: str, header_says: bool) -> bool:
    """Newsletters, auto-replies and no-reply senders: nobody is waiting for an answer."""
    return header_says or bool(_MACHINE.match(address_of(sender)))


def carries_quote(subject: str, attachment_names: Iterable[str]) -> bool:
    """A document is attached and its name, or the subject, says proposal, quote, estimate or statement of work."""
    documents = [name for name in attachment_names if _DOCUMENT.search(name or "")]
    if not documents:
        return False
    return bool(_QUOTE_FILE.search(subject or "")) or any(_QUOTE_FILE.search(name.replace("_", " ")) for name in documents)
