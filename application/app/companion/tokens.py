"""The access token: a signed, short-lived statement of which session is asking."""

import hashlib
import hmac
from datetime import datetime

import jwt

ACCESS_SECONDS = 900
ALGORITHM = "HS256"


def signing_key(secret: str) -> bytes:
    """A key of its own, so a companion token is never accepted anywhere else the secret signs."""
    return hmac.new(secret.encode(), b"companion-jwt", hashlib.sha256).digest()


def issue(device_id: str, key: bytes, now: datetime) -> str:
    issued = int(now.timestamp())
    return jwt.encode({"sub": device_id, "iat": issued, "exp": issued + ACCESS_SECONDS}, key, ALGORITHM)


def read(token: str, key: bytes, now: datetime) -> str | None:
    """The session the token names, or None when it is forged, broken or over."""
    try:
        claims = jwt.decode(token, key, algorithms=[ALGORITHM],
                            options={"require": ["sub", "exp"], "verify_exp": False, "verify_iat": False})
    except jwt.PyJWTError:
        return None
    return str(claims["sub"]) if now.timestamp() < claims["exp"] else None
