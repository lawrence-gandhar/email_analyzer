import asyncio

from ai_kit.graph.outcome import Skip
from ai_kit.graph.pipeline import pipeline
from ai_kit.llm.base import ModelError


def run(coro):
    return asyncio.run(coro)


async def never_paused(batch_id):
    return False


def steps_that_record(log, fail_at=None, error=None):
    def make(name):
        async def step(state):
            log.append(name)
            if name == fail_at:
                raise error
            return {name: True}

        return step

    return [make(name) for name in ("one", "two", "three")]


def test_every_outcome_is_reported_as_it_happens():
    seen = []

    async def on_outcome(state, outcome):
        seen.append((state["resume_id"], outcome["status"]))

    run(pipeline(steps_that_record([]), item_key="resume_id", is_paused=never_paused, on_outcome=on_outcome)(STATE))
    run(pipeline(steps_that_record([], "one", ModelError("model_unauthorized")), item_key="resume_id",
                 is_paused=never_paused, on_outcome=on_outcome)(STATE))
    run(pipeline(steps_that_record([], "one", Skip()), item_key="resume_id", is_paused=never_paused,
                 on_outcome=on_outcome)(STATE))
    assert seen == [("r1", "done"), ("r1", "failed"), ("r1", "skipped")]


STATE = {"batch_id": "b", "resume_id": "r1"}


def test_a_pipeline_runs_every_step_in_order_and_reports_done():
    log = []
    update = run(pipeline(steps_that_record(log), item_key="resume_id", is_paused=never_paused)(STATE))
    assert log == ["one", "two", "three"]
    assert update == {"outcomes": [{"item_id": "r1", "status": "done", "code": ""}]}


def test_a_failure_stops_later_steps_and_is_recorded_once():
    log, recorded = [], []

    async def on_failure(state, code):
        recorded.append((state["resume_id"], code))

    steps = steps_that_record(log, "two", ModelError("model_unauthorized"))
    update = run(pipeline(steps, item_key="resume_id", is_paused=never_paused, on_failure=on_failure)(STATE))
    assert log == ["one", "two"]
    assert update == {"outcomes": [{"item_id": "r1", "status": "failed", "code": "model_unauthorized"}]}
    assert recorded == [("r1", "model_unauthorized")]


def test_a_step_can_skip_an_item_that_no_longer_exists():
    log = []
    update = run(pipeline(steps_that_record(log, "one", Skip()), item_key="resume_id", is_paused=never_paused)(STATE))
    assert log == ["one"]
    assert update == {"outcomes": [{"item_id": "r1", "status": "skipped", "code": ""}]}


def test_later_steps_see_what_earlier_steps_returned():
    seen = {}

    async def first(state):
        return {"text": "read"}

    async def second(state):
        seen.update(state)
        return {}

    run(pipeline([first, second], item_key="resume_id", is_paused=never_paused)(STATE))
    assert seen["text"] == "read" and seen["resume_id"] == "r1"


def test_a_paused_batch_stops_before_the_next_step():
    from typing import Annotated, TypedDict

    from ai_kit.graph.outcome import Outcome, collect
    from langgraph.checkpoint.memory import InMemorySaver
    from langgraph.graph import END, START, StateGraph

    class State(TypedDict):
        batch_id: str
        resume_id: str
        outcomes: Annotated[list[Outcome], collect]

    log, paused = [], {"on": False}

    async def is_paused(batch_id):
        return paused["on"]

    steps = steps_that_record(log)

    async def pausing_first(state):
        paused["on"] = True
        return await steps[0](state)

    graph = StateGraph(State)
    graph.add_node("worker", pipeline([pausing_first, steps[1]], item_key="resume_id", is_paused=is_paused))
    graph.add_edge(START, "worker")
    graph.add_edge("worker", END)
    result = run(graph.compile(checkpointer=InMemorySaver()).ainvoke(
        {**STATE, "outcomes": []}, {"configurable": {"thread_id": "t"}}))
    assert "__interrupt__" in result and log == ["one"]


def test_activity_is_told_when_each_named_step_starts_and_ends():
    seen = []

    async def on_activity(state, name, event, attempt):
        seen.append((name, event))

    run(pipeline(steps_that_record([]), item_key="resume_id", is_paused=never_paused, on_activity=on_activity,
                 names=["read", "rate", "save"])(STATE))
    assert seen == [("read", "start"), ("read", "end"), ("rate", "start"), ("rate", "end"),
                    ("save", "start"), ("save", "end")]


def test_a_failing_step_starts_but_does_not_end():
    seen = []

    async def on_activity(state, name, event, attempt):
        seen.append((name, event))

    run(pipeline(steps_that_record([], "two", ModelError("model_unauthorized")), item_key="resume_id",
                 is_paused=never_paused, on_activity=on_activity, names=["a", "b", "c"])(STATE))
    assert seen == [("a", "start"), ("a", "end"), ("b", "start")]


def test_an_activity_hook_that_breaks_never_breaks_the_work():
    async def on_activity(state, name, event, attempt):
        raise RuntimeError("display is down")

    update = run(pipeline(steps_that_record([]), item_key="resume_id", is_paused=never_paused,
                          on_activity=on_activity)(STATE))
    assert update["outcomes"][0]["status"] == "done"


def test_a_retry_tells_which_attempt_is_next():
    from ai_kit.graph.isolated import isolated

    told, calls = [], []

    async def flaky(state):
        calls.append(1)
        if len(calls) < 3:
            raise ModelError("model_timeout")
        return {}

    async def no_sleep(seconds):
        return None

    async def on_retry(state, attempt):
        told.append(attempt)

    run(isolated(flaky, item_key="resume_id", sleep=no_sleep, on_retry=on_retry)(STATE))
    assert told == [2, 3]


def test_a_pause_is_told_before_the_run_stops():
    from ai_kit.graph.gate import gate
    from langgraph.errors import GraphInterrupt

    told = []

    async def paused(batch_id):
        return True

    async def on_pause(state):
        told.append(state["resume_id"])

    async def step(state):
        return {}

    try:
        run(gate(paused, on_pause=on_pause)(step)(STATE))
    except GraphInterrupt:
        pass
    except RuntimeError:  # interrupt() needs a running graph outside of tests
        pass
    assert told == ["r1"]
