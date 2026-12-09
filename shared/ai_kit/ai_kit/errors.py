"""Why something was refused or failed, with words an admin can act on."""

from collections.abc import Mapping

MESSAGES = {
    "queue_unavailable": "The job queue is unavailable. Try again.",
    "model_keys_unreadable": "The stored API key cannot be read. Enter them again in Settings.",
    "model_not_configured": "The AI gateway is not set up. Set the gateway endpoint, key and model in Settings.",
    "model_unreachable": "The AI gateway cannot be reached. Check the address and that it is running.",
    "model_missing": "The gateway does not offer the configured model. Start it in the portal and grant it to this user.",
    "model_unauthorized": "The gateway refused the API key. Check the key and that its user has the model.",
    "model_rate_limited": "The gateway's rate limit or quota is used up. Try again later.",
    "model_timeout": "The AI gateway took too long to answer.",
    "model_unavailable": "The AI gateway is not answering right now (it returned 502, 503 or 504).",
    "model_error": "The AI gateway reported an error.",
    "model_bad_reply": "The model's reply could not be understood. Try again.",
    "busy": "This is still being processed.",
    "internal_error": "Something went wrong. Try again.",
}


def message(code: str, extra: Mapping[str, str] | None = None) -> str:
    """A module's own wording in `extra` comes first."""
    return {**MESSAGES, **(extra or {})}.get(code, MESSAGES["internal_error"])


class Rejected(Exception):
    """A request that cannot be carried out: a code, or messages per form field."""

    def __init__(self, code: str = "invalid", errors: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.code, self.errors = code, errors or {}
