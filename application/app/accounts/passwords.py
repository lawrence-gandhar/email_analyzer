"""Passwords: only a scrypt hash is ever stored."""

import hashlib
import hmac
import secrets
import string

N, R, P = 16384, 8, 1
SALT_BYTES = 16
LENGTH = 12
# Without the characters people misread: zero and O, one, l and I.
ALPHABET = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    return f"scrypt${N}${R}${P}${salt.hex()}${_scrypt(password, salt, N, R, P).hex()}"


def password_matches(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        found = _scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p))
        return hmac.compare_digest(found, bytes.fromhex(digest))
    except ValueError:
        return False


def generate_password() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
