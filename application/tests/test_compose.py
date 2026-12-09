"""The compose file runs the services the application needs, and .env.example documents every key."""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SERVICES = {"postgres", "redis", "migrate", "seeder", "web", "worker", "beat"}
ENV_KEYS = [
    "ADMIN_USERNAME", "ADMIN_PASSWORD", "SECRET_KEY", "ENCRYPTION_KEY", "ENCRYPTION_KEY_ID",
    "POSTGRES_PASSWORD", "REDIS_PASSWORD", "COOKIE_SECURE", "ENVIRONMENT", "WEB_BIND", "WEB_PORT",
    "ALLOWED_MAIL_HOSTS", "LLM_URL", "LLM_KEY", "LLM_MODEL",
]


@pytest.fixture(scope="module")
def services():
    return yaml.safe_load((ROOT / "compose.yaml").read_text())["services"]


def test_compose_has_every_service(services):
    assert set(services) == SERVICES


def test_web_worker_and_beat_share_one_image(services):
    assert services["web"]["image"] == services["worker"]["image"] == services["beat"]["image"]


def test_beat_runs_the_celery_scheduler(services):
    assert "beat" in " ".join(services["beat"]["command"])


def test_env_example_documents_every_key():
    names = {line.partition("=")[0] for line in (ROOT / ".env.example").read_text().splitlines() if "=" in line}
    assert set(ENV_KEYS) <= names


def test_init_env_creates_env_with_secrets_and_never_overwrites(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location("init_env", ROOT / "scripts" / "init_env.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target = tmp_path / ".env"
    assert module.main(target) == 0
    values = dict(line.split("=", 1) for line in target.read_text().splitlines() if "=" in line)
    assert len(values["SECRET_KEY"]) >= 32 and values["ADMIN_PASSWORD"] and values["ENCRYPTION_KEY"]
    assert module.main(target) == 1
