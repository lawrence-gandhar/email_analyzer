"""The parent graph: fetch, one subgraph worker per email in parallel, collect."""

import inspect
import operator
from collections.abc import Callable
from typing import Annotated, TypedDict

from ai_kit.graph.fanout import dispatch
from ai_kit.graph.outcome import Outcome, collect
from langgraph.graph import END, START, StateGraph


class ParentState(TypedDict, total=False):
    emails: list[dict]
    results: Annotated[list[dict], operator.add]  # one record per email, from every worker
    outcomes: Annotated[list[Outcome], collect]  # failures only; a clean email adds none


def _record(raw: dict, final: dict) -> dict:
    failed = bool(final.get("failed"))
    code = final["outcomes"][0]["code"] if failed and final.get("outcomes") else ""
    return {"message_id": raw["message_id"], "subject": final.get("subject") or raw.get("subject") or "",
            "sender": raw.get("sender", ""), "date": raw.get("date"), "uid": raw.get("uid"),
            "sentiment": final.get("sentiment"), "category": final.get("category"),
            "summary": final.get("summary") or "", "signals": final.get("signals") or {}, "body": final.get("body") or "",
            "quoted": final.get("quoted") or "", "body_hash": final.get("body_hash") or "",
            "status": "failed" if failed else "done", "code": code,
            "usage": final.get("usage") or {}, "source": (final.get("reused") or {}).get("source")}


def build_parent_graph(email_subgraph, fetch: Callable[[], list[dict]], checkpointer=None):
    """`fetch` gives the raw emails of this run (a plain or an async function)."""

    async def fetch_emails(state: ParentState) -> dict:
        emails = fetch()
        if inspect.isawaitable(emails):
            emails = await emails
        return {"emails": list(emails)}

    def fan_out(state: ParentState):
        work = [{"raw": raw, "item_id": raw["message_id"]} for raw in state["emails"]]
        return dispatch("email_worker", work) or ["collect"]

    async def email_worker(state: dict) -> dict:
        # A different state schema from the subgraph's: map in, run it, map the answer back out.
        final = await email_subgraph.ainvoke({"raw": state["raw"], "item_id": state["item_id"]})
        update = {"results": [_record(state["raw"], final)]}
        if final.get("failed"):
            update["outcomes"] = final["outcomes"]
        return update

    async def collect_results(state: ParentState) -> dict:
        return {}

    graph = StateGraph(ParentState)
    graph.add_node("fetch_emails", fetch_emails)
    graph.add_node("email_worker", email_worker)
    graph.add_node("collect", collect_results)
    graph.add_edge(START, "fetch_emails")
    graph.add_conditional_edges("fetch_emails", fan_out, ["email_worker", "collect"])
    graph.add_edge("email_worker", "collect")
    graph.add_edge("collect", END)
    return graph.compile(checkpointer=checkpointer)
