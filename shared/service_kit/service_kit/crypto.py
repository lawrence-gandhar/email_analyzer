"""AES-256-GCM encryption for stored secrets. Each value is bound to one record."""

import base64
import os
from dataclasses import dataclass
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


@dataclass(frozen=True)
class Sealed:
    token: str
    key_id: str


class DecryptionError(Exception):
    pass


class SecretCipher(Protocol):
    def encrypt(self, plain: str, *, context: str) -> Sealed: ...

    def decrypt(self, sealed: Sealed, *, context: str) -> str: ...


class AesGcmCipher:
    def __init__(self, keys: dict[str, bytes], current_key_id: str) -> None:
        self._keys = {key_id: AESGCM(key) for key_id, key in keys.items()}
        self._current = current_key_id

    def encrypt(self, plain: str, *, context: str) -> Sealed:
        nonce = os.urandom(NONCE_BYTES)
        data = self._keys[self._current].encrypt(nonce, plain.encode(), context.encode())
        return Sealed(base64.b64encode(nonce + data).decode(), self._current)

    def decrypt(self, sealed: Sealed, *, context: str) -> str:
        if sealed.key_id not in self._keys:
            raise DecryptionError(f"No key with ID {sealed.key_id}")
        raw = base64.b64decode(sealed.token)
        try:
            plain = self._keys[sealed.key_id].decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], context.encode())
        except InvalidTag:
            raise DecryptionError("Stored value cannot be decrypted with the configured key") from None
        return plain.decode()
