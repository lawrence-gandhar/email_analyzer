"""Initial data. Every seeder must be safe to apply repeatedly."""

import logging
from collections.abc import Callable, Sequence

from service_kit.logs import configure_logging


def run_seeders(seeders: Sequence[Callable[[], None]]) -> int:
    for seeder in seeders:
        seeder()
    return len(seeders)


def log_seeding(count: int) -> None:
    configure_logging()
    logging.getLogger("seed").info("Seeding finished", extra={"context": {"seeders": count}})
