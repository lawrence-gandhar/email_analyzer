"""Create .env from .env.example with random secrets. Never overwrites an existing file."""

import base64
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GENERATORS = {
    "ADMIN_PASSWORD": lambda: secrets.token_urlsafe(18),
    "POSTGRES_PASSWORD": lambda: secrets.token_hex(16),
    "SECRET_KEY": lambda: secrets.token_urlsafe(48),
    "ENCRYPTION_KEY": lambda: base64.b64encode(secrets.token_bytes(32)).decode(),
    "REDIS_PASSWORD": lambda: secrets.token_urlsafe(24),
}


def render(example: str) -> str:
    lines = []
    for line in example.splitlines():
        name, separator, _ = line.partition("=")
        lines.append(f"{name}={GENERATORS[name]()}" if separator and name in GENERATORS else line)
    return "\n".join(lines) + "\n"


def main(target: Path) -> int:
    try:
        # Created readable by the owner only; fails if the file already exists.
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"{target} already exists; left unchanged.")
        return 1
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(render((ROOT / ".env.example").read_text(encoding="utf-8")))
    print(f"Created {target}. The admin login is inside it.")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".env"))
