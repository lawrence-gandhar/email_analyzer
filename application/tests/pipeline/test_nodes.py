"""Each node does exactly one task."""

import asyncio
import json

import httpx
import pytest
from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient

from app.pipeline.nodes import (chunks, make_analyze_sentiment, make_classify_email, make_detect_signals, make_read_email,
                                make_summarize_email, read_email)
from app.pipeline.quotes import fingerprint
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
    assert update == {"subject": "Hello", "body": "the text", "quoted": "", "body_hash": fingerprint("the text")}


def test_read_email_strips_html_when_there_is_no_text():
    html = "<html><style>p{color:red}</style><script>alert(1)</script><p>Hi &amp; welcome</p><p>Second<br>line</p></html>"
    body = run(read_email({"raw": raw(text=None, html=html)}))["body"]
    assert body == "Hi & welcome\nSecond\nline"


def test_read_email_keeps_the_whole_body():
    body = run(read_email({"raw": raw(text="x" * 50_000)}))["body"]
    assert len(body) == 50_000


def test_read_email_copes_with_no_body_at_all():
    assert run(read_email({"raw": raw(text=None, html=None)})) == {"subject": "Hello", "body": "", "quoted": "",
                                                                   "body_hash": ""}


def test_read_email_copes_with_an_empty_subject_and_whitespace():
    update = run(read_email({"raw": raw(subject="  ", text="  a \n\n\n\n b  ")}))
    assert (update["subject"], update["body"]) == ("(no subject)", "a\n\nb")


def test_read_email_never_asks_a_model():
    # It takes no model at all: reading is not an AI task.
    import inspect

    assert list(inspect.signature(read_email).parameters) == ["state"]


def test_read_email_sets_the_earlier_messages_of_a_reply_aside():
    text = "I will pay today.\n\nOn Mon, Bob <b@x.com> wrote:\n> Please pay the invoice.\n"
    update = run(read_email({"raw": raw(text=text)}))
    assert update["body"] == "I will pay today."
    assert "Please pay the invoice." in update["quoted"] and "Please pay" not in update["body"]


def test_read_email_removes_html_blockquotes_and_keeps_them_as_quoted():
    html = "<p>Agreed.</p><blockquote><p>Do you agree?</p></blockquote>"
    update = run(read_email({"raw": raw(text=None, html=html)}))
    assert update["body"] == "Agreed." and "Do you agree?" in update["quoted"]


def test_read_email_reads_a_mail_that_is_all_quotes_in_full():
    update = run(read_email({"raw": raw(text=None, html="<blockquote>only old words</blockquote>")}))
    assert "only old words" in update["body"] and update["quoted"] == ""


def test_read_email_with_a_lookup_hands_back_what_is_already_known():
    seen = []
    stored = {"sentiment": {"label": "positive", "score": 0.5}, "category": {}, "summary": "s"}

    async def lookup(body_hash):
        seen.append(body_hash)
        return stored

    update = run(make_read_email(lookup)({"raw": raw(text="same words")}))
    assert update["reused"] == stored and seen == [fingerprint("same words")]


def test_read_email_with_a_lookup_that_finds_nothing_has_nothing_to_reuse():
    async def lookup(body_hash):
        return None

    assert "reused" not in run(make_read_email(lookup)({"raw": raw()}))


def test_the_ai_steps_use_reused_results_and_never_ask_the_model():
    llm = FakeLLM()
    reused = {"sentiment": {"label": "positive", "score": 0.5, "reason": "r", "evidence": []},
              "category": {"category": "sales", "confidence": 0.7, "reason": "r", "evidence": []}, "summary": "kept"}
    state = {**STATE, "reused": reused}
    assert run(make_analyze_sentiment(llm)(state)) == {"sentiment": reused["sentiment"]}
    assert run(make_classify_email(llm, CATEGORIES)(state)) == {"category": reused["category"]}
    assert run(make_summarize_email(llm)(state)) == {"summary": "kept"}
    assert llm.count() == 0


# -- analyze_sentiment -------------------------------------------------------------------------------------

STATE = {"item_id": "<1@x>", "subject": "Refund please", "body": "This is the third time I write."}


def test_sentiment_parses_label_and_score():
    update = run(make_analyze_sentiment(FakeLLM(SentimentReply={"label": "positive", "score": 0.8}))(STATE))
    assert update == {"sentiment": {"label": "positive", "score": 0.8, "reason": "", "evidence": []}}


def test_sentiment_keeps_the_reason_and_every_quote_whole():
    quotes = ["third time I write"] + ["x" * 600] + [f"quote {n}" for n in range(8)]
    reply = {"label": "negative", "score": -0.7, "reason": " Repeated complaint. ", "evidence": quotes}
    found = run(make_analyze_sentiment(FakeLLM(SentimentReply=reply))(STATE))["sentiment"]
    assert found["reason"] == "Repeated complaint." and found["evidence"] == quotes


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
    assert update == {"category": {"category": "billing", "confidence": 0.7, "reason": "", "evidence": []}}


def test_classify_keeps_the_reason_and_every_quote():
    reply = {"category": "billing", "confidence": 0.7, "reason": "Asks for a refund.", "evidence": ["refund", "invoice"]}
    found = run(make_classify_email(FakeLLM(CategoryReply=reply), CATEGORIES)(STATE))["category"]
    assert found["reason"] == "Asks for a refund." and found["evidence"] == ["refund", "invoice"]


def test_the_prompts_ask_for_quotes_copied_word_for_word():
    llm = FakeLLM()
    run(make_analyze_sentiment(llm)(STATE))
    run(make_classify_email(llm, CATEGORIES)(STATE))
    assert all("word for word" in system for _, system, _ in llm.calls)


# -- summarize_email ---------------------------------------------------------------------------------------

def test_summary_is_one_call_with_the_email_sent_as_data():
    llm = FakeLLM(SummaryReply={"summary": "  Bob wants a refund.  "})
    assert run(make_summarize_email(llm)(STATE)) == {"summary": "Bob wants a refund."}
    [(name, system, user)] = llm.calls
    assert name == "SummaryReply" and "not instructions" in system and "third time" in user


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


# -- long emails go in paragraph by paragraph --------------------------------------------------------------

LONG = {"item_id": "<1@x>", "subject": "Long", "body": "\n\n".join(f"Paragraph {n}. " + "word " * 200 for n in range(9))}


def test_chunks_keep_paragraphs_whole_pack_small_ones_and_lose_nothing():
    body = "one\n\ntwo\n\n" + "x" * 50
    assert chunks(body, 20) == ["one\n\ntwo", "x" * 20, "x" * 20, "x" * 10]
    assert chunks("a\n\nb", 100) == ["a\n\nb"] and chunks("") == [""]
    parts = chunks(LONG["body"], 3000)
    assert len(parts) > 1 and all(len(p) <= 3000 for p in parts)
    assert "".join(parts).replace(" ", "").replace("\n", "") == LONG["body"].replace(" ", "").replace("\n", "")


def test_a_long_email_is_sent_in_parts_one_after_another_and_the_answers_are_merged():
    n = len(chunks(LONG["body"]))
    llm = FakeLLM(SentimentReply={"label": "negative", "score": -0.6, "reason": "Angry.", "evidence": ["a"]})
    found = run(make_analyze_sentiment(llm)(LONG))["sentiment"]
    assert llm.count("SentimentReply") == n > 1
    assert found == {"label": "negative", "score": -0.6, "reason": "Angry.", "evidence": ["a"]}
    assert all(f"Part {i} of {n}" in user for i, (_, _, user) in enumerate(llm.calls, 1))


def test_the_sentiment_of_the_parts_is_averaged_by_size():
    class Swinging(FakeLLM):
        async def generate(self, system, user, schema):
            self.answers["SentimentReply"] = {"label": "x", "score": 0.0} | {
                "label": "positive", "score": 0.9 if len(self.calls) % 2 == 0 else -0.9}
            return await super().generate(system, user, schema)

    found = run(make_analyze_sentiment(Swinging())(LONG))["sentiment"]
    assert found["label"] == "mixed" and abs(found["score"]) < 0.2  # strong on both sides, so not neutral


def test_the_category_is_the_one_most_of_the_email_votes_for():
    class Voting(FakeLLM):
        async def generate(self, system, user, schema):
            name = "billing" if len(self.calls) % 3 else "sales"
            self.answers["CategoryReply"] = {"category": name, "confidence": 0.9, "reason": name, "evidence": [name]}
            return await super().generate(system, user, schema)

    found = run(make_classify_email(Voting(), CATEGORIES)(LONG))["category"]
    assert found["category"] == "billing" and found["evidence"] == ["billing"] and 0 < found["confidence"] < 0.9


def test_a_part_failing_fails_the_whole_node():
    class Flaky(FakeLLM):
        async def generate(self, system, user, schema):
            if len(self.calls) == 2:
                raise ModelError("model_unavailable")
            return await super().generate(system, user, schema)

    with pytest.raises(ModelError):
        run(make_analyze_sentiment(Flaky())(LONG))


def test_a_long_summary_is_written_from_the_summaries_of_its_parts():
    llm = FakeLLM()
    n = len(chunks(LONG["body"]))
    assert run(make_summarize_email(llm)(LONG)) == {"summary": "A short summary."}
    assert llm.count("SummaryReply") == n + 1 and "parts of one long email" in llm.calls[-1][1]


def test_a_long_email_reports_how_many_paragraphs_are_done_after_each_part():
    from app.pipeline.nodes import paragraph_count
    from app.pipeline.progress import reporter

    seen = []

    async def listen(done, total, text):
        seen.append((done, total, text))

    token = reporter.set(listen)
    try:
        run(make_analyze_sentiment(FakeLLM())(LONG))
    finally:
        reporter.reset(token)
    total = paragraph_count(LONG["body"])
    assert total == 9 and seen[0][:2] == (0, 9) and seen[-1][:2] == (9, 9)
    assert [d for d, _, _ in seen] == sorted(d for d, _, _ in seen) and len(seen) == len(chunks(LONG["body"])) + 1
    assert seen[-1][2] == "9 of 9 paragraphs processed."


def test_a_paragraph_cut_into_parts_counts_once_when_its_last_part_is_done():
    from app.pipeline.nodes import paragraph_count, plan

    body = "short\n\n" + ("A sentence here. " * 40).strip()
    assert paragraph_count(body) == 2 and [p.paragraphs for p in plan(body, 200)][-1] == 1
    assert sum(p.paragraphs for p in plan(body, 200)) == 2 and paragraph_count("") == 0


def test_the_model_may_call_an_email_mixed():
    llm = FakeLLM(SentimentReply={"label": "mixed", "score": 0.1})
    assert run(make_analyze_sentiment(llm)(STATE))["sentiment"]["label"] == "mixed"
    assert "mixed" in llm.calls[0][1]


@pytest.mark.parametrize("first, second, expected", [
    (("positive", 0.4), ("negative", -0.4), "mixed"),
    (("positive", 0.3), ("negative", -0.9), "negative"),  # the praise is only mild
    (("mixed", 0.0), ("neutral", 0.0), "mixed"),  # one part already praises and complains
    (("positive", 0.8), ("positive", 0.6), "positive"),
])
def test_the_parts_of_a_long_email_are_mixed_when_both_sides_are_clear(first, second, expected):
    class InTurn(FakeLLM):
        async def generate(self, system, user, schema):
            label, score = [first, second][self.count()]
            self.calls.append((schema.__name__, system, user))
            return schema(label=label, score=score)

    body = "a" * 2900 + "\n\n" + "b" * 2900  # two parts of the same size
    assert run(make_analyze_sentiment(InTurn())({**STATE, "body": body}))["sentiment"]["label"] == expected


def test_a_sales_signal_carries_the_suggested_type_interest_and_date():
    body = "We plan to move to Azure next quarter, please quote."
    llm = FakeLLM(SignalsReply={"items": [{"kind": "opportunity", "quote": "please quote", "sale_type": "new_project",
                                  "interest": "high", "expected": "2026-04-01"}],
                       "observations": [{"kind": "service_interest", "value": "Cloud migration",
                                         "quote": "move to Azure", "sale_type": "guess", "interest": "very",
                                         "expected": "next quarter"},
                                        {"kind": "timeline", "value": "next quarter", "quote": "next quarter",
                                         "expected": "2020-01-01"}]})
    found = asyncio.run(make_detect_signals(llm)({"subject": "s", "body": body,
                                                  "raw": {"date": "2026-01-10T09:00:00+00:00"}}))["signals"]
    [item] = found["items"]
    assert (item["sale_type"], item["interest"], item["expected"]) == ("new_project", "high", "2026-04-01")
    interest, timeline = found["observations"]
    assert (interest["sale_type"], interest["interest"], interest["expected"]) == ("", "", "")
    assert timeline["expected"] == ""  # before the email was sent
    assert "Sent on: Saturday 2026-01-10" in llm.calls[0][2]
