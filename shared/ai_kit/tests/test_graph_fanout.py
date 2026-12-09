import asyncio
from typing import Annotated, TypedDict

from ai_kit.graph.fanout import dispatch, run_config
from ai_kit.graph.gate import gate
from ai_kit.graph.isolated import isolated
from ai_kit.graph.outcome import Outcome, collect
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send


class Batch(TypedDict):
    batch_id: str
    ids: list[str]
    outcomes: Annotated[list[Outcome], collect]


def batch_graph(worker, saver):
    graph = StateGraph(Batch)
    graph.add_node("dispatch", lambda state: {})
    graph.add_node("worker", worker)
    graph.add_conditional_edges(
        "dispatch", lambda state: dispatch("worker", [{"batch_id": state["batch_id"], "item": i} for i in state["ids"]]),
        ["worker"])
    graph.add_edge(START, "dispatch")
    graph.add_edge("worker", END)
    return graph.compile(checkpointer=saver)


def done(item):
    return {"outcomes": [{"item_id": item, "status": "done", "code": ""}]}


def test_dispatch_makes_one_send_per_item_with_only_that_item():
    items = [{"item": str(n)} for n in range(4)]
    sends = dispatch("worker", items)
    assert len(sends) == 4 and all(isinstance(s, Send) and s.node == "worker" for s in sends)
    assert [s.arg for s in sends] == items


def test_run_config_sets_thread_and_limit():
    assert run_config("b1", 3) == {"configurable": {"thread_id": "b1"}, "max_concurrency": 3}


def test_most_running_at_once_never_exceeds_the_limit():
    running = peak = 0

    async def worker(state):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.02)
        running -= 1
        return done(state["item"])

    graph = batch_graph(worker, InMemorySaver())
    result = asyncio.run(graph.ainvoke({"batch_id": "b", "ids": list("abcdef"), "outcomes": []}, run_config("b", 2)))
    assert peak == 2 and len(result["outcomes"]) == 6


def test_gate_lets_an_unpaused_batch_through():
    async def paused(batch_id):
        return False

    async def worker(state):
        return done(state["item"])

    graph = batch_graph(gate(paused)(worker), InMemorySaver())
    result = asyncio.run(graph.ainvoke({"batch_id": "b", "ids": ["a", "b"], "outcomes": []}, run_config("b", 2)))
    assert len(result["outcomes"]) == 2


def test_gate_stops_a_paused_batch_and_a_resume_continues_it():
    flag, ran = {"paused": True}, []

    async def paused(batch_id):
        return flag["paused"]

    async def worker(state):
        ran.append(state["item"])
        return done(state["item"])

    graph, config = batch_graph(gate(paused)(worker), InMemorySaver()), run_config("b", 2)

    async def scenario():
        first = await graph.ainvoke({"batch_id": "b", "ids": ["a"], "outcomes": []}, config)
        flag["paused"] = False
        return first, await graph.ainvoke(Command(resume=True), config)

    first, second = asyncio.run(scenario())
    assert "__interrupt__" in first and ran == ["a"]
    assert [o["item_id"] for o in second["outcomes"]] == ["a"]


def test_a_paused_batch_stops_before_an_isolated_step_and_records_no_failure():
    async def paused(batch_id):
        return True

    async def worker(state):
        return done(state["item"])

    graph = batch_graph(gate(paused)(isolated(worker, item_key="item")), InMemorySaver())
    result = asyncio.run(graph.ainvoke({"batch_id": "b", "ids": ["a"], "outcomes": []}, run_config("b", 1)))
    assert "__interrupt__" in result and result["outcomes"] == []
