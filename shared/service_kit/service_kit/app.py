"""Builds a service's web application: the parts every service wires the same way."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from litestar import Litestar
from litestar.config.csrf import CSRFConfig
from litestar.datastructures import ResponseHeader, State
from litestar.exceptions import NotFoundException
from litestar.plugins.jinja import JinjaTemplateEngine
from litestar.static_files import create_static_files_router
from litestar.stores.redis import RedisStore
from litestar.template import TemplateConfig
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from service_kit.audit.controller import audit_log
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.auth.controller import log_in, log_out, show_login
from service_kit.auth.guards import LoginRequired, redirect_to_login
from service_kit.auth.limiter import MAX_ATTEMPTS, LoginLimiter, RedisLoginLimiter
from service_kit.auth.service import Authenticator
from service_kit.auth.session import RotatingSessionConfig
from service_kit.config import CoreSettings
from service_kit.db import create_engine_and_sessions
from service_kit.errors import exception_handlers
from service_kit.health import health
from service_kit.logs import RequestIdMiddleware
from service_kit.permissions import AdminOnlyChecker, PermissionChecker
from ui_kit import COMPONENT_DIR, TEMPLATE_DIR, TOKEN_DIR, Brand, Step, component_scripts, component_stylesheets
from ui_kit.assets import content_version

KIT_TEMPLATES = Path(__file__).parent / "templates"
SESSION_SECONDS = 8 * 60 * 60
DEFAULT_MAX_BODY = 1_000_000
SECURITY_HEADERS = {
    "content-security-policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
}


@dataclass(frozen=True)
class LoginPage:
    promise: str
    source: str
    destination: str
    note: str
    steps: tuple[Step, ...]


def by_address(client: str, username: str) -> list[tuple[str, int]]:
    return [(client, MAX_ATTEMPTS)]


@dataclass(frozen=True)
class Product:
    """What differs between services in the shared screens."""

    brand: Brand
    cookie_prefix: str  # cookies are shared across ports on one host, so names are specific
    navigation: tuple[tuple[str, str, str, str], ...]  # label, address, icon, group
    audit_actions: dict[str, str]
    login: LoginPage
    sign_in_target: str = "session"  # what the audit log says was signed in to
    return_to: str = ""  # addresses a sign-in may return to; empty means none
    staff_navigation: tuple[tuple[str, str, str, str], ...] = ()  # the menu a staff session sees instead
    role_navigation: dict[str, tuple[tuple[str, str, str, str], ...]] = field(default_factory=dict)  # more, by staff role
    menus: dict[str, str] = field(default_factory=dict)  # Admin group titles shown as dropdowns, with their icon
    staff_menus: dict[str, str] = field(default_factory=dict)  # staff group titles shown as dropdowns, with their icon
    # Keys and their limits for one attempt. The first is the account's own; the rest are shared.
    notifications_url: str = ""  # when set, staff sessions get a notification bell that loads from here
    login_limits: Callable[[str, str], list[tuple[str, int]]] = by_address


@dataclass
class Resources:
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    audit: AuditService = field(init=False)

    def __post_init__(self) -> None:
        self.audit = AuditService(SqlAuditRepository(self.sessions))

    async def check_database(self) -> None:
        async with self.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def check_redis(self) -> None:
        await self.redis.ping()

    async def close(self) -> None:
        await self.engine.dispose()
        await self.redis.aclose()


def build_resources(settings: CoreSettings) -> Resources:
    engine, sessions = create_engine_and_sessions(settings.database_url.get_secret_value())
    return Resources(engine, sessions, Redis.from_url(settings.redis_url.get_secret_value()))


def _only_assets(request) -> None:
    """Static folders also hold templates; those are never served."""
    if request.url.path.endswith(".html"):
        raise NotFoundException()


def _static_routes(vendor_dir: Path) -> list:
    folders = {"/static/components": COMPONENT_DIR, "/static/tokens": TOKEN_DIR, "/static/vendor": vendor_dir}
    return [
        create_static_files_router(
            path=path, directories=[folder], name=path.rsplit("/", 1)[-1],
            before_request=_only_assets, opt={"skip_session": True},
        )
        for path, folder in folders.items()
    ]


def create_web_app(
    settings: CoreSettings,
    resources: Resources,
    product: Product,
    *,
    authenticator: Authenticator,
    permissions: PermissionChecker | None = None,
    shared_handlers: tuple = (audit_log,),
    session_namespace: str = "sessions",
    template_dirs: list[Path],
    vendor_dir: Path,
    handlers: list,
    state: dict,
    stores: dict | None = None,
    limiter: LoginLimiter | None = None,
    health_checks: dict[str, Callable[[], Awaitable[None]]] | None = None,
    max_body_size: int = DEFAULT_MAX_BODY,
    before_request: Callable | None = None,  # runs before every route handler
) -> Litestar:
    session_config = RotatingSessionConfig(
        key=f"{product.cookie_prefix}_session", max_age=SESSION_SECONDS, secure=settings.cookie_secure,
        samesite="lax")
    shared_state = {
        "product": product,
        "authenticator": authenticator,
        "permissions": permissions or AdminOnlyChecker(),
        "limiter": limiter or RedisLoginLimiter(resources.redis),
        "audit": resources.audit,
        "session_config": session_config,
        "health_checks": health_checks if health_checks is not None
        else {"database": resources.check_database, "redis": resources.check_redis},
    }
    redis_stores = {"sessions": RedisStore(resources.redis, namespace=session_namespace, handle_client_shutdown=False)}
    return Litestar(
        route_handlers=[show_login, log_in, log_out, *shared_handlers, health, *handlers,
                        *_static_routes(vendor_dir)],
        state=State(shared_state | state),
        stores=stores or redis_stores,
        middleware=[RequestIdMiddleware(), session_config.middleware],
        csrf_config=CSRFConfig(
            secret=settings.secret_key.get_secret_value(),
            cookie_name=f"{product.cookie_prefix}_csrftoken",
            cookie_secure=settings.cookie_secure,
            cookie_httponly=True,
        ),
        template_config=TemplateConfig(
            directory=[*template_dirs, KIT_TEMPLATES, TEMPLATE_DIR],
            engine=JinjaTemplateEngine,
            engine_callback=lambda e: e.engine.globals.update(
                component_stylesheets=component_stylesheets, component_scripts=component_scripts,
                content_version=content_version),
        ),
        response_headers=[ResponseHeader(name=k, value=v) for k, v in SECURITY_HEADERS.items()]
        + [ResponseHeader(name="cache-control", value="no-store")],
        exception_handlers={**exception_handlers, LoginRequired: redirect_to_login},
        on_shutdown=[resources.close],
        request_max_body_size=max_body_size,
        before_request=before_request,
        logging_config=None,
        openapi_config=None,
    )
