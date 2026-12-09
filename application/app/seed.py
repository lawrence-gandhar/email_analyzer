"""Initial data. The Admin's login comes from the environment, so there is nothing to seed yet."""

from service_kit.seed import log_seeding, run_seeders

SEEDERS: list = []


def seed() -> int:
    return run_seeders(SEEDERS)


if __name__ == "__main__":
    log_seeding(seed())
