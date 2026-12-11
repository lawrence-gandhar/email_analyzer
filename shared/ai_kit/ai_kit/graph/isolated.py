"""A step wrapper that keeps one item's failure from reaching the others."""

import asyncio
from collections.abc import Awaitable, Callable

from ai_kit.graph.failures import failure_code
from ai_kit.graph.outcome import Skip
from ai_kit.graph.retry import TRANSIENT
from langgraph.errors import GraphBubbleUp
from langgraph.types import RetryPolicy

Step = Callable[[dict], Awaitable[dict]]
Retrying = Callable[[dict, int], Awaitable[None]]  # state, the number of the attempt about to start


def isolated(step: Step, *, item_key: str, policy: RetryPolicy = TRANSIENT,
             sleep: Callable[[float], Awaitable[None]] | None = None, on_retry: Retrying | None = None) -> Step:
    """Run `step`; try again as `policy` says after a temporary failure; turn a final failure into a failed outcome.

    LangGraph's own retry cannot be used here: when its tries run out the whole run stops and the other
    items' work is lost. The wrapper marks the state `failed`, so later steps for the item do nothing."""

    async def run(state: dict) -> dict:
        if state.get("failed"):
            return {}
        pause = policy.initial_interval
        for attempt in range(1, policy.max_attempts + 1):
            try:
                return await step(state)
            except (Skip, GraphBubbleUp):
                raise  # the item is gone, or the run is pausing or resuming: not a failure
            except Exception as error:
                if attempt < policy.max_attempts and policy.retry_on(error):
                    if on_retry is not None:
                        await on_retry(state, attempt + 1)
                    await (sleep or asyncio.sleep)(pause)  # looked up now, so a test can speed it up
                    pause = min(pause * policy.backoff_factor, policy.max_interval)
                    continue
                code = failure_code(error, "step")
                outcome = {"item_id": state[item_key], "status": "failed", "code": code}
                # An unexpected error is named by its type: its words may hold what was being read.
                detail = type(error).__name__ if code == "internal_error" else getattr(error, "detail", "")
                if detail:
                    outcome["detail"] = detail
                if attempt > 1:
                    outcome["attempts"] = attempt
                return {"outcomes": [outcome], "failed": True}
        raise AssertionError("policy allows no attempt")  # max_attempts is at least 1

    return run
