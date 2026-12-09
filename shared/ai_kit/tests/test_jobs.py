import asyncio

import pytest

from ai_kit.errors import Rejected
from ai_kit.jobs import TASK_NAME, guarded
from ai_kit.llm.base import ModelError


class Rows:
    def __init__(self, exists=True):
        self.changes, self.exists = [], exists

    async def change(self, model, row_id, **values):
        self.changes.append(values)
        return self.exists


def raising(error):
    async def work():
        raise error
    return work


def test_the_task_name_does_not_change():
    assert TASK_NAME == "jobs.run"


@pytest.mark.parametrize(("error", "code"), [
    (Rejected("no_text"), "no_text"), (ModelError("model_timeout"), "model_timeout"),
    (RuntimeError("secret"), "internal_error")])
def test_a_failure_is_recorded_on_the_row(error, code):
    rows = Rows()
    asyncio.run(guarded(rows, object, "1", "ingest", raising(error)))
    assert rows.changes[-1] == {"status": "failed", "error_code": code}


def test_work_is_skipped_when_the_row_is_gone():
    rows = Rows(exists=False)
    asyncio.run(guarded(rows, object, "1", "ingest", raising(AssertionError("ran"))))
    assert len(rows.changes) == 1
