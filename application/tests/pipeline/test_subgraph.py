"""The per-email subgraph: read, then sentiment and classification side by side."""

import asyncio

from app.pipeline.subgraph import build_email_subgraph
from tests.pipeline.fakes import FakeLLM, failing

CATEGORIES = ["support", "sales", "billing", "spam", "other"]
RAW = {"uid": 1, "message_id": "<1@x>", "subject": "Refund", "sender": "bob@example.com", "date": None,
       "text": "I want my money back", "html": None}


def invoke(llm, raw=RAW):
    graph = build_email_subgraph(llm, CATEGORIES)
    return asyncio.run(graph.ainvoke({"raw": raw, "item_id": raw["message_id"]}))


def test_the_graph_has_exactly_the_planned_edges():
    edges = {(e.source, e.target) for e in build_email_subgraph(FakeLLM(), CATEGORIES).get_graph().edges}
    assert edges == {("__start__", "read_email"), ("read_email", "analyze_sentiment"),
                     ("read_email", "classify_email"), ("analyze_sentiment", "__end__"),
                     ("classify_email", "__end__"), ("read_email", "summarize_email"),
                     ("summarize_email", "__end__"), ("read_email", "detect_signals"),
                     ("detect_signals", "__end__")}


def test_all_three_branches_run_after_read_and_each_asks_the_model_once():
    llm = FakeLLM()
    result = invoke(llm)
    assert result["subject"] == "Refund" and result["body"] == "I want my money back"
    assert result["sentiment"] == {"label": "negative", "score": -0.6, "reason": "", "evidence": []}
    assert result["category"] == {"category": "support", "confidence": 0.9, "reason": "", "evidence": []}
    assert result["summary"] == "A short summary."
    assert llm.count() == 4 and llm.count("SentimentReply") == 1 and llm.count("CategoryReply") == 1
    assert llm.count("SummaryReply") == 1
    assert not result.get("failed") and not result.get("outcomes")


def test_a_failing_branch_marks_the_email_failed_but_the_other_branch_still_finishes():
    result = invoke(FakeLLM(SentimentReply=failing("model_error")))
    assert result["failed"] is True
    assert result["outcomes"] == [{"item_id": "<1@x>", "status": "failed", "code": "model_error"}]
    assert result["category"]["category"] == "support" and "sentiment" not in result


def test_both_branches_failing_gives_one_outcome_for_the_email():
    result = invoke(FakeLLM(SentimentReply=failing("model_error"), CategoryReply=failing("model_bad_reply")))
    assert result["failed"] is True and len(result["outcomes"]) == 1
    assert result["outcomes"][0]["item_id"] == "<1@x>" and result["outcomes"][0]["status"] == "failed"


def test_an_empty_email_is_still_analyzed():
    result = invoke(FakeLLM(), {**RAW, "text": None, "subject": ""})
    assert result["subject"] == "(no subject)" and result["body"] == "" and not result.get("failed")


def test_a_failing_summary_marks_the_email_failed_but_the_other_branches_finish():
    result = invoke(FakeLLM(SummaryReply=failing("model_error")))
    assert result["failed"] is True and "summary" not in result
    assert result["sentiment"]["label"] == "negative" and result["category"]["category"] == "support"
