"""Writes a made-up Thunderbird profile under a pretend home folder, to try the companion app without real mail.

    python scripts/e2e/make_profile.py /tmp/pretend-home
"""

import os
import sys
import time
from email.utils import formatdate
from pathlib import Path

INBOX = [("refund", "Refund from my computer", "ann@home.test", "I want my money back."),
         ("lunch", "Lunch", "ann@home.test", "Unmatched words.")]
SENT = [("reply", "Re: Refund from my computer", "reader@example.com", "I will refund you by Friday.")]


def mbox(path: Path, messages: list[tuple[str, str, str, str]], to: str) -> None:
    text = "".join(f"From - {time.asctime()}\nX-Mozilla-Status: 0001\nMessage-ID: <{key}@home.test>\n"
                   f"From: {sender}\nTo: {to}\nSubject: {subject}\nDate: {formatdate(localtime=True)}\n\n{body}\n\n"
                   for key, subject, sender, body in messages)
    path.write_text(text)
    os.utime(path, (time.time() - 3600,) * 2)  # the app leaves a file that was just written alone


def main(home: str) -> None:
    profile = Path(home) / ".thunderbird" / "made-up.default"
    account = profile / "Mail" / "mail.home.test"
    account.mkdir(parents=True)
    (profile / "prefs.js").write_text('user_pref("mail.server.server1.directory-rel", "[ProfD]Mail/mail.home.test");\n'
                                      'user_pref("mail.server.server1.name", "reader@example.com");\n')
    mbox(account / "Inbox", INBOX, "reader@example.com")
    mbox(account / "Sent", SENT, "ann@home.test")
    (account / "Trash").write_text("From - x\nSubject: never offered\n\nx\n")


if __name__ == "__main__":
    main(sys.argv[1])
