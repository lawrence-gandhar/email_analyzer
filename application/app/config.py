"""The application's settings: the Admin login, secrets, the gateway and the pipeline."""

import base64
import binascii

from ai_kit.settings import AISettings
from pydantic import SecretStr, field_validator
from service_kit.config import ConfigError, load, required

__all__ = ["ConfigError", "Settings", "load_settings"]


class Settings(AISettings):
    encryption_key: SecretStr
    encryption_key_id: str
    # Comma separated. Empty allows any public host; private and loopback addresses need to be listed.
    allowed_mail_hosts: str = ""
    app_downloads_dir: str = "app_downloads"  # the companion app's installers and their manifest

    @field_validator("encryption_key", "encryption_key_id")
    @classmethod
    def _encryption_present(cls, value):
        return required(value)

    @field_validator("encryption_key")
    @classmethod
    def _aes_256_key(cls, value: SecretStr) -> SecretStr:
        try:
            raw = base64.b64decode(value.get_secret_value(), validate=True)
        except (binascii.Error, ValueError):
            raw = b""
        if len(raw) != 32:
            raise ValueError("must be base64 of exactly 32 bytes")
        return value

    @property
    def allowed_mail_host_list(self) -> list[str]:
        return [host.strip().lower() for host in self.allowed_mail_hosts.split(",") if host.strip()]


def load_settings(**overrides) -> Settings:
    return load(Settings, **overrides)
