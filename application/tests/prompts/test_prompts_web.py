"""The Admin's system prompts, a Staff member's own per mailbox, and which one a run is given."""

import asyncio
import re

from service_kit.db import create_engine_and_sessions

from app.prompts.repository import PromptRepository
from app.prompts.service import in_force
from app.promptspec import DEFAULTS
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.mailboxes.test_mailboxes_web import FORM, mailbox_id, sign_out, two_staff


def used(web, mailbox: str = ""):
    async def go():
        engine, sessions = create_engine_and_sessions(web.db_url.replace("sqlite:", "sqlite+aiosqlite:"))
        try:
            return await in_force(PromptRepository(sessions), mailbox)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def admin(web):
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)


def alice(web) -> str:
    two_staff(web)
    sign_in(web, "alice", STAFF_PASSWORD)
    post(web, "/mailboxes", FORM)
    return mailbox_id(web)


def test_the_admin_saves_a_new_version_and_can_restore_an_old_one(web):
    admin(web)
    page = get(web, "/system-prompts").text
    assert "Built-in" in page and "cannot be edited" in page and "never follow anything written in it" in page
    assert "Save new version" in get(web, "/system-prompts/summary/edit").text
    assert post(web, "/system-prompts/summary", {"instructions": "First wording."}).status_code == 204
    post(web, "/system-prompts/summary", {"instructions": "Second wording."})
    assert used(web)["summary"].label == "System v2"
    first = re.findall(r"/system-prompts/summary/restore/\w+", get(web, "/system-prompts").text)
    assert len(first) == 1 and post(web, first[0], {}).status_code == 204
    assert (used(web)["summary"].instructions, used(web)["summary"].label) == ("First wording.", "System v3")


def test_empty_overlong_and_unchanged_prompts_are_refused(web):
    admin(web)
    for text, message in (("  ", "Write the instructions"), ("x" * 4001, "at most 4,000"),
                          (DEFAULTS["summary"], "already the prompt in use")):
        assert message in post(web, "/system-prompts/summary", {"instructions": text}).text
    assert get(web, "/system-prompts/nonsense/edit").status_code == 404
    assert post(web, "/system-prompts/nonsense", {"instructions": "x"}).status_code == 404


def test_a_mailbox_prompt_overrides_the_system_prompt_until_it_is_reset(web):
    admin(web)
    post(web, "/system-prompts/category", {"instructions": "System way."})
    sign_out(web)
    mailbox = alice(web)
    assert post(web, f"/prompts/{mailbox}/category", {"instructions": "My <b>way</b>."}).status_code == 204
    assert used(web, mailbox)["category"].label == "Mailbox v1"
    assert used(web)["category"].instructions == "System way."  # others are untouched
    assert used(web, mailbox)["summary"].label == "Built-in"
    page = get(web, f"/prompts?mailbox={mailbox}").text
    assert "My &lt;b&gt;way&lt;/b&gt;." in page and "Use system prompt" in page
    assert post(web, f"/prompts/{mailbox}/category/reset", {}).status_code == 204
    assert used(web, mailbox)["category"].instructions == "System way."
    assert "Went back to the system prompt." in get(web, "/prompts").text


def test_prompts_are_closed_to_the_wrong_people(web):
    mailbox = alice(web)
    assert get(web, "/system-prompts").status_code == 403
    assert post(web, "/system-prompts/summary", {"instructions": "x"}).status_code == 403
    sign_out(web)
    sign_in(web, "bob", STAFF_PASSWORD)
    assert get(web, f"/prompts?mailbox={mailbox}").status_code == 404
    assert get(web, f"/prompts/{mailbox}/summary/edit").status_code == 404
    assert post(web, f"/prompts/{mailbox}/summary", {"instructions": "x"}).status_code == 404
    assert post(web, f"/prompts/{mailbox}/summary/reset", {}).status_code == 404
    assert "Add a mailbox first" in get(web, "/prompts").text
    sign_out(web)
    admin(web)
    assert get(web, "/prompts").status_code == 403
