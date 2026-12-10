"""How many tokens the calls made while metering used, without the caller of the model passing anything along."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    unreported: int = 0  # calls whose tokens are not known; the sums above are then too low
    model: str = ""  # the model as the gateway names it, which may be a dated version of the one asked for

    @property
    def complete(self) -> bool:
        return self.calls > 0 and not self.unreported


_meter: ContextVar[Usage | None] = ContextVar("usage_meter", default=None)


@contextmanager
def metering() -> Iterator[Usage]:
    used = Usage()
    token = _meter.set(used)
    try:
        yield used
    finally:
        _meter.reset(token)


def record(reply: dict | None) -> None:
    """Count one call. `reply` is the gateway's answer, or None when the call may have run but gave none."""
    used = _meter.get()
    if used is None:
        return
    used.calls += 1
    data = reply if isinstance(reply, dict) else {}
    counts = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    sent, answered = counts.get("prompt_tokens"), counts.get("completion_tokens")
    if isinstance(sent, int) and isinstance(answered, int):
        used.input_tokens += sent
        used.output_tokens += answered
    else:
        used.unreported += 1
    if isinstance(data.get("model"), str):
        used.model = used.model or data["model"]
