import asyncio

from ai_kit.errors import Rejected
from ai_kit.graph.isolated import isolated
from ai_kit.graph.outcome import collect
from ai_kit.graph.retry import TRANSIENT
from ai_kit.llm.base import ModelError


def run(coro):
    return asyncio.run(coro)


class Calls:
    """A step that fails with the given errors in turn, then succeeds."""

    def __init__(self, *errors):
        self.errors, self.count = list(errors), 0

    async def __call__(self, state):
        self.count += 1
        if self.errors:
            raise self.errors.pop(0)
        return {"read": True}


def wrapped(step, pauses=None):
    async def sleep(seconds):
        if pauses is not None:
            pauses.append(seconds)

    return isolated(step, item_key="resume_id", sleep=sleep)


def test_collect_keeps_every_item_and_newer_wins():
    first = [{"item_id": "a", "status": "done", "code": ""}, {"item_id": "b", "status": "failed", "code": "x"}]
    again = [{"item_id": "b", "status": "done", "code": ""}]
    merged = collect(first, again)
    assert [o["item_id"] for o in merged] == ["a", "b"]
    assert merged[1]["status"] == "done"


def test_transient_policy_is_three_tries_with_growing_pauses():
    assert TRANSIENT.max_attempts == 3
    assert TRANSIENT.backoff_factor > 1 and TRANSIENT.initial_interval > 0
    assert TRANSIENT.retry_on(ModelError("model_timeout")) and not TRANSIENT.retry_on(Rejected("no_text"))


def test_isolated_turns_a_lasting_failure_into_a_failed_outcome():
    step = Calls(ModelError("model_unauthorized"))
    update = run(wrapped(step)({"resume_id": "r1"}))
    assert update["outcomes"] == [{"item_id": "r1", "status": "failed", "code": "model_unauthorized"}]
    assert update["failed"] is True
    assert step.count == 1


def test_isolated_retries_a_transient_error_then_succeeds():
    step, pauses = Calls(ModelError("model_timeout"), ModelError("model_rate_limited")), []
    update = run(wrapped(step, pauses)({"resume_id": "r1"}))
    assert update == {"read": True}
    assert step.count == 3
    assert len(pauses) == 2 and pauses[1] > pauses[0] > 0


def test_isolated_gives_up_after_three_transient_failures():
    step = Calls(*[ModelError("model_timeout")] * 5)
    update = run(wrapped(step)({"resume_id": "r1"}))
    assert update["outcomes"][0]["code"] == "model_timeout"
    assert step.count == 3


def test_isolated_hides_the_text_of_an_unexpected_error():
    update = run(wrapped(Calls(ValueError("secret resume text")))({"resume_id": "r1"}))
    assert update["outcomes"][0]["code"] == "internal_error"
    assert "secret" not in repr(update)


def test_isolated_skips_a_step_after_an_earlier_failure():
    step = Calls()
    assert run(wrapped(step)({"resume_id": "r1", "failed": True})) == {}
    assert step.count == 0


def test_isolated_lets_a_skip_through():
    import pytest as _pytest
    from ai_kit.graph.outcome import Skip

    with _pytest.raises(Skip):
        run(wrapped(Calls(Skip()))({"resume_id": "r1"}))


def test_a_graph_interrupt_is_not_a_failure():
    import pytest
    from langgraph.errors import GraphInterrupt

    step = Calls(GraphInterrupt())
    with pytest.raises(GraphInterrupt):
        run(wrapped(step)({"resume_id": "r1"}))
    assert step.count == 1


def test_isolated_keeps_the_cause_and_the_number_of_tries():
    step = Calls(*[ModelError("model_timeout", "no answer after 60 seconds")] * 3)
    [outcome] = run(wrapped(step)({"resume_id": "r1"}))["outcomes"]
    assert (outcome["detail"], outcome["attempts"]) == ("no answer after 60 seconds", 3)


def test_an_unexpected_error_is_named_by_its_type_only():
    [outcome] = run(wrapped(Calls(KeyError("the email text")))({"resume_id": "r1"}))["outcomes"]
    assert outcome["code"] == "internal_error" and outcome["detail"] == "KeyError"
