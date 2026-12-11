import asyncio
import json
import os

import httpx
import pytest
from pydantic import BaseModel

from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient, _require_everything


class Answer(BaseModel):
    word: str


def client(handler, url="http://gateway:8000/chat/endpoint", key="the-key") -> GatewayClient:
    return GatewayClient(url, key, "chat-model", timeout=5, transport=httpx.MockTransport(handler))


def test_generation_requests_a_fixed_json_shape():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content), path=request.url.path, auth=request.headers["authorization"])
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"word": "hi"}'}}]})

    assert asyncio.run(client(handler).generate("sys", "user", Answer)).word == "hi"
    assert seen["path"] == "/chat/endpoint" and seen["auth"] == "Bearer the-key"
    assert seen["model"] == "chat-model" and seen["temperature"] == 0
    assert seen["response_format"] == {"type": "json_schema", "json_schema": {
        "name": "Answer", "strict": True, "schema": Answer.model_json_schema()}}
    assert seen["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "user"}]


def raising(error):
    def handler(request):
        raise error
    return handler


@pytest.mark.parametrize(("handler", "code"), [
    (raising(httpx.ConnectError("no")), "model_unreachable"),
    (raising(httpx.ReadTimeout("slow")), "model_timeout"),
    (lambda r: httpx.Response(404, json={"error": "model not found"}), "model_missing"),
    (lambda r: httpx.Response(401, json={"error": "bad key"}), "model_unauthorized"),
    (lambda r: httpx.Response(403, json={"error": "not granted"}), "model_unauthorized"),
    (lambda r: httpx.Response(429, json={"error": "quota"}), "model_rate_limited"),
    (lambda r: httpx.Response(500, text="boom"), "model_error"),
    (lambda r: httpx.Response(200, text="<html>"), "model_bad_reply"),
    (lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}), "model_bad_reply"),
    (lambda r: httpx.Response(200, json={"choices": []}), "model_bad_reply"),
])
def test_failures_have_stable_codes(handler, code):
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.code == code


def test_a_missing_key_is_reported_as_not_configured():
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda r: httpx.Response(200), key="").generate("s", "u", Answer))
    assert error.value.code == "model_not_configured"


def test_no_address_is_reported_as_not_configured():
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda r: httpx.Response(200), url="").check())
    assert error.value.code == "model_not_configured"


def test_check_sends_one_small_request_to_the_configured_endpoint():
    seen = []

    def handler(request):
        seen.append((request.method, str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    asyncio.run(client(handler).check())
    assert [(m, u) for m, u, _ in seen] == [("POST", "http://gateway:8000/chat/endpoint")]
    assert seen[0][2]["model"] == "chat-model" and seen[0][2]["max_tokens"] == 1


def test_check_reports_an_unknown_model():
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda r: httpx.Response(404)).check())
    assert error.value.code == "model_missing"


@pytest.mark.skipif(not os.getenv("TEST_LLM_URL"), reason="no gateway address given")
def test_live_gateway():
    live = GatewayClient(os.environ["TEST_LLM_URL"], os.environ["TEST_LLM_KEY"], os.environ["TEST_LLM_MODEL"],
                         timeout=600)
    asyncio.run(live.check())
    assert asyncio.run(live.generate("Reply in JSON.", "Say the word hi.", Answer)).word


class Optional_(BaseModel):
    word: str = ""
    items: list[Answer] = []


def test_every_field_is_required_of_the_model():
    """Fields with defaults may be skipped by the model, which left real CVs almost empty."""
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    asyncio.run(client(handler).generate("s", "u", Optional_))
    schema = seen["response_format"]["json_schema"]["schema"]
    assert schema["required"] == ["word", "items"] and schema["$defs"]["Answer"]["required"] == ["word"]
    assert "default" not in json.dumps(schema)


@pytest.mark.parametrize(("status", "code"), [(502, "model_unavailable"), (503, "model_unavailable"),
                                               (504, "model_unavailable"), (500, "model_error")])
def test_a_gateway_down_for_a_moment_is_a_temporary_failure_but_a_plain_error_is_not(status, code):
    with pytest.raises(ModelError) as error:
        asyncio.run(client(lambda request: httpx.Response(status, json={"error": "x"})).generate("s", "u", Answer))
    assert error.value.code == code


@pytest.mark.parametrize("content", ['```json\n{"word": "hi"}\n```', 'Here you go: {"word": "hi"} Done.',
                                     '  \n{"word": "hi"}\n'])
def test_fenced_or_wrapped_json_is_accepted(content):
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    assert asyncio.run(client(handler).generate("s", "u", Answer)).word == "hi"


def replying(*contents):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": contents[min(len(sent), len(contents)) - 1]}}]})

    return handler, sent


def test_a_reply_that_does_not_fit_is_asked_again_once_with_the_problems_and_the_shape():
    handler, sent = replying('{"word": ["SECRET-VALUE"]}', '{"word": "hi"}')
    assert asyncio.run(client(handler).generate("sys", "user", Answer)).word == "hi"
    assert len(sent) == 2 and sent[1]["messages"][:2] == sent[0]["messages"]
    correction = sent[1]["messages"][-1]
    assert correction["role"] == "user" and "word" in correction["content"] and "string_type" in correction["content"]
    assert json.dumps(_require_everything(Answer.model_json_schema()), separators=(",", ":")) in correction["content"]
    assert "SECRET-VALUE" not in json.dumps(sent[1])  # what the model wrote is never sent back


def test_text_that_is_not_json_is_asked_again_too():
    handler, sent = replying("Sure! The word is hi.", '{"word": "hi"}')
    assert asyncio.run(client(handler).generate("s", "u", Answer)).word == "hi" and len(sent) == 2


def test_two_unusable_replies_fail_after_exactly_two_requests():
    handler, sent = replying("nope", "still nope")
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.code == "model_bad_reply" and len(sent) == 2


def test_other_failures_are_not_asked_again():
    sent = []

    def handler(request):
        sent.append(1)
        return httpx.Response(401, json={})

    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.code == "model_unauthorized" and len(sent) == 1


@pytest.mark.parametrize("handler, detail", [
    (lambda r: httpx.Response(500, text="your email says hello"), "the model server answered HTTP 500"),
    (lambda r: httpx.Response(401), "the model server answered HTTP 401: check the key on Settings"),
    (lambda r: httpx.Response(404), "the model server answered HTTP 404: check the address and model on Settings"),
    (raising(httpx.ReadTimeout("slow")), "no answer after 5 seconds"),
    (raising(httpx.ConnectError("no")), "the model server could not be reached"),
])
def test_failures_say_what_happened(handler, detail):
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.detail == detail


def test_a_reply_in_the_wrong_shape_names_the_fields_only():
    handler = replying('{"label": "secret words"}', '{"label": "secret words"}')[0]
    with pytest.raises(ModelError) as error:
        asyncio.run(client(handler).generate("s", "u", Answer))
    assert error.value.detail.startswith("the reply did not match the expected shape (")
    assert "secret" not in error.value.detail
