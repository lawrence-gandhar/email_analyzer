"""End-to-end check against a running test stack (see compose.test.yaml): mail in, results out.

    python scripts/e2e/check.py            # uses ADMIN_USERNAME / ADMIN_PASSWORD from the environment or .env
"""

import hashlib
import imaplib
import json
import os
import re
import smtplib
import subprocess
import sys
import time
from urllib.parse import unquote
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path

import httpx

BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:8000")
COMPOSE = ("docker", "compose", "-f", "compose.yaml", "-f", "compose.test.yaml")  # COMPOSE_PROJECT_NAME is honoured


def env(name: str) -> str:
    if name in os.environ:
        return os.environ[name]
    for line in Path(".env").read_text().splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1]
    sys.exit(f"{name} is not set")


def send(subject: str, body: str, sender: str = "bob@customer.test") -> str:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = sender, "reader@example.com", subject
    message["Message-ID"] = make_msgid()  # without one an email cannot be fetched again by Analyze again
    message["Date"] = formatdate(localtime=True)  # the mail ledger skips undated mail
    message.set_content(body)
    with smtplib.SMTP("127.0.0.1", 3025) as smtp:
        smtp.send_message(message)
    return message["Message-ID"]


def in_sent(reply_to: str = "", body: str = "") -> None:
    """Make the Sent folder, and with a `body` file a reply in it, as a mail program does."""
    box = imaplib.IMAP4("127.0.0.1", 3143)
    box.login("reader", "readerpw")
    box.create("Sent")
    if body:
        message = EmailMessage()
        message["From"], message["To"] = "reader@example.com", "bob@customer.test"
        message["Subject"], message["Date"] = "Re: Cancelling our refund plan", formatdate(localtime=True)
        message["Message-ID"], message["In-Reply-To"] = make_msgid(), reply_to
        message.set_content(body)
        assert box.append("Sent", None, None, message.as_bytes())[0] == "OK", "FAIL: could not file the reply"
    box.logout()


def token(client: httpx.Client) -> str:
    client.get("/")
    return client.cookies.get("app_csrftoken")


def sign_in(client: httpx.Client, username: str, password: str) -> None:
    client.get("/login")
    reply = client.post("/login", data={"username": username, "password": password,
                                        "_csrf_token": client.cookies.get("app_csrftoken")})
    assert reply.status_code in (200, 204, 303), reply.status_code


def post(client: httpx.Client, path: str, data: dict) -> httpx.Response:
    return client.post(path, data={**data, "_csrf_token": client.cookies.get("app_csrftoken")})


def main() -> None:
    send("Refund for invoice 17", "I want my money back for this invoice.")  # matches, analyzed
    send("BOOM refund please", "The stub gateway fails sentiment for this one.")  # matches, one failed
    send("Newsletter", "Nothing to see here.")  # does not match the rule
    threat = send("Cancelling our refund plan", "Sort the refund or we will cancel our contract.")
    send("Cloud refund and move", "We want to move to the cloud next year.")  # an opportunity
    in_sent()
    suffix = str(int(time.time()))
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as admin, \
            httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as staff:
        sign_in(admin, env("ADMIN_USERNAME"), env("ADMIN_PASSWORD"))
        name = f"e2e{suffix}"
        post(admin, "/staff", {"username": name, "display_name": "E2E", "password": "e2e-password-long"})
        sign_in(staff, name, "e2e-password-long")
        reply = post(staff, "/mailboxes", {"name": "GreenMail", "host": "greenmail", "port": "3143", "security": "none",
                                           "username": "reader", "secret": "readerpw",
                                           "interval_minutes": "15"})
        assert reply.status_code == 204, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", reply.text))[:400]
        mailbox = re.search(r"/mailboxes/([0-9a-f]{32})", staff.get("/mailboxes").text).group(1)
        post(staff, f"/mailboxes/{mailbox}/filters", {"field": "subject", "match": "contains", "value": "refund"})
        assert post(staff, f"/mailboxes/{mailbox}/run", {}).status_code == 200
        for _ in range(60):
            page = staff.get("/results").text
            if "Refund for invoice 17" in page and "BOOM refund please" in page:
                break
            time.sleep(2)
        else:
            sys.exit("FAIL: results did not appear")
        assert "Newsletter" not in page, "FAIL: a non-matching email was read"
        assert "billing" in page and "negative" in page and "Failed" in page, "FAIL: badges missing"
        print("OK: 4 matching emails read (3 analyzed, 1 failed), 1 skipped by the rule.")
        check_failure_shown(staff)
        check_actions(staff)
        check_versions_and_usage(admin, staff, mailbox, name)
        check_observations(staff, mailbox)
        check_loops(staff, mailbox, threat)
        check_clients(admin, staff, f"m{suffix}")
        check_delivery(admin, staff, f"m{suffix}", name)
        check_opportunities(admin, staff, f"m{suffix}")
        check_action_insights(admin, f"m{suffix}")
        check_people(admin, staff, f"m{suffix}")
        check_refetch(staff, mailbox)
        check_dashboards(admin, staff, f"m{suffix}")
        check_narratives(staff)
        check_client_list(staff, mailbox)
        check_ignore_list(staff, mailbox)
        check_local(staff, name)
        check_offboarding(admin, staff, name)  # last: it deletes every account


def check_failure_shown(staff: httpx.Client) -> None:
    """The failed step is told in the bell, its cause is in the run's log, and each email has its status."""
    page = staff.get("/results").text
    assert "ui-status--done" in page and "ui-status--failed" in page, "FAIL: no status icons"
    menu = staff.get("/notifications").text
    assert "Run finished with problems" in menu and "Sentiment failed for 1 email" in menu, "FAIL: not told"
    run_id = re.search(r"/results\?run=([0-9a-f]{32})", menu).group(1)
    assert f"/runs/{run_id}" in staff.get(f"/results?run={run_id}").text, "FAIL: the link does not open the run"
    log = staff.get(f"/runs/{run_id}/stream").text
    assert "the model server answered HTTP 500" in log, "FAIL: the cause is not in the log"
    print("OK: the failed step is notified, linked and explained.")


def run_to_the_end(staff: httpx.Client, mailbox: str) -> None:
    assert post(staff, f"/mailboxes/{mailbox}/run", {}).status_code == 200
    for _ in range(60):
        time.sleep(2)
        page = staff.get("/mailboxes").text
        if "Queued…" not in page and "Running…" not in page:
            return
    sys.exit("FAIL: the run did not end")


def check_client_list(staff: httpx.Client, mailbox: str) -> None:
    """A listed address is read with no rule for it, never while removed, and again once restored."""
    first, meanwhile, after = "Hello from the VIP", "VIP wrote while removed", "VIP wrote after deletion"
    reply = post(staff, "/client-list", {"name": "VIP Ltd", "emails": "carol@vip.test", "amount": "10",
                                         "unit": "minutes"})
    assert reply.status_code == 204, "FAIL: the client was not added"
    send(first, "Could you send us the figures?", "carol@vip.test")
    run_to_the_end(staff, mailbox)
    assert first in staff.get("/results").text, "FAIL: an active client's mail was not read"
    listed = re.search(r"/client-list/([0-9a-f]{32})/remove", staff.get("/clients").text).group(1)
    assert post(staff, f"/client-list/{listed}/remove", {}).status_code == 204, "FAIL: remove"
    assert first not in staff.get("/results").text, "FAIL: a removed client's result is still shown"
    assert "Permanent delete " in staff.get("/clients").text, "FAIL: no timeline"
    send(meanwhile, "Are you there?", "carol@vip.test")
    run_to_the_end(staff, mailbox)
    assert meanwhile not in staff.get("/results").text, "FAIL: a removed client's mail was read"
    assert post(staff, f"/client-list/{listed}/restore", {}).status_code == 204, "FAIL: restore"
    assert first in staff.get("/results").text, "FAIL: the result did not come back"
    run_to_the_end(staff, mailbox)
    assert meanwhile in staff.get("/results").text, "FAIL: mail from the meantime was not caught up"
    assert post(staff, f"/client-list/{listed}/delete", {}).status_code == 204, "FAIL: delete"
    send(after, "Still us.", "carol@vip.test")
    run_to_the_end(staff, mailbox)
    page = staff.get("/results").text
    assert not any(subject in page for subject in (first, meanwhile, after)), "FAIL: deleted data is back"
    print("OK: a client is read by address, removed, restored with what was missed, and deleted for good.")


def check_ignore_list(staff: httpx.Client, mailbox: str) -> None:
    """Stored mail of an ignored sender is deleted after a warning, and no more of it is read."""
    first, after = "Refund offer from the mailer", "Another refund offer from the mailer"
    send(first, "A refund is on offer.", "no-reply@offers.test")
    run_to_the_end(staff, mailbox)
    assert first in staff.get("/results").text, "FAIL: the mail was not read before it was ignored"
    asked = post(staff, "/ignored", {"entries": "offers.test", "patterns": ""}).text
    assert "will permanently delete 1 stored email" in asked, "FAIL: no warning"
    token = re.search(r'name="confirmed" value="([0-9a-f]+)"', asked).group(1)
    saved = post(staff, "/ignored", {"entries": "offers.test", "patterns": "", "confirmed": token})
    assert saved.status_code == 204, "FAIL: the rule was not saved"
    assert first not in staff.get("/results").text, "FAIL: the ignored mail is still shown"
    send(after, "Still a refund.", "no-reply@offers.test")
    run_to_the_end(staff, mailbox)
    page = staff.get("/results").text
    assert first not in page and after not in page, "FAIL: ignored mail was read"
    print("OK: an ignored sender's mail is deleted after a warning and no longer read.")


def check_download(staff: httpx.Client, mailbox: str) -> None:
    """The installer offered beside a Local mailbox is the file in app_downloads. A real release is used as it is;
    without one a made-up installer is put there and removed again."""
    folder = Path("app_downloads")
    made = [] if (folder / "manifest.json").exists() else [folder / "e2e-companion_0.0.1.AppImage",
                                                           folder / "manifest.json"]
    try:
        if made:
            assert not list(folder.glob("*.AppImage")), "FAIL: app_downloads has installers but no manifest"
            made[0].write_bytes(b"a made-up installer")
            subprocess.run([sys.executable, "scripts/companion_manifest.py", str(folder), "--version", "0.0.1"],
                           check=True, capture_output=True)
        release = json.loads((folder / "manifest.json").read_text())
        linux = next(file for file in release["files"] if file["platform"] == "linux")
        panel = staff.get(f"/mailboxes/{mailbox}/companion", headers={"user-agent": "Mozilla/5.0 (X11; Linux x86_64)"})
        assert linux["name"] in panel.text, "FAIL: the Linux installer is not offered"
        got = staff.get(f"/companion-download/{linux['name']}")
        assert hashlib.sha256(got.content).hexdigest() == linux["sha256"], "FAIL: the download is not the file"
        said = httpx.get(f"{BASE}/api/companion/v1/version").json()
        assert said["version"] == release["version"], "FAIL: the app is told another version"
        print("OK: the installer is offered, downloaded intact and its version announced.")
    finally:
        for file in made:
            file.unlink(missing_ok=True)


def check_local(staff: httpx.Client, name: str) -> None:
    """A Local mailbox: the companion app's requests, with nothing pressed in the web application."""
    assert post(staff, "/mailboxes", {"provider_kind": "local", "name": "My computer",
                                      "username": "reader@example.com"}).status_code == 204, "FAIL: no local mailbox"
    row = next(r for r in staff.get("/mailboxes").text.split("<tr>") if "My computer" in r)
    mailbox = re.search(r"/mailboxes/([0-9a-f]{32})", row).group(1)
    check_download(staff, mailbox)
    post(staff, f"/mailboxes/{mailbox}/filters", {"field": "subject", "match": "contains", "value": "refund"})
    received = {"folder": "inbox", "message_id": "<local-1@home.test>", "subject": "Refund from my computer",
                "sender": "ann@home.test", "to": ["reader@example.com"], "date": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
                "text": "I want my money back."}
    sent = received | {"folder": "sent", "message_id": "<local-2@home.test>", "subject": "Lunch",
                       "sender": "reader@example.com", "to": ["ann@home.test"], "text": "Unmatched words."}
    offer = sent | {"message_id": "<local-3@home.test>", "subject": "Refund offer to Ann", "text": "Here is your refund."}
    with httpx.Client(base_url=f"{BASE}/api/companion/v1", timeout=30) as app:
        tokens = app.post("/login", json={"username": name, "password": "e2e-password-long",
                                          "device_name": "E2E laptop", "platform": "linux"}).json()
        app.headers["Authorization"] = f"Bearer {tokens['access_token']}"
        assert "My computer" in app.get("/mailboxes").text, "FAIL: the app does not see the mailbox"
        reply = app.post(f"/mailboxes/{mailbox}/messages", json={"messages": [received, sent, offer]})
        assert reply.json() == {"accepted": 3, "matched": 2, "duplicates": 0}, f"FAIL: {reply.text}"
        assert app.post(f"/mailboxes/{mailbox}/sync/finish", json={"sent": 3, "matched": 2}).status_code == 204
        for _ in range(60):
            page = staff.get("/results").text
            if "Refund from my computer" in page:
                break
            time.sleep(2)
        else:
            sys.exit("FAIL: the uploaded email was not analyzed")
        for _ in range(60):
            if "Refund offer to Ann" in staff.get("/results?show=out").text:
                break
            time.sleep(2)
        else:
            sys.exit("FAIL: the uploaded sent email was not analyzed")
        panel = staff.get(f"/mailboxes/{mailbox}/companion").text
        assert "E2E laptop" in panel and "batch" in panel, "FAIL: the computer or its log is missing"
        revoke = re.search(rf"/mailboxes/{mailbox}/companion/[0-9a-f]{{32}}/revoke", panel).group(0)
        assert post(staff, revoke, {}).status_code == 200, "FAIL: not revoked"
        assert app.get("/mailboxes").status_code == 401, "FAIL: a revoked computer still gets in"
    print("OK: a Local mailbox's mail was analyzed on arrival, logged, and the computer revoked.")


def check_offboarding(admin: httpx.Client, staff: httpx.Client, name: str) -> None:
    page = staff.get("/?days=all").text
    assert "Your email analysis and usage" in page and "Client feeling by month" in page, "FAIL: staff dashboard"

    def total_spend() -> str:
        return re.search(r'Total spend</div><div class="ui-band__value">([^<]+)', admin.get("/?days=all").text).group(1)

    before = total_spend()
    reply = post(admin, "/staff/delete-all", {"confirm": "DELETE"})
    assert reply.status_code in (200, 204), "FAIL: delete all"
    assert total_spend() == before, "FAIL: spend changed when the accounts were deleted"
    assert f"{name} (deleted)" in admin.get("/?days=all").text, "FAIL: deleted spend is not listed"
    assert "No Staff yet" in admin.get("/staff").text, "FAIL: accounts remain"
    assert staff.get("/results", follow_redirects=False).status_code != 200, "FAIL: still signed in"
    print("OK: staff dashboard complete; deleting every account kept the spend.")


def result_ids(staff: httpx.Client, subject: str) -> str:
    """The id of the listed (current) result with this subject."""
    rows = staff.get("/results").text.split("<tr>")
    return next(re.search(r"/results/([0-9a-f]{32})", row).group(1) for row in rows if subject in row)


def check_versions_and_usage(admin: httpx.Client, staff: httpx.Client, mailbox: str, name: str) -> None:
    assert "System v1" in admin.get("/system-prompts").text, "FAIL: the system prompts were not seeded"
    reply = post(admin, "/settings", {"llm_url": "http://stub-gateway:8080/v1/chat/completions", "llm_key": "",
                                      "llm_model": "stub", "max_concurrency": "2",
                                      "categories": "support,sales,billing,spam,other",
                                      "price_input": "2", "price_output": "10",
                                      "own_domains": "example.com"})  # the login "reader" is no address
    assert reply.status_code in (200, 204), "FAIL: prices were not saved"
    subject = "Refund for invoice 17"
    first = result_ids(staff, subject)
    page = staff.get(f"/results/{first}").text
    assert "stub-0601" in page and "400 in, 80 out" in page, "FAIL: model or tokens missing"

    reply = post(staff, f"/prompts/{mailbox}/summary", {"instructions": "Summarize in one sentence."})
    assert reply.status_code in (200, 204), "FAIL: the mailbox prompt was not saved"
    assert post(staff, f"/results/{first}/reanalyze", {}).status_code == 200
    for _ in range(60):
        second = result_ids(staff, subject)
        if second != first:
            break
        time.sleep(2)
    else:
        sys.exit("FAIL: the email was not analyzed again")
    page = staff.get(f"/results/{second}").text
    assert "Mailbox v1" in page and "History" in page and "$0.0016" in page, "FAIL: prompt version or cost missing"
    compared = staff.get(f"/results/{first}/compare", params={"with": second}).text
    assert "System v1" in compared and "Mailbox v1" in compared and "Differs" in compared, "FAIL: no comparison"

    usage = re.search(rf"<td>E2E</td>.*?(/staff/[0-9a-f]{{32}}/usage)", admin.get("/").text, re.S)
    assert usage, "FAIL: no usage link on the dashboard"
    assert "Total spend" in admin.get("/").text and "Total spend" in admin.get(usage.group(1)).text
    assert staff.get(usage.group(1)).status_code == 403, "FAIL: Staff can open the usage page"
    print("OK: versions, history, comparison, mailbox prompt, prices and usage pages.")


def check_observations(staff: httpx.Client, mailbox: str) -> None:
    result = result_ids(staff, "Cancelling our refund plan")
    page = staff.get(f"/results/{result}").text
    assert "Trust concern" in page and "AI suggestion, 80% sure" in page, "FAIL: no observation on the result page"
    observation = re.search(r"/observations/([0-9a-f]{32})/not-real", page).group(1)
    assert "Marked not real" in post(staff, f"/observations/{observation}/not-real", {}).text, "FAIL: not judged"
    assert "Trust concern" not in staff.get("/loops").text, "FAIL: an observation reached the loops queue"
    panel = staff.get(f"/mailboxes/{mailbox}/backfill").text
    assert "Nothing to look back at" in panel, "FAIL: freshly analyzed mail offered for looking back"
    print("OK: an observation is listed and judged, and there is nothing to look back at.")


def check_loops(staff: httpx.Client, mailbox: str, threat: str) -> None:
    queue = staff.get("/loops").text
    first = queue.split("<tbody>")[1].split("</tr>")[0]
    assert "Threatens to cancel" in first and "we will cancel" in first, "FAIL: the threat is not first in the queue"

    in_sent(threat, "Sorry about this. I will send the credit note by Friday.")
    assert post(staff, f"/mailboxes/{mailbox}/run", {}).status_code == 200
    for _ in range(60):
        queue = staff.get("/loops").text
        if "Send the credit note" in queue and "we will cancel" not in queue:
            break
        time.sleep(2)
    else:
        sys.exit("FAIL: the reply did not close the escalation and open the promise")
    assert "You replied" in staff.get("/loops?view=closed").text, "FAIL: the closed loop is not listed"
    ours = staff.get("/results?show=out").text
    assert "Re: Cancelling our refund plan" in ours and "BOOM refund please" not in ours, "FAIL: sent mail not listed"
    clients = staff.get("/clients").text
    assert "customer.test" in clients and "Not enough mail to judge" in clients, "FAIL: no client listed"
    assert "Clients gone quiet" in staff.get("/").text, "FAIL: no dashboard tiles"
    print("OK: the threat ranked first, the reply closed it and its promise was queued; Clients lists the client.")


def check_clients(admin: httpx.Client, staff: httpx.Client, name: str) -> None:
    page = staff.get("/clients/customer.test").text
    assert "Not enough mail" in page and "Timeline" in page, "FAIL: no client page"
    post(admin, "/staff", {"username": name, "display_name": "Lead", "password": "e2e-password-long",
                           "role": "management"})
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as lead:
        sign_in(lead, name, "e2e-password-long")
        assert "/insights/clients/customer.test" in lead.get("/insights/clients").text, "FAIL: no client insights"
        assert "recorded in the audit log" in lead.get("/insights/clients/customer.test").text, "FAIL: no page"
    assert "customer.test" in admin.get("/audit").text, "FAIL: the view was not audited"
    print("OK: the client page for Staff and for Management, whose view is audited.")


def check_delivery(admin: httpx.Client, staff: httpx.Client, lead_name: str, owner: str) -> None:
    promises = staff.get("/delivery?view=promises").text
    assert "Send the credit note" in promises or "credit note by Friday" in promises, "FAIL: no promise listed"
    assert "Replied, not confirmed" in staff.get("/delivery?view=asks").text, "FAIL: the threat has no resolution"
    loop = re.search(r"/loops/([0-9a-f]{32})/assign", staff.get("/loops").text).group(1)
    assert post(staff, f"/loops/{loop}/assign", {"owner": owner}).status_code in (200, 204), "FAIL: no owner"
    assert f'value="{owner}" selected' in staff.get("/loops").text, "FAIL: the owner was not kept"
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as lead:
        sign_in(lead, lead_name, "e2e-password-long")
        assert post(lead, "/insights/clients/customer.test", {"reply_hours": "4"}).status_code in (200, 204)
        assert "own target: 4 h" in lead.get("/insights/clients/customer.test").text, "FAIL: no target of its own"
        assert "recorded in the audit log" in lead.get("/insights/delivery").text, "FAIL: no delivery insights"
    assert "own target: 4 h" in staff.get("/clients/customer.test").text, "FAIL: Staff cannot read the target"
    assert "Viewed the delivery lists" in admin.get("/audit").text, "FAIL: the delivery view was not audited"
    print("OK: delivery pages, an owner, and a client's own reply target.")


def check_opportunities(admin: httpx.Client, staff: httpx.Client, lead_name: str) -> None:
    page = staff.get("/opportunities").text
    assert "customer.test" in page and "Cloud migration" in page and "2027 Q" not in page, "FAIL: no opportunity"
    path = re.search(r'href="(/opportunities/customer\.test\?[^"]+)"', page).group(1).replace("&amp;", "&")
    detail = staff.get(path).text
    assert "move to the cloud" in detail and "New project" in detail, "FAIL: no evidence or suggested type"
    assert post(staff, path, {"action": "won", "reason": "Signed"}).status_code in (200, 204), "FAIL: not closed"
    assert "Signed" in staff.get("/opportunities?view=closed").text, "FAIL: won is not listed"
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as lead:
        sign_in(lead, lead_name, "e2e-password-long")
        assert "recorded in the audit log" in lead.get("/insights/opportunities").text, "FAIL: no insights"
    assert "Viewed the opportunities" in admin.get("/audit").text, "FAIL: the view was not audited"
    print("OK: an opportunity with the suggested type, recorded as won, and read by Management.")


def check_actions(staff: httpx.Client) -> None:
    """Right after the first run: later checks answer the threat and call the concern not real."""
    for _ in range(30):
        page = staff.get("/actions").text  # raised once the run is over
        if "management-level conversation" in page:
            break
        time.sleep(2)
    else:
        sys.exit("FAIL: no next best action")
    assert "we will cancel" in page, "FAIL: the action has no evidence"
    assert "New next best actions" in staff.get("/notifications").text, "FAIL: the owner was not told"
    tab = staff.get("/clients/customer.test?tab=missing").text
    assert "Trust concern" in tab and "What to do next" in tab, "FAIL: no What are we missing tab"
    done = re.search(r"/actions/[0-9a-f]{32}/done", page).group(0)
    assert post(staff, done, {}).status_code in (200, 204), "FAIL: not marked done"
    assert "Done" in staff.get("/actions?view=closed").text, "FAIL: not in the closed list"
    print("OK: a next best action with its evidence, the owner told, and marked done.")


def check_action_insights(admin: httpx.Client, lead_name: str) -> None:
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as lead:
        sign_in(lead, lead_name, "e2e-password-long")
        page = lead.get("/insights/actions?view=closed").text
        assert "recorded in the audit log" in page and "management-level conversation" in page, "FAIL: no insights"
    assert "Viewed the next best actions" in admin.get("/audit").text, "FAIL: the view was not audited"
    print("OK: Management reads the actions, and the view is audited.")


def check_people(admin: httpx.Client, staff: httpx.Client, lead_name: str) -> None:
    page = staff.get("/clients/customer.test?tab=people").text
    found = re.search(r'/contacts/set\?client=customer\.test&(?:amp;)?address=[^"&]+', page)
    assert found and "@customer.test" in page, "FAIL: no contact recorded"
    path = found.group(0).replace("&amp;", "&")
    assert post(staff, path, {"role": "decision_maker"}).status_code in (200, 204), "FAIL: the role was not set"
    assert 'value="decision_maker" selected' in staff.get("/clients/customer.test?tab=people").text, "FAIL: no role"
    assert "not ranked" in staff.get("/team").text, "FAIL: no communication figures"
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as lead:
        sign_in(lead, lead_name, "e2e-password-long")
        assert "recorded in the audit log" in lead.get("/insights/team").text, "FAIL: no team insights"
    assert "Viewed the communication figures" in admin.get("/audit").text, "FAIL: the view was not audited"
    print("OK: a contact with a role set by hand, and communication figures for Staff and Management.")


def check_refetch(staff: httpx.Client, mailbox: str) -> None:
    """Deleted emails are read again at the next run: one of them, then all."""
    invoice, threat = "Refund for invoice 17", "Cancelling our refund plan"
    for path in (f"/results/{result_ids(staff, invoice)}/delete", "/results/clear"):
        assert post(staff, path, {}).status_code in (200, 204), f"FAIL: {path} was refused"
        assert invoice not in staff.get("/results").text, "FAIL: the result was not deleted"
        assert post(staff, f"/mailboxes/{mailbox}/run", {}).status_code == 200
        for _ in range(60):
            page = staff.get("/results").text
            if invoice in page and threat in page:
                break
            time.sleep(2)
        else:
            sys.exit(f"FAIL: deleted emails did not come back after {path}")
    print("OK: deleted and cleared emails are fetched again.")


def check_dashboards(admin: httpx.Client, staff: httpx.Client, lead_name: str) -> None:
    assert "Pending replies" in staff.get("/").text, "FAIL: no new Staff tiles"
    with httpx.Client(base_url=BASE, follow_redirects=True, timeout=30) as lead:
        sign_in(lead, lead_name, "e2e-password-long")
        for view in ("leadership", "business", "delivery"):
            assert "recorded in the audit log" in lead.get(f"/insights/dashboard?view={view}").text, f"FAIL: {view}"
        assert "Unresolved issue rate" in lead.get("/insights/kpis?days=7").text, "FAIL: no KPIs"
        # Built by beat within a quarter of an hour; here the worker is asked at once.
        subprocess.run([*COMPOSE, "exec", "-T", "worker", "celery", "-A", "app.worker:celery_app", "call",
                        "briefing.build_due"], check=True, capture_output=True)
        for _ in range(60):
            page = staff.get("/briefing").text
            if "Client risks" in page:
                break
            time.sleep(2)
        else:
            sys.exit("FAIL: no briefing was built")
        assert "Management attention required" in lead.get("/insights/briefing").text, "FAIL: no shared briefing"
    print("OK: the new tiles, three dashboards, KPIs and a briefing for Staff and Management.")


def check_narratives(staff: httpx.Client) -> None:
    client = re.search(r'href="/clients/([^"?]+)"', staff.get("/clients").text).group(1)
    for kind in ("client_briefing", "follow_up"):
        assert post(staff, f"/prepare/{kind}", {"client": unquote(client)}).status_code in (200, 204), f"FAIL: {kind}"
    page = staff.get(f"/prepare?client={client}").text
    assert "Stub: where things stand." in page and "Stub: cites nothing." not in page, "FAIL: citations not checked"
    assert "Subject: Stub follow-up" in page, "FAIL: no follow-up draft"
    print("OK: a cited briefing and a follow-up draft.")


if __name__ == "__main__":
    main()
