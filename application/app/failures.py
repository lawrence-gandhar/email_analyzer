"""A failure code in words, for when nothing more is known about what happened."""

WORDS = {
    "model_bad_reply": "the model gave an unusable answer",
    "model_error": "the model server reported an error",
    "model_keys_unreadable": "the stored gateway key cannot be read",
    "model_missing": "the model or its address was not found",
    "model_not_configured": "the model server is not set up",
    "model_rate_limited": "the model server is limiting requests",
    "model_timeout": "the model did not answer in time",
    "model_unauthorized": "the model server refused the key",
    "model_unavailable": "the model server is unavailable",
    "model_unreachable": "the model server could not be reached",
    "internal_error": "something unexpected went wrong",
}


def explain(code: str, detail: str = "") -> str:
    if detail and code == "internal_error":
        return f"{WORDS[code]} ({detail})"
    return detail or WORDS.get(code, code or "it failed")
