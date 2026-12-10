from service_kit.repository import Repository

from app.prompts.models import SYSTEM, PromptVersion


class PromptRepository(Repository):
    async def versions(self, mailbox_id: str, task: str) -> list[PromptVersion]:
        """One task's versions in one scope, newest first."""
        return await self.find(PromptVersion, PromptVersion.mailbox_id == mailbox_id, PromptVersion.task == task,
                               order=PromptVersion.version.desc())

    async def for_scope(self, mailbox_id: str) -> list[PromptVersion]:
        """The system's versions and this mailbox's own, oldest first."""
        return await self.find(PromptVersion, PromptVersion.mailbox_id.in_([SYSTEM, mailbox_id]),
                               order=PromptVersion.version.asc())
