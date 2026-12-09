"""Starting one worker per item, and the run settings that limit how many run at once."""

from collections.abc import Sequence

from langgraph.types import Send


def dispatch(worker: str, items: Sequence[dict]) -> list[Send]:
    """One `Send` per item; each worker is given its own item and nothing else."""
    return [Send(worker, dict(item)) for item in items]


def run_config(thread_id: str, max_concurrency: int) -> dict:
    """The thread the run is saved under, and how many workers may run at the same time."""
    return {"configurable": {"thread_id": thread_id}, "max_concurrency": max_concurrency}
