"""The Admin's system prompts and a Staff member's own prompts per mailbox.

In force for a mailbox: its own prompt, else the system prompt, else the text built into the application."""

from collections.abc import Awaitable, Callable

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.permissions import Actor
from sqlalchemy.exc import IntegrityError

from app.promptspec import DEFAULTS, MAX_INSTRUCTIONS, NARRATIVE_TASKS, TASKS, TITLES, Prompt, built_in
from app.prompts.models import SYSTEM, PromptVersion
from app.prompts.repository import PromptRepository

Owned = Callable[[Actor, str], Awaitable[object]]  # the actor's mailbox, or LookupError


def label(row: PromptVersion) -> str:
    return f"{'System' if row.mailbox_id == SYSTEM else 'Mailbox'} v{row.version}"


def clean(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


async def in_force(repository: PromptRepository, mailbox_id: str = SYSTEM) -> dict[str, Prompt]:
    """The prompt each task uses for a mailbox, or for mailboxes in general."""
    latest: dict[tuple[str, str], PromptVersion] = {}
    for row in await repository.for_scope(mailbox_id):
        latest[row.mailbox_id, row.task] = row  # oldest first, so the last one stands
    found = built_in()
    if mailbox_id == SYSTEM:  # narratives have the Admin's prompts only, and no mailbox of their own
        found |= {task: Prompt(task, DEFAULTS[task]) for task in NARRATIVE_TASKS}
    for task in list(found):
        for scope in (SYSTEM, mailbox_id):  # the mailbox's own is looked at last, and wins
            row = latest.get((scope, task))
            if row is not None and row.instructions:
                found[task] = Prompt(task, row.instructions, row.uuid, label(row))
    return found


class PromptService:
    def __init__(self, repository: PromptRepository, audit: AuditService, owned: Owned) -> None:
        self._repository, self._audit, self._owned = repository, audit, owned

    async def mailbox(self, actor: Actor, mailbox_id: str):
        """The actor's own mailbox; LookupError for anyone else's."""
        if not mailbox_id:
            raise LookupError(mailbox_id)  # empty would mean the system prompts
        return await self._owned(actor, mailbox_id)

    async def in_force(self, mailbox_id: str = SYSTEM) -> dict[str, Prompt]:
        return await in_force(self._repository, mailbox_id)

    async def history(self, mailbox_id: str, task: str) -> list[PromptVersion]:
        return await self._repository.versions(mailbox_id, self._task(task, mailbox_id))

    async def save_system(self, actor: Actor, task: str, text: str) -> None:
        self._admin_only(actor)
        await self._save(actor, SYSTEM, task, text)

    async def restore_system(self, actor: Actor, task: str, version_id: str) -> None:
        self._admin_only(actor)
        await self._restore(actor, SYSTEM, task, version_id)

    async def save_own(self, actor: Actor, mailbox_id: str, task: str, text: str) -> None:
        await self.mailbox(actor, mailbox_id)
        await self._save(actor, mailbox_id, task, text)

    async def restore_own(self, actor: Actor, mailbox_id: str, task: str, version_id: str) -> None:
        await self.mailbox(actor, mailbox_id)
        await self._restore(actor, mailbox_id, task, version_id)

    async def reset(self, actor: Actor, mailbox_id: str, task: str) -> None:
        """The mailbox goes back to the system prompt; its own versions stay in the history."""
        await self.mailbox(actor, mailbox_id)
        history = await self.history(mailbox_id, task)
        if history and history[0].instructions:
            await self._add(actor, mailbox_id, task, "", history, "prompt.reset")

    @staticmethod
    def _admin_only(actor: Actor) -> None:
        if not actor.is_admin:
            raise PermissionError("Only the Admin changes system prompts")

    @staticmethod
    def _task(task: str, mailbox_id: str) -> str:
        if task not in (TASKS + NARRATIVE_TASKS if mailbox_id == SYSTEM else TASKS):
            raise LookupError(task)
        return task

    async def _restore(self, actor: Actor, mailbox_id: str, task: str, version_id: str) -> None:
        """An earlier wording saved again as the newest version."""
        history = await self.history(mailbox_id, task)
        old = next((row for row in history if row.uuid == version_id and row.instructions), None)
        if old is None:
            raise LookupError(version_id)
        await self._save(actor, mailbox_id, task, old.instructions)

    async def _save(self, actor: Actor, mailbox_id: str, task: str, text: str) -> None:
        text, history = clean(text), await self.history(mailbox_id, task)
        if not text:
            raise Rejected(errors={"instructions": "Write the instructions."})
        if len(text) > MAX_INSTRUCTIONS:
            raise Rejected(errors={"instructions": f"Use at most {MAX_INSTRUCTIONS:,} characters."})
        if text == (await self.in_force(mailbox_id))[task].instructions:
            raise Rejected(errors={"instructions": "This is already the prompt in use. Change something first."})
        await self._add(actor, mailbox_id, task, text, history, "prompt.saved")

    async def _add(self, actor: Actor, mailbox_id: str, task: str, text: str, history: list[PromptVersion],
                   action: str) -> None:
        number = history[0].version + 1 if history else 1
        try:
            await self._repository.add(PromptVersion(task=task, mailbox_id=mailbox_id, version=number,
                                                     instructions=text, created_by=actor.display_name or actor.name))
        except IntegrityError:
            raise Rejected(errors={"instructions": "Someone else saved at the same moment. Try again."}) from None
        target = f"{TITLES[task]} v{number}"
        await self._audit.record(actor.name, action, target, "success", {"task": task, "version": number})
