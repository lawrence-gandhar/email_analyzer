"""Application factory."""

import logging
from pathlib import Path

from litestar import Litestar
from service_kit.app import build_resources, create_web_app
from service_kit.auth.limiter import LoginLimiter
from service_kit.auth.service import EnvAdminAuthenticator
from service_kit.logs import configure_logging

from app.accounts.authenticator import StaffAuthenticator
from app.accounts.controller import StaffController
from app.accounts.repository import StaffRepository
from app.accounts.service import StaffService
from app.auth import STAFF_ALLOWED, RoleChecker, StaffAdminAuthenticator
from app.config import Settings, load_settings
from app.dashboard import dashboard
from app.product import build_product

APP_DIR = Path(__file__).parent
logger = logging.getLogger(__name__)


def create_app(
    settings: Settings,
    *,
    stores: dict | None = None,
    limiter: LoginLimiter | None = None,
    health_checks: dict | None = None,
) -> Litestar:
    resources = build_resources(settings)
    staff_repository = StaffRepository(resources.sessions)
    admin = EnvAdminAuthenticator(settings.admin_username, settings.admin_password.get_secret_value())
    state = {
        "settings": settings,
        "staff_service": StaffService(staff_repository, resources.audit),
    }
    return create_web_app(
        settings, resources, build_product(),
        authenticator=StaffAdminAuthenticator(admin, StaffAuthenticator(staff_repository)),
        permissions=RoleChecker(STAFF_ALLOWED),
        template_dirs=[APP_DIR / "templates"],
        vendor_dir=APP_DIR / "vendor",
        handlers=[dashboard, StaffController],
        state=state, stores=stores, limiter=limiter, health_checks=health_checks,
    )


def build() -> Litestar:
    """Entry point for the web server."""
    configure_logging()
    return create_app(load_settings())
