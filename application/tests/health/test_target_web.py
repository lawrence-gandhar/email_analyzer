"""A client's own reply target: Management sets it on the client's page, Staff only read it."""

import asyncio

from tests.conftest import ADMIN_PASSWORD, ADMIN_USERNAME, STAFF_PASSWORD, get, post, sign_in
from tests.health.test_web import world  # noqa: F401  (a fixture)
from tests.mailboxes.test_mailboxes_web import sign_out


def hours(web):
    return asyncio.run(web.app.state.settings_service.client_hours())


def test_management_sets_and_clears_a_clients_own_target_and_it_is_logged(web, world):  # noqa: F811
    sign_in(web, "mia", STAFF_PASSWORD)
    page = get(web, "/insights/clients/acme.com").text
    assert 'name="reply_hours"' in page and "general target of 24 h" in page
    assert post(web, "/insights/clients/acme.com", {"reply_hours": "2"}).status_code == 204
    assert hours(web) == {"acme.com": 2}
    page = get(web, "/insights/clients/acme.com").text
    assert 'value="2"' in page and "within 2 h" in page
    assert post(web, "/insights/clients/acme.com", {"reply_hours": ""}).status_code == 204
    assert hours(web) == {}
    sign_out(web)
    sign_in(web, ADMIN_USERNAME, ADMIN_PASSWORD)
    assert "Changed a client&#39;s reply target" in get(web, "/audit").text


def test_a_value_that_is_not_hours_is_refused(web, world):  # noqa: F811
    sign_in(web, "mia", STAFF_PASSWORD)
    for bad in ("0", "soon", "100000"):
        assert "number of hours" in post(web, "/insights/clients/acme.com", {"reply_hours": bad}).text, bad
    assert hours(web) == {}
    assert post(web, "/insights/clients/nobody.com", {"reply_hours": "2"}).status_code == 404


def test_staff_read_the_target_and_cannot_set_it(web, world):  # noqa: F811
    asyncio.run(web.app.state.settings_service.set_client_hours("boss", "acme.com", 6))
    sign_in(web, "alice", STAFF_PASSWORD)
    page = get(web, "/clients/acme.com").text
    assert "6 h" in page and 'name="reply_hours"' not in page
    assert post(web, "/insights/clients/acme.com", {"reply_hours": "2"}).status_code == 403
    assert hours(web) == {"acme.com": 6}
