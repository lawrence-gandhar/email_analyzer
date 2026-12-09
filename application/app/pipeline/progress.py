"""How a node says how far through a long email it is, without the node knowing who is listening."""

from collections.abc import Awaitable, Callable
from contextvars import ContextVar

# async (paragraphs done, paragraphs in all, words for the log); set around each box while it works.
Report = Callable[[int, int, str], Awaitable[None]]
reporter: ContextVar[Report | None] = ContextVar("reporter", default=None)


async def report(done: int, total: int, text: str = "") -> None:
    send = reporter.get()
    if send is not None:
        await send(done, total, text or f"{done} of {total} paragraphs processed.")
