"""The parent graph: one subgraph worker per email, in parallel, and one failing email does not fail the batch."""

import asyncio

from app.pipeline.graph import build_parent_graph
from app.pipeline.subgraph import build_email_subgraph
from ai_kit.graph.fanout import run_config
from tests.pipeline.fakes import FakeLLM, failing

CATEGORIES = ["support", "sales", "billing", "spam", "other"]


def emails(count: int, subject: str = "Hi") -> list[dict]:
    return [{"uid": n, "message_id": f"<{n}@x>", "subject": f"{subject} {n}", "sender": "a@b.c", "date": None,
             "text": f"body {n}", "html": None} for n in range(1, count + 1)]


def run(graph, max_concurrency: int = 4):
    return asyncio.run(graph.ainvoke({}, run_config("test-thread", max_concurrency) | {}))


class SubjectFailingLLM(FakeLLM):
    """Fails the sentiment call for emails whose subject contains 'boom'."""

    async def generate(self, system, user, schema):
        if schema.__name__ == "SentimentReply" and "boom" in user:
            self.calls.append((schema.__name__, system, user))
            raise failing("model_error")
        return await super().generate(system, user, schema)


def test_fanout_one_worker_per_email():
    llm = FakeLLM()
    graph = build_parent_graph(build_email_subgraph(llm, CATEGORIES), lambda: emails(5))
    result = run(graph)
    assert len(result["results"]) == 5 and len(result["outcomes"]) == 0 and llm.count() == 15
    assert {r["message_id"] for r in result["results"]} == {f"<{n}@x>" for n in range(1, 6)}
    assert all(r["status"] == "done" and r["sentiment"] and r["category"] for r in result["results"])


def test_zero_emails_ok():
    llm = FakeLLM()
    result = run(build_parent_graph(build_email_subgraph(llm, CATEGORIES), lambda: []))
    assert result.get("results", []) == [] and llm.count() == 0


def test_one_failing_email_does_not_fail_batch():
    batch = emails(4) + emails(1, "boom")[:1]
    batch[-1]["message_id"] = "<boom@x>"
    graph = build_parent_graph(build_email_subgraph(SubjectFailingLLM(), CATEGORIES), lambda: batch)
    result = run(graph)
    by_status = {}
    for row in result["results"]:
        by_status.setdefault(row["status"], []).append(row)
    assert len(by_status["done"]) == 4 and len(by_status["failed"]) == 1
    assert by_status["failed"][0]["message_id"] == "<boom@x>" and by_status["failed"][0]["code"] == "model_error"
    assert result["outcomes"] == [{"item_id": "<boom@x>", "status": "failed", "code": "model_error"}]


def test_max_concurrency_applied():
    active = peak = 0

    class Slow(FakeLLM):
        async def generate(self, system, user, schema):
            nonlocal active, peak
            if schema.__name__ == "CategoryReply":
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0.05)
                active -= 1
            return await super().generate(system, user, schema)

    graph = build_parent_graph(build_email_subgraph(Slow(), CATEGORIES), lambda: emails(6))
    run(graph, max_concurrency=2)
    assert peak <= 2
    peak = 0
    run(graph, max_concurrency=6)
    assert peak > 2
