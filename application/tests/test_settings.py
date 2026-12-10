"""The Admin's Settings page: the AI gateway, concurrency and categories."""

import pytest
import asyncio
import re

from sqlalchemy import create_engine, text

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.test_staff_auth import add_staff

KEY = "sk-live-0123456789abcdef"
FORM = {"llm_url": "http://gateway.example.com", "llm_key": KEY, "llm_model": "big-model", "max_concurrency": "4",
        "categories": "Support, Sales ,billing,support"}


def admin(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)


def test_admin_saves_settings_and_sees_them_again(web):
    admin(web)
    assert post(web, "/settings", FORM).status_code in (200, 204)
    page = get(web, "/settings").text
    assert "http://gateway.example.com" in page and "big-model" in page and "support,sales,billing" in page


def test_the_key_is_sealed_and_never_rendered(web):
    admin(web)
    reply = post(web, "/settings", FORM)
    assert KEY not in reply.text and KEY not in get(web, "/settings").text
    assert "cdef" in get(web, "/settings").text  # only the last four characters
    rows = create_engine(web.db_url).connect().execute(text("select * from app_setting")).fetchall()
    assert rows and not any(KEY in str(value) for row in rows for value in row)


def test_an_empty_key_box_keeps_the_stored_key(web):
    admin(web)
    post(web, "/settings", FORM)
    post(web, "/settings", {**FORM, "llm_key": "", "llm_model": "other"})
    live = asyncio.run(web.app.state.settings_service.live())
    assert live.key == KEY and live.model == "other"


def test_staff_gets_403(web):
    add_staff(web)
    sign_in(web, "sam", STAFF_PASSWORD)
    assert get(web, "/settings").status_code == 403
    assert post(web, "/settings", FORM).status_code == 403


def test_empty_categories_are_rejected_and_nothing_is_saved(web):
    admin(web)
    reply = post(web, "/settings", {**FORM, "categories": " , "})
    assert reply.status_code == 200 and "category" in reply.text.lower()
    live = asyncio.run(web.app.state.settings_service.live())
    assert live.categories == ["support", "sales", "billing", "spam", "other"]  # the defaults still stand


def test_bad_values_are_rejected(web):
    admin(web)
    for bad in ({"max_concurrency": "0"}, {"max_concurrency": "99"}, {"max_concurrency": "x"}, {"llm_url": "ftp://x"}):
        reply = post(web, "/settings", {**FORM, **bad})
        assert reply.status_code == 200 and "invalid-feedback" in reply.text or "is-invalid" in reply.text
    assert asyncio.run(web.app.state.settings_service.live()).model != "big-model"


def test_saved_categories_reach_the_pipeline(web):
    from app.wiring import pipeline_categories

    admin(web)
    post(web, "/settings", {**FORM, "categories": "alpha,beta"})
    live = asyncio.run(web.app.state.settings_service.live())
    assert pipeline_categories(live) == ["alpha", "beta"] and live.max_concurrency == 4


def test_defaults_come_from_the_environment_until_something_is_saved(web, settings):
    live = asyncio.run(web.app.state.settings_service.live())
    assert live.max_concurrency == settings.max_concurrency and live.categories == settings.category_list


def test_settings_changes_are_audited_without_the_key(web):
    admin(web)
    post(web, "/settings", FORM)
    audit = get(web, "/audit").text
    assert "settings" in audit.lower() and KEY not in audit


def test_our_email_domains_are_tidied_and_checked(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert post(web, "/settings", {**FORM, "own_domains": "not a domain"}).status_code == 200
    assert "Enter domains" in post(web, "/settings", {**FORM, "own_domains": "nodot"}).text
    post(web, "/settings", {**FORM, "own_domains": " @Agency.com , agency.co.uk,agency.com"})
    assert 'value="agency.com,agency.co.uk"' in get(web, "/settings").text


def test_the_service_list_is_optional_and_keeps_the_admins_spelling(web):
    admin(web)
    assert asyncio.run(web.app.state.settings_service.live()).services == ()
    post(web, "/settings", {**FORM, "services": " Cyber Security, Cloud hosting ,cyber security,"})
    live = asyncio.run(web.app.state.settings_service.live())
    assert live.services == ("Cyber Security", "Cloud hosting")
    assert 'value="Cyber Security,Cloud hosting"' in get(web, "/settings").text
    # the fixed rules shown with the prompts name them, as the model is told
    assert "Cyber Security, Cloud hosting" in get(web, "/system-prompts").text


def test_the_reply_target_and_score_thresholds_have_defaults_and_are_checked(web):
    def live():
        found = asyncio.run(web.app.state.settings_service.live())
        return found.reply_hours, found.healthy_at, found.attention_at

    admin(web)
    assert live() == (24, 80, 60)
    post(web, "/settings", {**FORM, "reply_hours": "8", "healthy_at": "75", "attention_at": "50"})
    assert live() == (8, 75, 50)
    for bad, message in (({"reply_hours": "0"}, "hours from 1 to 720"), ({"healthy_at": "101"}, "from 1 to 100"),
                         ({"healthy_at": "50", "attention_at": "70"}, "below the Healthy")):
        assert message in post(web, "/settings", {**FORM, **bad}).text, bad
    assert live() == (8, 75, 50)
    post(web, "/settings", {**FORM, "reply_hours": "", "healthy_at": "", "attention_at": ""})
    assert live() == (24, 80, 60)


def test_the_briefing_schedule_is_checked_and_empty_means_daily_at_seven_utc():
    from ai_kit.errors import Rejected

    from app.settings.service import validate

    form = {"llm_url": "", "llm_model": "m", "max_concurrency": "1", "categories": "a"}
    clean = validate(form)
    assert (clean["briefing_frequency"], clean["briefing_hour"], clean["briefing_timezone"]) == ("daily", "7", "UTC")
    kept = validate({**form, "briefing_frequency": "weekly", "briefing_hour": "0", "briefing_timezone": "Asia/Kolkata"})
    assert (kept["briefing_frequency"], kept["briefing_hour"], kept["briefing_timezone"]) == (
        "weekly", "0", "Asia/Kolkata")
    for field, wrong in (("briefing_frequency", "hourly"), ("briefing_hour", "24"), ("briefing_timezone", "Mars/Base")):
        with pytest.raises(Rejected) as refused:
            validate({**form, field: wrong})
        assert field in refused.value.errors, field
