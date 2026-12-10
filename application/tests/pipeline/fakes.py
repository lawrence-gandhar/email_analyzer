"""A language model that answers from a script and counts how often it is asked."""

from ai_kit.llm.base import ModelError


class FakeLLM:
    """Answers by reply type. `answers` maps a schema name to a dict (or an exception to raise)."""

    def __init__(self, **answers) -> None:
        self.answers = {"SentimentReply": {"label": "negative", "score": -0.6},
                        "CategoryReply": {"category": "support", "confidence": 0.9},
                        "SummaryReply": {"summary": "A short summary."},
                        "SignalsReply": {}, "PromisesReply": {}} | answers
        self.calls: list[tuple[str, str, str]] = []

    async def generate(self, system: str, user: str, schema):
        self.calls.append((schema.__name__, system, user))
        answer = self.answers[schema.__name__]
        if isinstance(answer, Exception):
            raise answer
        return schema(**answer)

    def count(self, schema_name: str | None = None) -> int:
        return len([c for c in self.calls if schema_name in (None, c[0])])


def failing(code: str = "model_error") -> ModelError:
    return ModelError(code)
