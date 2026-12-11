"""Staff add, edit, test and switch off their own mailboxes."""

import asyncio
import re
from collections.abc import Callable, Sequence

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id, now
from service_kit.crypto import Sealed, SecretCipher
from service_kit.permissions import Actor

from app.mail_providers.base import Connection, MailProvider, ProviderError, build_provider
from app.mailboxes.hosts import Resolver, check_host
from app.mailboxes.models import Mailbox
from app.mailboxes.repository import MailboxRepository
from app.runstate import QUEUED

SECURITY = ("ssl", "starttls", "none")
LOCAL = "local"  # no server: the companion app sends the mail
PROTOCOLS = ("imap", "pop3", LOCAL)
HOSTNAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
CONNECTION_WORKS = "Connection works."
ADDRESS = re.compile(r"[^@\s]+@[^@\s]+")
ProviderFactory = Callable[[str, Connection], MailProvider]


def _staff(actor: Actor) -> str:
    if not actor.staff or actor.is_admin:
        raise PermissionError("Only Staff use mailboxes")
    return actor.name


class MailboxService:
    def __init__(self, repository: MailboxRepository, cipher: SecretCipher, audit: AuditService, *,
                 resolve: Resolver, provider_factory: ProviderFactory = build_provider,
                 allowed_hosts: Sequence[str] = ()) -> None:
        self._repository, self._cipher, self._audit = repository, cipher, audit
        self._provider, self._resolve, self._allowed = provider_factory, resolve, allowed_hosts

    async def list_for_staff(self, actor: Actor) -> list[Mailbox]:
        return await self._repository.all_owned(_staff(actor))

    async def list_visible(self, actor: Actor) -> list[Mailbox]:
        """For reading across mailboxes: their own, and for Management everyone's that is not private."""
        own = await self.list_for_staff(actor)
        if actor.role != "management":
            return own
        return own + await self._repository.others_not_private(_staff(actor))

    async def left_out(self, actor: Actor) -> int:
        """How many private mailboxes of other people a cross-mailbox figure does not include."""
        if actor.role != "management":
            return 0
        return len(await self._repository.others_private(_staff(actor)))

    async def set_private(self, actor: Actor, mailbox_id: str, private: bool) -> None:
        """Only the owner: anyone else gets the same LookupError as for a mailbox that does not exist."""
        row = await self.get_for_staff(actor, mailbox_id)
        await self._repository.change(Mailbox, mailbox_id, private=private)
        await self._audit.record(actor.name, "mailbox.made_private" if private else "mailbox.made_visible",
                                 row.name, "success")

    async def get_for_staff(self, actor: Actor, mailbox_id: str) -> Mailbox:
        row = await self._repository.owned(_staff(actor), mailbox_id)
        if row is None:
            raise LookupError(mailbox_id)
        return row

    async def open_secret(self, row: Mailbox) -> str:
        """Only for connecting: the pipeline and the connection test."""
        return self._cipher.decrypt(Sealed(row.secret_token, row.secret_key_id), context=row.uuid)

    async def connection_for(self, row: Mailbox) -> Connection:
        secret = "" if row.provider_kind == LOCAL else await self.open_secret(row)
        return Connection(row.host, row.port, row.security, row.username, secret)

    async def add(self, actor: Actor, *, name: str, host: str, port: int, security: str, username: str,
                  secret: str, interval_minutes: int = 15, provider_kind: str = "imap",
                  track_loops: bool = True) -> Mailbox:
        owner = _staff(actor)
        values = await self._validated(name, host, port, security, username, secret, interval_minutes, provider_kind,
                                       need_secret=True)
        await self._check_connection(provider_kind, Connection(values["host"], values["port"], values["security"],
                                                               values["username"], secret))
        row = Mailbox(uuid=new_id(), owner_username=owner, track_loops=track_loops, **values)
        if provider_kind == LOCAL:
            row.secret_token, row.secret_key_id = "", ""
        else:
            sealed = self._cipher.encrypt(secret, context=row.uuid)
            row.secret_token, row.secret_key_id = sealed.token, sealed.key_id
        await self._repository.add(row)
        await self._audit.record(actor.name, "mailbox.added", row.name, "success", {"host": row.host})
        return row

    async def update(self, actor: Actor, mailbox_id: str, *, name: str, host: str, port: int, security: str,
                     username: str, secret: str = "", interval_minutes: int = 15,
                     provider_kind: str = "imap", track_loops: bool | None = None) -> Mailbox:
        """An empty secret keeps the stored one. The connection is tested before anything changes."""
        row = await self.get_for_staff(actor, mailbox_id)
        values = await self._validated(name, host, port, security, username, secret, interval_minutes, provider_kind,
                                       need_secret=row.provider_kind == LOCAL)  # it has no password to keep
        effective = "" if provider_kind == LOCAL else secret or await self.open_secret(row)
        await self._check_connection(provider_kind, Connection(values["host"], values["port"], values["security"],
                                                               values["username"], effective))
        if track_loops is not None:
            values["track_loops"] = track_loops
        if (values["host"], values["username"], provider_kind) != (row.host, row.username, row.provider_kind):
            values["ledger_state"] = "{}"  # another maildrop: its folders are numbered afresh
        if provider_kind == LOCAL:
            values |= {"secret_token": "", "secret_key_id": ""}
        elif secret:
            sealed = self._cipher.encrypt(secret, context=row.uuid)
            values |= {"secret_token": sealed.token, "secret_key_id": sealed.key_id}
        await self._repository.change(Mailbox, row.uuid, **values)
        await self._audit.record(actor.name, "mailbox.updated", values["name"], "success", {"host": values["host"]})
        return await self.get_for_staff(actor, mailbox_id)

    async def set_active(self, actor: Actor, mailbox_id: str, active: bool) -> None:
        row = await self.get_for_staff(actor, mailbox_id)
        await self._repository.change(Mailbox, row.uuid, is_active=active)
        await self._audit.record(actor.name, "mailbox.enabled" if active else "mailbox.disabled", row.name, "success")

    async def mark_queued(self, row: Mailbox, run_id: str = "") -> None:
        """Shown at once, so the page can say a run is on its way before the worker picks it up."""
        await self._repository.change(Mailbox, row.uuid, last_status=QUEUED, last_run_at=now(),
                                       **({"last_run_id": run_id} if run_id else {}))

    async def test(self, actor: Actor, mailbox_id: str) -> None:
        """Try the saved connection and record the outcome on the mailbox."""
        row = await self.get_for_staff(actor, mailbox_id)
        try:
            await self._check_connection(row.provider_kind, await self.connection_for(row))
        except Rejected as refusal:
            await self._repository.change(Mailbox, row.uuid, last_status=refusal.errors["connection"])
            raise
        await self._repository.change(Mailbox, row.uuid, last_status=CONNECTION_WORKS)

    async def _check_connection(self, kind: str, connection: Connection) -> None:
        if kind == LOCAL:
            return  # nothing to connect to
        try:
            await asyncio.to_thread(self._provider(kind, connection).test_connection)
        except ProviderError as error:
            raise Rejected("connection_failed", {"connection": str(error)}) from None

    async def _validated(self, name: str, host: str, port: int, security: str, username: str, secret: str,
                         interval_minutes: int, provider_kind: str, *, need_secret: bool) -> dict:
        name, host, username = name.strip(), host.strip(), username.strip()
        errors: dict[str, str] = {}
        if provider_kind not in PROTOCOLS:
            errors["provider_kind"] = "Choose IMAP, POP3 or Local."
        if not name or len(name) > 100:
            errors["name"] = "Enter a name of up to 100 characters."
        if provider_kind == LOCAL:
            if len(username) > 254 or not ADDRESS.fullmatch(username):
                errors["username"] = "Enter your email address, for example me@company.com."
            if errors:
                raise Rejected("invalid", errors)
            return dict(name=name, host="", port=0, security="none", username=username, interval_minutes=15,
                        provider_kind=LOCAL)
        if not host or not HOSTNAME.fullmatch(host):
            errors["host"] = "Enter the mail server's host name, for example mail.example.com."
        if not isinstance(port, int) or not 1 <= port <= 65535:
            errors["port"] = "Enter a port from 1 to 65535."
        if security not in SECURITY:
            errors["security"] = "Choose SSL, STARTTLS or none."
        if not username or len(username) > 254:
            errors["username"] = "Enter the mailbox username."
        if (need_secret and not secret) or len(secret) > 1000:
            errors["secret"] = "Enter the mailbox password."
        if not isinstance(interval_minutes, int) or not 1 <= interval_minutes <= 1440:
            errors["interval_minutes"] = "Enter a number of minutes from 1 to 1440."
        if "host" not in errors and (reason := await check_host(host, port if "port" not in errors else 993,
                                                                 self._allowed, self._resolve)):
            errors["host"] = reason
        if errors:
            raise Rejected("invalid", errors)
        return dict(name=name, host=host, port=port, security=security, username=username,
                    interval_minutes=interval_minutes, provider_kind=provider_kind)
