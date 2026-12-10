"""Every result says which model and prompts made it and what it cost; reruns can be compared."""

import json
from decimal import Decimal

from ai_kit.llm.usage import record

from app.pipeline.repository import ResultRepository
from app.pipeline.service import PipelineService
from app.promptspec import Prompt, built_in
from tests.pipeline.fakes import FakeLLM, failing
from tests.pipeline.fakes_mail import FakeSources, FetchingProvider, mail
from tests.pipeline.test_service import CATEGORIES, chain_mail, run, sessions, stored  # noqa: F401

PRICES = (Decimal("2"), Decimal("10"))  # USD per 1 million tokens


class MeteredLLM(FakeLLM):
    """A fake that reports 100 tokens in and 20 out for every call."""

    def __init__(self, usage: bool = True, **answers) -> None:
        super().__init__(**answers)
        self.usage = usage

    async def generate(self, system, user, schema):
        reply = {"model": "model-a-0601"}
        if self.usage:
            reply["usage"] = {"prompt_tokens": 100, "completion_tokens": 20}
        record(reply)
        return await super().generate(system, user, schema)


def service(sessions, sources, inbox, llm=None, model="model-a", prices=PRICES):
    return PipelineService(sources, ResultRepository(sessions), FetchingProvider(inbox), llm or MeteredLLM(),
                           CATEGORIES, model=model, prices=prices)


def again(sessions, sources, inbox, **kwargs):
    sources.mailbox.last_uid = None
    run(service(sessions, sources, inbox, **kwargs).run_mailbox("m1"))


def test_a_result_records_model_prompts_tokens_and_cost(sessions):
    sources = FakeSources()
    sources.prompt_set = built_in() | {"summary": Prompt("summary", "Say it in French.", "v-9", "Mailbox v2")}
    llm = MeteredLLM()
    run(service(sessions, sources, [mail(1)], llm).run_mailbox("m1"))
    [row] = stored(sessions)
    assert (row.model, row.model_version) == ("model-a", "model-a-0601")
    assert (row.input_tokens, row.output_tokens) == (400, 80)
    assert row.cost == Decimal("0.0016")  # 400 x 2 + 80 x 10, per million
    made = json.loads(row.prompts)
    assert made["categories"] == CATEGORIES
    assert made["tasks"]["summary"]["label"] == "Mailbox v2" and made["tasks"]["summary"]["version_id"] == "v-9"
    assert made["tasks"]["sentiment"]["label"] == "Built-in" and made["tasks"]["sentiment"]["input_tokens"] == 100
    assert any(system.startswith("Say it in French.") for name, system, _ in llm.calls if name == "SummaryReply")


def test_without_prices_there_are_tokens_but_no_money(sessions):
    run(service(sessions, FakeSources(), [mail(1)], prices=(None, None)).run_mailbox("m1"))
    [row] = stored(sessions)
    assert row.input_tokens == 400 and row.cost is None


def test_unreported_tokens_are_unknown_and_never_zero(sessions):
    run(service(sessions, FakeSources(), [mail(1)], MeteredLLM(usage=False)).run_mailbox("m1"))
    [row] = stored(sessions)
    assert row.input_tokens is None and row.output_tokens is None and row.cost is None


def test_a_failed_email_still_counts_what_was_spent_on_it(sessions):
    llm = MeteredLLM(SentimentReply=failing("model_error"))
    run(service(sessions, FakeSources(), [mail(1)], llm).run_mailbox("m1"))
    [row] = stored(sessions)
    assert row.status == "failed" and row.input_tokens >= 400


def test_the_same_text_is_reused_free_only_with_the_same_model_and_prompts(sessions):
    sources, llm = FakeSources(), MeteredLLM()
    run(service(sessions, sources, [chain_mail(1, "Refund me.")], llm).run_mailbox("m1"))
    again(sessions, sources, [chain_mail(2, "Refund me.")], llm=llm)
    first, copy = stored(sessions)
    assert llm.count() == 4 and copy.reused_from == first.uuid
    assert (copy.input_tokens, copy.output_tokens, copy.cost) == (0, 0, 0)
    assert json.loads(copy.prompts)["tasks"]["summary"]["input_tokens"] == 0

    # The same wording saved again as a newer version: reused, and the new version is the one named.
    sources.prompt_set = built_in() | {"summary": Prompt("summary", built_in()["summary"].instructions, "v-3",
                                                         "System v3")}
    again(sessions, sources, [chain_mail(5, "Refund me.")], llm=llm)
    assert llm.count() == 4
    assert json.loads(stored(sessions)[-1].prompts)["tasks"]["summary"]["label"] == "System v3"
    sources.prompt_set = built_in()

    again(sessions, sources, [chain_mail(3, "Refund me.")], llm=llm, model="model-b")
    assert llm.count() == 8
    sources.prompt_set = built_in() | {"category": Prompt("category", "Judge differently.", "v-2", "Mailbox v1")}
    again(sessions, sources, [chain_mail(4, "Refund me.")], llm=llm, model="model-b")
    assert llm.count() == 12
