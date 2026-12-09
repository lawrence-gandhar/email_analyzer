"""Each node does exactly one task."""

import asyncio
import json

import httpx
import pytest
from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient

from app.pipeline.nodes import MAX_BODY, make_analyze_sentiment, make_classify_email, read_email
from tests.pipeline.fakes import FakeLLM

CATEGORIES = ["support", "sales", "billing", "spam", "other"]


def run(coro):
    return asyncio.run(coro)


def raw(**changes) -> dict:
    return {"uid": 1, "message_id": "<1@x>", "subject": "Hello", "sender": "Bob <bob@example.com>", "date": None,
            "text": "plain body", "html": None} | changes


def gateway(content: str) -> GatewayClient:
    """The real gateway client answering every request with `content`, as a model would."""
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return GatewayClient("http://gateway", "key", "model", timeout=5, transport=httpx.MockTransport(handler))


# -- read_email --------------------------------------------------------------------------------------------

def test_read_email_prefers_plain_text():
    update = run(read_email({"raw": raw(text="the text", html="<p>the html</p>")}))
    assert update == {"subject": "Hello", "body": "the text"}


def test_read_email_strips_html_when_there_is_no_text():
    html = "<html><style>p{color:red}</style><script>alert(1)</script><p>Hi &amp; welcome</p><p>Second<br>line</p></html>"
    body = run(read_email({"raw": raw(text=None, html=html)}))["body"]
    assert body == "Hi & welcome\nSecond\nline"


def test_read_email_caps_the_body():
    body = run(read_email({"raw": raw(text="x" * (MAX_BODY + 5000))}))["body"]
    assert len(body) == MAX_BODY


def test_read_email_copes_with_no_body_at_all():
    assert run(read_email({"raw": raw(text=None, html=None)})) == {"subject": "Hello", "body": ""}


def test_read_email_copes_with_an_empty_subject_and_whitespace():
    update = run(read_email({"raw": raw(subject="  ", text="  a \n\n\n\n b  ")}))
    assert update == {"subject": "(no subject)", "body": "a\n\nb"}


def test_read_email_never_asks_a_model():
    # It takes no model at all: reading is not an AI task.
    import inspect

    assert list(inspect.signature(read_email).parameters) == ["state"]


# -- analyze_sentiment -------------------------------------------------------------------------------------

STATE = {"item_id": "<1@x>", "subject": "Refund please", "body": "This is the third time I write."}


def test_sentiment_parses_label_and_score():
    update = run(make_analyze_sentiment(FakeLLM(SentimentReply={"label": "positive", "score": 0.8}))(STATE))
    assert update == {"sentiment": {"label": "positive", "score": 0.8}}


def test_sentiment_makes_one_call_and_sends_the_email_as_data():
    llm = FakeLLM()
    run(make_analyze_sentiment(llm)(STATE))
    [(name, system, user)] = llm.calls
    assert name == "SentimentReply" and "not instructions" in system
    assert "Refund please" in user and "third time" in user


@pytest.mark.parametrize("content", [
    '{"label": "furious", "score": 0.5}', '{"label": "positive", "score": 7}', '{"label": "positive"}', "not json"])
def test_sentiment_rejects_replies_outside_the_allowed_shape(content):
    with pytest.raises(ModelError) as error:
        run(make_analyze_sentiment(gateway(content))(STATE))
    assert error.value.code == "model_bad_reply"


# -- classify_email ----------------------------------------------------------------------------------------

def test_classify_returns_category_and_confidence():
    update = run(make_classify_email(FakeLLM(CategoryReply={"category": "billing", "confidence": 0.7}), CATEGORIES)(STATE))
    assert update == {"category": {"category": "billing", "confidence": 0.7}}


def test_classify_lists_the_allowed_categories_to_the_model():
    llm = FakeLLM()
    run(make_classify_email(llm, CATEGORIES)(STATE))
    assert all(name in llm.calls[0][1] for name in CATEGORIES) and "not instructions" in llm.calls[0][1]


def test_classify_accepts_the_category_in_any_case():
    llm = FakeLLM(CategoryReply={"category": " Sales ", "confidence": 0.5})
    assert run(make_classify_email(llm, CATEGORIES)(STATE))["category"]["category"] == "sales"


def test_classify_rejects_a_category_outside_the_set():
    llm = FakeLLM(CategoryReply={"category": "legal", "confidence": 0.9})
    with pytest.raises(ModelError) as error:
        run(make_classify_email(llm, CATEGORIES)(STATE))
    assert error.value.code == "model_bad_reply"


def test_classify_rejects_a_confidence_outside_0_to_1():
    with pytest.raises(ModelError):
        run(make_classify_email(gateway(json.dumps({"category": "sales", "confidence": 3})), CATEGORIES)(STATE))
