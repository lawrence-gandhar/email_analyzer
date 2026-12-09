import asyncio

import httpx
import pytest
from pydantic import BaseModel

from ai_kit.llm.base import ModelError
from ai_kit.llm.live import GatewayConfig, LiveGatewayClient


class Answer(BaseModel):
    word: str


def config(**changes) -> GatewayConfig:
    values = dict(url="http://one:8000", key="the-key", model="model-a", timeout=5)
    return GatewayConfig(**{**values, **changes})


def reply(request):
    return httpx.Response(200, json={"choices": [{"message": {"content": '{"word": "hi"}'}}]})


def test_a_changed_config_is_used_on_the_next_call():
    seen = []

    def handler(request):
        seen.append((str(request.url.host), request.read().decode()))
        return reply(request)

    current = [config()]
    live = LiveGatewayClient(lambda: current[0], httpx.MockTransport(handler))
    asyncio.run(live.generate("s", "u", Answer))
    current[0] = config(url="http://two:8000", model="model-b")
    asyncio.run(live.generate("s", "u", Answer))
    assert seen[0][0] == "one" and "model-a" in seen[0][1]
    assert seen[1][0] == "two" and "model-b" in seen[1][1]


def test_an_unchanged_config_reuses_the_client():
    live = LiveGatewayClient(lambda: config(), httpx.MockTransport(reply))
    first = live._current()
    assert live._current() is first


def test_unreadable_keys_raise_their_own_code():
    live = LiveGatewayClient(lambda: config(key="", keys_unreadable=True),
                             httpx.MockTransport(reply))
    for call in (live.generate("s", "u", Answer), live.check()):
        with pytest.raises(ModelError) as raised:
            asyncio.run(call)
        assert raised.value.code == "model_keys_unreadable"


def test_the_message_exists():
    from ai_kit.errors import MESSAGES
    assert MESSAGES["model_keys_unreadable"] == "The stored API key cannot be read. Enter them again in Settings."


def test_repr_omits_the_key():
    text = repr(config(key="secret-key"))
    assert "secret-key" not in text
    assert "http://one:8000" in text


def test_a_key_only_change_rebuilds_the_client():
    seen = []

    def handler(request):
        seen.append(request.headers["authorization"])
        return reply(request)

    current = [config()]
    live = LiveGatewayClient(lambda: current[0], httpx.MockTransport(handler))
    asyncio.run(live.generate("s", "u", Answer))
    current[0] = config(key="new-key")
    asyncio.run(live.generate("s", "u", Answer))
    assert seen == ["Bearer the-key", "Bearer new-key"]
