"""One place that says what a failed piece of work is called, and whether trying again can help."""

import logging

from ai_kit.errors import Rejected
from ai_kit.llm.base import ModelError

TRANSIENT_CODES = frozenset({"model_timeout", "model_unreachable", "model_rate_limited", "model_unavailable"})
logger = logging.getLogger(__name__)


def failure_code(error: BaseException, kind: str = "job") -> str:
    """The code to record. Anything unexpected is logged by type only, never its text."""
    if isinstance(error, (Rejected, ModelError)):
        return error.code
    logger.error("Job failed", extra={"context": {"kind": kind, "type": type(error).__name__}})
    return "internal_error"


def is_transient(error: BaseException) -> bool:
    return isinstance(error, ModelError) and error.code in TRANSIENT_CODES
