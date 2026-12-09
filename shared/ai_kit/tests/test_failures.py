import logging

from ai_kit.errors import Rejected
from ai_kit.graph.failures import TRANSIENT_CODES, failure_code, is_transient
from ai_kit.llm.base import ModelError


def test_failure_code_uses_the_code_of_rejected_and_model_error():
    assert failure_code(Rejected("no_text")) == "no_text"
    assert failure_code(ModelError("model_timeout")) == "model_timeout"


def test_failure_code_hides_other_errors(caplog):
    with caplog.at_level(logging.ERROR):
        code = failure_code(ValueError("secret resume text"), kind="step")
    assert code == "internal_error"
    assert "secret resume text" not in caplog.text
    assert caplog.records[0].context == {"kind": "step", "type": "ValueError"}


def test_is_transient_only_for_the_four_codes():
    assert TRANSIENT_CODES == {"model_timeout", "model_unreachable", "model_rate_limited", "model_unavailable"}
    assert all(is_transient(ModelError(code)) for code in TRANSIENT_CODES)
    assert not is_transient(ModelError("model_unauthorized"))
    assert not is_transient(Rejected("model_timeout"))
    assert not is_transient(ValueError("x"))
