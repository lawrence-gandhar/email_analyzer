"""Stops a batch at the next step while it is paused."""

from collections.abc import Awaitable, Callable

from langgraph.types import interrupt

Step = Callable[[dict], Awaitable[dict]]


def gate(is_paused: Callable[[str], Awaitable[bool]], *, batch_key: str = "batch_id",
         on_pause: Callable[[dict], Awaitable[None]] | None = None) -> Callable[[Step], Step]:
    """Wrap a step so that, while the batch is paused, the run stops before the step and is saved.

    Wrap the step outside `isolated`. The step runs again from its start after a resume, and checks again."""

    def wrap(step: Step) -> Step:
        async def run(state: dict) -> dict:
            batch_id = state[batch_key]
            if await is_paused(batch_id):
                if on_pause is not None:
                    await on_pause(state)
                interrupt({"batch_id": batch_id})
            return await step(state)

        return run

    return wrap
