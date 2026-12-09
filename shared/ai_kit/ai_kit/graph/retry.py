"""How a step tries again after a temporary model failure. Defined once; every step uses it."""

from langgraph.types import RetryPolicy

from ai_kit.graph.failures import is_transient

TRANSIENT = RetryPolicy(initial_interval=2.0, backoff_factor=3.0, max_interval=60.0, max_attempts=3, jitter=False,
                        retry_on=is_transient)
