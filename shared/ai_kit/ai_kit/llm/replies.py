"""Making sense of a model's reply: the JSON inside it, and what was wrong with it, without repeating its words."""

import json

from pydantic import BaseModel, ValidationError


def json_text(content: str) -> str:
    """The JSON object in a reply that may be wrapped in a code fence or in a sentence."""
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0].strip()
    if not text.startswith("{"):
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    return text


def problems(error: ValidationError) -> str:
    """Where the reply went wrong and how, never what it said: replies can repeat the email."""
    found = [f"{'.'.join(map(str, item['loc'])) or 'reply'}: {item['type']}" for item in error.errors()[:10]]
    return "; ".join(found)


def correction(error: ValidationError, strict_schema: dict) -> str:
    return (f"Your last reply could not be used ({problems(error)}). Reply again with only one JSON object, "
            "with no other text and no code fence, that matches this JSON schema exactly: "
            f"{json.dumps(strict_schema, separators=(',', ':'))}")


def parse(schema: type[BaseModel], content: str) -> BaseModel:
    return schema.model_validate_json(json_text(content))
