"""The mailbox is only ever read. A provider that learns to change it fails here."""

import ast
from pathlib import Path

PROVIDERS = Path(__file__).resolve().parents[2] / "app" / "mail_providers"
# IMAP and POP3 calls that change a mailbox, as imap_tools, imaplib and poplib name them.
WRITES = {"store", "append", "copy", "move", "delete", "expunge", "flag", "dele", "rset", "uid", "set_flags",
          "create", "rename", "subscribe"}


def calls():
    for path in PROVIDERS.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                yield path.name, node


def test_no_provider_calls_anything_that_writes():
    found = [(name, node.func.attr) for name, node in calls()
             if isinstance(node.func, ast.Attribute) and node.func.attr in WRITES]
    assert not found


def test_imap_reads_leave_mail_unread_and_folders_read_only():
    for name, node in calls():
        keywords = {k.arg: getattr(k.value, "value", None) for k in node.keywords}
        attribute = getattr(node.func, "attr", "")
        if name == "imap.py" and attribute == "fetch" and getattr(node.func.value, "id", "") == "box":
            assert keywords.get("mark_seen") is False, node.lineno
        if name == "imap.py" and attribute == "set" and getattr(node.func.value, "attr", "") == "folder":
            assert keywords.get("readonly") is True, node.lineno
