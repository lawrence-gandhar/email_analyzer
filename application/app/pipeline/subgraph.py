"""The per-email subgraph: read, then sentiment, classification and summary side by side."""

from collections.abc import Awaitable, Callable
from dataclasses import asdict

from ai_kit.graph.isolated import isolated
from ai_kit.graph.retry import TRANSIENT
from ai_kit.llm.base import LanguageModel
from ai_kit.llm.usage import metering
from langgraph.graph import END, START, StateGraph

from app.failures import explain
from app.pipeline.nodes import (Lookup, chunks, make_analyze_sentiment, make_classify_email, make_detect_promises,
                                make_detect_signals, make_read_email, make_summarize_email, paragraph_count)
from app.pipeline.progress import reporter
from app.pipeline.state import EmailState
from app.promptspec import INBOUND_TASKS, SENT_TASKS, Prompt, built_in


BOXES = {"read_email": "read", "analyze_sentiment": "sentiment", "classify_email": "classify", "summarize_email": "summary",
         "detect_signals": "signals", "detect_promises": "signals"}
# box, state, text, the email's subject; and for a progress line, (email, paragraphs done, paragraphs in all)
Trace = Callable[..., Awaitable[None]]


def _described(box: str, update: dict) -> str:
    """One plain sentence about what a box just did. Subjects and figures only, never the email's text."""
    if box == "read":
        body = update.get("body", "")
        parts = len(chunks(body))
        if update.get("reused"):
            return f"Read {len(body)} characters: the same text was analyzed before, so its results are reused."
        left_out = len(update.get("quoted", ""))
        earlier = f" ({left_out} characters of earlier messages left out)" if left_out else ""
        return (f"Read {len(body)} characters{earlier}: {paragraph_count(body)} paragraphs, "
                f"to be sent in {parts} part{'s' if parts != 1 else ''}.")
    if box == "sentiment":
        found = update.get("sentiment", {})
        return f"{found.get('label', '?')} ({found.get('score', 0):+.2f})"
    if box == "summary":
        return f"Summary of {len(update.get('summary', ''))} characters."
    if box == "signals":
        count = len(update.get("signals", {}).get("items", []))
        return f"{count} thing{'s' if count != 1 else ''} to act on."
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
        key = state.get("item_id", subject)
        await trace(box, "running", "", subject, key=key)

        async def progress(done: int, total: int, text: str) -> None:
            await trace(box, "progress", text, subject, progress=(key, done, total), key=key)

        token = reporter.set(progress)
        try:
            update = await step(state)
        finally:
            reporter.reset(token)
        if update.get("failed"):
            outcome = (update.get("outcomes") or [{}])[0]
            code, tries = outcome.get("code", "failed"), outcome.get("attempts", 1)
            reason = explain(code, outcome.get("detail", ""))
            failure = {"code": code, "reason": reason, "tries": tries, "subject": subject,
                       "sender": (state.get("raw") or {}).get("sender", ""), "key": key}
            await trace(box, "failed", f"Failed: {reason}, after {tries} {'try' if tries == 1 else 'tries'} ({code}).",
                        subject, failure=failure, key=key)
        else:
            await trace(box, "done", _described(box, update), update.get("subject") or subject, key=key)
        return update

    return run


def retried(box: str, step, trace: Trace | None, policy_tries: int = TRANSIENT.max_attempts):
    """`isolated`, saying in the log why each further try was needed."""
    if trace is None:
        return isolated(step, item_key="item_id")
    last: dict[str, Exception] = {}  # item -> what its latest try raised

    async def noted(state: dict) -> dict:
        try:
            return await step(state)
        except Exception as error:
            last[state["item_id"]] = error
            raise

    async def again(state: dict, number: int) -> None:
        error = last[state["item_id"]]
        subject = state.get("subject") or (state.get("raw") or {}).get("subject") or state["item_id"]
        reason = explain(getattr(error, "code", "internal_error"), getattr(error, "detail", ""))
        await trace(box, "progress", f"Try {number} of {policy_tries}: {reason}.", subject, key=state["item_id"])

    return isolated(noted, item_key="item_id", on_retry=again)


def metered(task: str, step):
    """Note the tokens a box used. Around the isolated step, so retries and failed tries are counted."""

    async def run(state: dict) -> dict:
        with metering() as used:
            update = await step(state)
        return {**update, "usage": {task: asdict(used)}} if used.calls else update

    return run


def build_email_subgraph(llm: LanguageModel, categories: list[str], trace: Trace | None = None,
                         lookup: Lookup | None = None, prompts: dict[str, Prompt] | None = None, sent: bool = False,
                         services: tuple[str, ...] = (), tasks: tuple[str, ...] | None = None):
    """Read one email, then every task for it side by side: by default all that suit mail which arrived, or for
    mail we `sent` the promises in it."""
    graph = StateGraph(EmailState)
    use = {task: prompt.instructions for task, prompt in (built_in() | (prompts or {})).items()}
    every = {"sentiment": ("analyze_sentiment", lambda: make_analyze_sentiment(llm, use["sentiment"])),
             "category": ("classify_email", lambda: make_classify_email(llm, categories, use["category"])),
             "summary": ("summarize_email", lambda: make_summarize_email(llm, use["summary"])),
             "signals": ("detect_signals", lambda: make_detect_signals(llm, use["signals"], services)),
             "promises": ("detect_promises", lambda: make_detect_promises(llm, use["promises"]))}
    wanted = tasks or (SENT_TASKS if sent else INBOUND_TASKS)
    steps = {every[task][0]: (task, every[task][1]()) for task in wanted}
    read = retried(BOXES["read_email"], make_read_email(None if sent else lookup), trace)
    graph.add_node("read_email", traced(BOXES["read_email"], read, trace))
    graph.add_edge(START, "read_email")
    for name, (task, step) in steps.items():
        node = metered(task, retried(BOXES[name], step, trace))
        graph.add_node(name, traced(BOXES[name], node, trace))
        graph.add_edge("read_email", name)
        graph.add_edge(name, END)
    return graph.compile()
