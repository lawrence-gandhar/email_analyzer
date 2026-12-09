"""What the pipeline needs from a model server. Nothing here is specific to one server."""

from typing import Protocol, TypeVar

from pydantic import BaseModel

Reply = TypeVar("Reply", bound=BaseModel)


class ModelError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class LanguageModel(Protocol):
    async def generate(self, system: str, user: str, schema: type[Reply]) -> Reply:
        """Answer in the shape of `schema`."""


class ModelStatus(Protocol):
    async def check(self) -> None:
        """Raise ModelError unless the server answers and has the models."""
