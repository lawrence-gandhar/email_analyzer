"""End-to-end check against a running test stack (see compose.test.yaml): mail in, results out.

    python scripts/e2e/check.py            # uses ADMIN_USERNAME / ADMIN_PASSWORD from the environment or .env
"""

import os
import re
import smtplib
import sys
import time
from email.message import EmailMessage
from pathlib import Path

import httpx

BASE = os.environ.get("E2E_BASE", "http://127.0.0.1:8000")


def env(name: str) -> str:
    if name in os.environ:
        return os.environ[name]
    for line in Path(".env").read_text().splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1]
    sys.exit(f"{name} is not set")


def send(subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = "bob@customer.test", "reader@example.com", subject
    message.set_content(body)
    with smtplib.SMTP("127.0.0.1", 3025) as smtp:
        smtp.send_message(message)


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
        print("OK: 2 matching emails read (1 analyzed, 1 failed), 1 skipped by the rule.")


if __name__ == "__main__":
    main()
