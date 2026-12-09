"""Settings of the AI gateway and of the email pipeline."""

from pydantic import Field, SecretStr, field_validator
from service_kit.config import ServiceSettings

DEFAULT_CATEGORIES = "support,sales,billing,spam,other"


class AISettings(ServiceSettings):
    # Empty until an address is supplied: the app runs and AI jobs say what is missing.
    llm_url: str = ""
    llm_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_timeout: int = Field(600, ge=5, le=3600)
    max_concurrency: int = Field(2, ge=1, le=32)  # emails analyzed at the same time
    categories: str = DEFAULT_CATEGORIES  # comma separated; the classifier must answer with one of them

    @field_validator("categories")
    @classmethod
    def _at_least_one_category(cls, value: str) -> str:
        if not [item for item in value.split(",") if item.strip()]:
            raise ValueError("at least one category is required")
        return value

    @property
    def category_list(self) -> list[str]:
        """Trimmed, lower case, without repeats, in the order given."""
        return list(dict.fromkeys(item.strip().lower() for item in self.categories.split(",") if item.strip()))
