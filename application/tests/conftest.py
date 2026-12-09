import base64

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine

from app.main import create_app
from app.runs.store import RunStore
from tests.fakes_redis import FakeRedis
from tests.fakes import PUBLIC, FakeProviders, resolver

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "correct-horse-battery"
STAFF_PASSWORD = "a-long-staff-password"


@pytest.fixture
def settings_values(tmp_path) -> dict:
    return {
        "environment": "test",
        "admin_username": ADMIN_USERNAME,
        "admin_password": ADMIN_PASSWORD,
        "secret_key": "s" * 40,
        "encryption_key": base64.b64encode(b"k" * 32).decode(),
        "encryption_key_id": "key-1",
        "database_url": f"sqlite+aiosqlite:///{tmp_path}/app.db",
        "redis_url": "redis://localhost:6379/0",
        "cookie_secure": False,
    }


@pytest.fixture
def settings(settings_values):
    from app.config import Settings

    return Settings(**settings_values)


async def ok() -> None:
    return None


@pytest.fixture
def providers():
    return FakeProviders()


class FakeQueue:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def enqueue(self, kind: str, item_id: str) -> None:
        self.sent.append((kind, item_id))


@pytest.fixture
def redis():
    return FakeRedis()


@pytest.fixture
def queue():
    return FakeQueue()


@pytest.fixture
def web(settings, providers, queue, redis):
    """The application on an empty SQLite database, with in-memory sessions and login limits."""
    engine = create_engine(settings.database_url.get_secret_value().replace("+aiosqlite", ""))
    Base.metadata.create_all(engine)
    app = create_app(settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, provider_factory=providers, resolve=resolver(PUBLIC), queue=queue,
                     run_store=RunStore(redis))
    with TestClient(app) as client:
        client.db_url = str(engine.url)
        yield client


def sign_in(web, username, password):
    web.get("/login")
    data = {"username": username, "password": password, "_csrf_token": web.cookies.get("app_csrftoken")}
    return web.post("/login", data=data, follow_redirects=False)


def post(web, path, data):
    data = {**data, "_csrf_token": web.cookies.get("app_csrftoken")}
    return web.post(path, data=data, follow_redirects=False)


def get(web, path):
    return web.get(path, follow_redirects=False)
