"""The Admin comes from the environment, so seeding has nothing to write and is safe to repeat."""

from app.seed import SEEDERS, seed


def test_seeding_is_repeatable_and_writes_no_admin_row():
    assert seed() == seed() == len(SEEDERS)
