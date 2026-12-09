import pytest
from pydantic import ValidationError

from ai_kit.settings import AISettings

REQUIRED = {"admin_username": "a", "admin_password": "p", "secret_key": "s" * 40, "database_url": "d",
            "redis_url": "r"}


def test_gateway_settings_are_empty_until_supplied():
    settings = AISettings(**REQUIRED)
    assert settings.llm_url == "" and settings.llm_model == "" and settings.llm_key.get_secret_value() == ""


def test_the_key_stays_out_of_repr():
    assert "hunter2" not in repr(AISettings(**REQUIRED, llm_key="hunter2"))


def test_emails_analyzed_at_once_defaults_to_2_and_stays_between_1_and_32():
    assert AISettings(**REQUIRED).max_concurrency == 2
    assert AISettings(**REQUIRED, max_concurrency=32).max_concurrency == 32
    for bad in (0, 33):
        with pytest.raises(ValidationError):
            AISettings(**REQUIRED, max_concurrency=bad)


def test_default_categories():
    assert AISettings(**REQUIRED).category_list == ["support", "sales", "billing", "spam", "other"]


def test_categories_are_trimmed_lowercased_and_deduplicated():
    assert AISettings(**REQUIRED, categories=" Sales, sales ,Other,, ").category_list == ["sales", "other"]


def test_categories_cannot_be_empty():
    with pytest.raises(ValidationError):
        AISettings(**REQUIRED, categories=" , ")
