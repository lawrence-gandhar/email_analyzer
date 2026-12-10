"""Initial data: the first version of each system prompt. The Admin's login comes from the environment."""

import asyncio
import os

from service_kit.db import create_engine_and_sessions
from service_kit.seed import log_seeding, run_seeders

from app.prompts.models import SYSTEM, PromptVersion
from app.prompts.repository import PromptRepository
from app.promptspec import DEFAULTS, TASKS


async def _seed_prompts(database_url: str) -> None:
    engine, sessions = create_engine_and_sessions(database_url)
    try:
        repository = PromptRepository(sessions)
        for task in TASKS:
            if not await repository.versions(SYSTEM, task):  # never over what is there
                await repository.add(PromptVersion(task=task, mailbox_id=SYSTEM, version=1,
                                                   instructions=DEFAULTS[task], created_by="Seeder"))
    finally:
        await engine.dispose()


def seed_prompts() -> None:
    asyncio.run(_seed_prompts(os.environ["DATABASE_URL"]))


SEEDERS: list = [seed_prompts]


def seed() -> int:
    return run_seeders(SEEDERS)


if __name__ == "__main__":
    log_seeding(seed())
