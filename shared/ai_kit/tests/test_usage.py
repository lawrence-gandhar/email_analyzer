"""Tokens used are counted for whoever is metering, retries included; an unreported call is said so."""

import asyncio

import httpx
from pydantic import BaseModel

from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient
from ai_kit.llm.usage import metering


class Answer(BaseModel):
    word: str


def client(*replies):
    queue = list(replies)

    def handler(_request):
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(200, json=reply)

    return GatewayClient("http://gateway/v1", "key", "model-a", 5, httpx.MockTransport(handler))


def body(content='{"word": "hi"}', usage=(10, 3)):
    data = {"model": "model-a-0601", "choices": [{"message": {"content": content}}]}
    if usage:
        data["usage"] = {"prompt_tokens": usage[0], "completion_tokens": usage[1]}
    return data


def generate(gateway):
    async def go():
        with metering() as used:
            try:
                await gateway.generate("system", "user", Answer)
            except ModelError:
                pass
        return used

    return asyncio.run(go())


def test_a_call_is_counted_with_the_model_the_gateway_names():
    used = generate(client(body()))
    assert (used.input_tokens, used.output_tokens, used.calls, used.model) == (10, 3, 1, "model-a-0601")
    assert used.complete


def test_the_second_try_after_a_bad_reply_is_counted_too():
    used = generate(client(body("nonsense", (10, 3)), body(usage=(14, 4))))
    assert (used.input_tokens, used.output_tokens, used.calls) == (24, 7, 2)


def test_a_reply_without_usage_makes_the_count_incomplete():
    assert not generate(client(body(usage=None))).complete


def test_a_timed_out_call_makes_the_count_incomplete():
    used = generate(client(httpx.ReadTimeout("slow")))
    assert used.calls == 1 and not used.complete


def test_a_call_outside_any_meter_is_fine():
    assert asyncio.run(client(body()).generate("system", "user", Answer)).word == "hi"
