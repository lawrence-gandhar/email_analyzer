"""The application's settings: the Admin login, the gateway and the pipeline."""

from ai_kit.settings import AISettings
from service_kit.config import ConfigError, load

__all__ = ["ConfigError", "Settings", "load_settings"]


class Settings(AISettings):
    pass


def load_settings(**overrides) -> Settings:
    return load(Settings, **overrides)
