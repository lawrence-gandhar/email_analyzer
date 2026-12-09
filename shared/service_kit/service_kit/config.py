"""Settings every service reads from the environment. Unsafe values stop start-up."""

from typing import TypeVar

from pydantic import SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER = "change-me"


class ConfigError(Exception):
    """Raised with field names and reasons only, never with values."""


class CoreSettings(BaseSettings):
    """What any service needs, whoever signs in to it."""

    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    environment: str = "production"
    secret_key: SecretStr
    database_url: SecretStr
    redis_url: SecretStr
    cookie_secure: bool = True

    @field_validator("environment", "secret_key", "database_url", "redis_url")
    @classmethod
    def _present_and_not_example(cls, value):
        return required(value)

    @field_validator("secret_key")
    @classmethod
    def _secret_length(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters")
        return value


class ServiceSettings(CoreSettings):
    """A service the Admin signs in to."""

    admin_username: str
    admin_password: SecretStr

    @field_validator("admin_username", "admin_password")
    @classmethod
    def _admin_present(cls, value):
        return required(value)


def required(value):
    """Reject empty values and values copied unchanged from the example file."""
    text = value.get_secret_value() if isinstance(value, SecretStr) else value
    if not text.strip():
        raise ValueError("must not be empty")
    if PLACEHOLDER in text:
        raise ValueError("still set to the example value")
    return value


SettingsT = TypeVar("SettingsT", bound=CoreSettings)


def load(settings_class: type[SettingsT], **overrides) -> SettingsT:
    try:
        return settings_class(**overrides)
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors(include_input=False, include_url=False)
        )
    # Raised outside the except block so the original error is not chained.
    raise ConfigError(f"Invalid configuration: {problems}")
