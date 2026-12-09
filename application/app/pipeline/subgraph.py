"""The per-email subgraph: read, then sentiment and classification side by side."""

from collections.abc import Awaitable, Callable

from ai_kit.graph.isolated import isolated
from ai_kit.llm.base import LanguageModel
from langgraph.graph import END, START, StateGraph

from app.pipeline.nodes import make_analyze_sentiment, make_classify_email, read_email
from app.pipeline.state import EmailState


BOXES = {"read_email": "read", "analyze_sentiment": "sentiment", "classify_email": "classify"}
Trace = Callable[[str, str, str, str], Awaitable[None]]  # box, state, text, the email's subject


def _described(box: str, update: dict) -> str:
    """One plain sentence about what a box just did. Subjects and figures only, never the email's text."""
    if box == "read":
        return f"Read {len(update.get('body', ''))} characters."
    if box == "sentiment":
        found = update.get("sentiment", {})
        return f"{found.get('label', '?')} ({found.get('score', 0):+.2f})"
    found = update.get("category", {})
    return f"{found.get('category', '?')} ({found.get('confidence', 0):.0%} sure)"


def traced(box: str, step, trace: Trace | None):
    """Report the box starting and how it ended. Around the isolated step, so a retry is not a failure."""
    if trace is None:
        return step

    async def run(state: dict) -> dict:
        if state.get("failed"):
            return {}
        subject = state.get("subject") or (state.get("raw") or {}).get("subject") or state.get("item_id", "")
        await trace(box, "running", "", subject)
        update = await step(state)
        if update.get("failed"):
            code = (update.get("outcomes") or [{}])[0].get("code", "failed")
            await trace(box, "failed", f"Failed ({code}).", subject)
        else:
            await trace(box, "done", _described(box, update), update.get("subject") or subject)
        return update

    return run


def build_email_subgraph(llm: LanguageModel, categories: list[str], trace: Trace | None = None):
    graph = StateGraph(EmailState)
    steps = {"read_email": read_email, "analyze_sentiment": make_analyze_sentiment(llm),
             "classify_email": make_classify_email(llm, categories)}
    for name, step in steps.items():
        graph.add_node(name, traced(BOXES[name], isolated(step, item_key="item_id"), trace))
    graph.add_edge(START, "read_email")
    graph.add_edge("read_email", "analyze_sentiment")
    graph.add_edge("read_email", "classify_email")
    graph.add_edge("analyze_sentiment", END)
    graph.add_edge("classify_email", END)
    return graph.compile()
