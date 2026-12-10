"""The Prepare page: a briefing written from what is stored about one client."""

import pytest
from ai_kit.llm.usage import record

from app.narratives.models import Narrative, NarrativeUsage
from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.dashboards.test_web import world  # noqa: F401  alice's client acme.com, with something of everything
from tests.mailboxes.test_mailboxes_web import sign_out
from tests.pipeline.test_clearing_web import all_of, db


class Model:
    def __init__(self):
        self.asked = []

    async def generate(self, system, user, schema):
        self.asked.append(user)
        record({"usage": {"prompt_tokens": 10, "completion_tokens": 5}})
        said = lambda text, *cites: {"text": text, "cites": list(cites)}
        if schema.__name__ == "FollowUpReply":
            return schema.model_validate({"subject": "Your report", "paragraphs": [
                said("The report is on its way.", 1), said("Invented promise.")]})
        return schema.model_validate({"where_we_stand": [said("The report is overdue.", 1), said("Invented.")],
                                      "to_raise": [], "hypotheses": [said("They may leave.", 2)]})


@pytest.fixture
def model(web):
    found = Model()

    async def ready():
        return found

    web.app.state.narrative_service._model_for = ready
    return found


def as_alice(web):
    sign_in(web, "alice", STAFF_PASSWORD)


def write(web, base="/prepare", kind="client_briefing", client="acme.com"):
    return post(web, f"{base}/{kind}", {"client": client})


def test_the_page_offers_to_write_and_costs_nothing(web, world, model):  # noqa: F811
    as_alice(web)
    page = get(web, "/prepare?client=acme.com")
    assert page.status_code == 200 and "Write it" in page.text and not model.asked
    assert "/prepare?client=acme.com" in get(web, "/clients/acme.com").text


def test_a_briefing_is_written_from_the_clients_facts_with_links(web, world, model):  # noqa: F811
    as_alice(web)
    assert write(web).status_code in (200, 204)
    page = get(web, "/prepare?client=acme.com").text
    assert "The report is overdue." in page and "They may leave." in page and "Invented" not in page
    assert "Possible, not established" in page and 'href="/results/' in page
    facts = model.asked[0]
    for said in ("we will cancel", "report by Monday", "great work", "Cloud"):
        assert said in facts


def test_writing_again_with_nothing_new_asks_nothing(web, world, model):  # noqa: F811
    as_alice(web)
    write(web)
    write(web)
    assert len(model.asked) == 1 and len(all_of(web, NarrativeUsage)) == 1


def test_it_is_marked_out_of_date_once_the_facts_change(web, world, model):  # noqa: F811
    as_alice(web)
    write(web)
    assert "Out of date" not in get(web, "/prepare?client=acme.com").text
    with db(web) as session:
        from app.loops.models import OpenLoop

        for row in session.query(OpenLoop).filter(OpenLoop.loop_kind == "promise"):
            session.delete(row)
        session.commit()
    assert "Out of date" in get(web, "/prepare?client=acme.com").text


def test_a_client_with_no_mail_here_is_not_found(web, world, model):  # noqa: F811
    as_alice(web)
    assert get(web, "/prepare?client=nobody.com").status_code == 404
    assert write(web, client="nobody.com").status_code == 404
    assert write(web, kind="gossip").status_code == 404


def test_management_has_its_own_copy_and_is_audited(web, world, model):  # noqa: F811
    as_alice(web)
    write(web)
    sign_out(web)
    sign_in(web, "mia", STAFF_PASSWORD)
    assert "The report is overdue." not in get(web, "/insights/prepare?client=acme.com").text
    assert write(web, "/insights/prepare").status_code in (200, 204)
    assert 'href="/insights/email/' in get(web, "/insights/prepare?client=acme.com").text
    assert {row.view for row in all_of(web, Narrative)} == {"own", "shared"}
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    audit = get(web, "/audit").text
    assert "Had a narrative written" in audit and "Viewed a client&#39;s narratives" in audit


def test_a_narrative_goes_with_a_mailbox_made_private(web, world, model):  # noqa: F811
    sign_in(web, "mia", STAFF_PASSWORD)
    write(web, "/insights/prepare")
    sign_out(web)
    as_alice(web)
    post(web, f"/mailboxes/{world['alice']}/private", {"private": "1"})
    sign_out(web)
    sign_in(web, "mia", STAFF_PASSWORD)
    assert "The report is overdue." not in get(web, "/insights/prepare?client=acme.com").text


def test_the_admin_and_plain_staff_are_kept_out(web, world, model):  # noqa: F811
    as_alice(web)
    assert get(web, "/insights/prepare?client=acme.com").status_code == 403
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert get(web, "/prepare?client=acme.com").status_code == 403


def test_a_follow_up_is_a_draft_to_copy_and_nothing_is_sent(web, world, model, providers):  # noqa: F811
    as_alice(web)
    connected = len(providers.kinds)
    assert write(web, kind="follow_up").status_code in (200, 204)
    page = get(web, "/prepare?client=acme.com").text
    draft = page[page.index("<textarea"):page.index("</textarea>")]
    assert "Subject: Your report" in draft and "The report is on its way." in draft and "Kind regards" in draft
    assert "Invented" not in page and "data-copy" in page and "never sent" in page
    assert len(providers.kinds) == connected  # the mail server is never gone near
    assert "we will cancel" in model.asked[0] and "great work" not in model.asked[0]  # only what is still open


def test_a_client_named_by_an_address_with_a_plus_is_still_found(web, world, model):  # noqa: F811
    from app.ledger.models import MailMessage

    with db(web) as session:
        for row in session.query(MailMessage):
            row.client = "bo+work@gmail.com"
        session.commit()
    as_alice(web)
    reply = write(web, client="bo+work@gmail.com")
    assert reply.headers.get("hx-redirect", "").endswith("?client=bo%2Bwork@gmail.com")
