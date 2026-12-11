"""Application factory."""

import base64
import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path

from ai_kit.jobs import CeleryQueue, JobQueue
from ai_kit.llm.live import GatewayConfig, LiveGatewayClient
from litestar import Litestar
from service_kit.app import build_resources, create_web_app
from service_kit.auth.limiter import LoginLimiter
from service_kit.auth.service import EnvAdminAuthenticator
from service_kit.crypto import AesGcmCipher
from service_kit.logs import configure_logging

from app.accounts.authenticator import StaffAuthenticator
from app.actions.controller import ActionController, ActionInsightController
from app.actions.repository import ActionRepository
from app.actions.service import ActionService
from app.accounts.controller import StaffController
from app.accounts.repository import StaffRepository
from app.accounts.service import StaffService
from app.analytics.controller import UsageController
from app.analytics.service import AnalyticsService
from app.contacts.controller import ContactController
from app.contacts.repository import ContactRepository
from app.contacts.service import ContactService
from app.team.controller import TeamController, TeamInsightController
from app.auth import STAFF_ALLOWED, RoleChecker, StaffAdminAuthenticator
from app.clearing import Clearing
from app.clients.controller import ClientListController, panel as client_panel
from app.clients.ignore import IgnoreService
from app.clients.ignore_controller import IgnoreController
from app.clients.repository import ClientRepository
from app.clients.service import ClientService
from app.rekey import Rekey
from app.ignoring import Ignoring
from app.retention import Retention
from app.offboarding import Offboarding
from app.companion.controller import CompanionController
from app.companion.intake import Intake
from app.companion.log import CompanionLogger
from app.companion.page import CompanionDownloadController, CompanionLogController, CompanionPanelController
from app.companion.releases import Releases, offer
from app.companion.repository import CompanionRepository
from app.companion.sessions import CompanionSessions
from app.companion.tokens import signing_key
from app.config import Settings, load_settings
from app.dashboard import dashboard
from app.dashboards.controller import (BriefingController, BriefingInsightController, DashboardInsightController,
                                       KpiController)
from app.dashboards.repository import BriefingRepository
from app.dashboards.service import BriefingService
from app.delivery.controller import DeliveryController, DeliveryInsightController
from app.filters.controller import FilterController
from app.filters.repository import FilterRepository
from app.filters.service import FilterService
from app.insights.controller import EvidenceController
from app.ledger.controller import ClientController
from app.ledger.repository import LedgerRepository
from app.loops.controller import LoopController
from app.loops.repository import LoopRepository
from app.loops.service import LoopService
from app.observations.controller import ObservationController
from app.observations.repository import ObservationRepository
from app.observations.service import ObservationService
from app.opportunities.controller import OpportunityController, OpportunityInsightController
from app.opportunities.repository import OpportunityRepository
from app.opportunities.service import OpportunityService
from app.mail_providers.base import build_provider
from app.mailboxes.controller import MailboxController
from app.mailboxes.hosts import Resolver, system_resolver
from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import MailboxService
from app.celery_app import create_celery_app
from app.health.controller import ClientInsightController, ClientPageController
from app.pipeline import jobs
from app.wiring import (CompanionMailboxes, client_growth, local_pending, notifier, communication_reader, contact_reader, delivery_report, evidence_reader,
                        health_service, kpi_reader, left_out_reader, leak_days, missing_reader, opportunity_reader, overview_reader,
                        people_reader,
                        narrative_facts_reader, settings_defaults, usage_reader)
from app.notifications.controller import NotificationController
from app.notifications.repository import NotificationRepository
from app.narratives.controller import PrepareController, PrepareInsightController
from app.narratives.repository import NarrativeRepository
from app.narratives.service import Limits, NarrativeService
from app.pipeline.controller import ResultsController
from app.runs.controller import RunController
from app.runs.repository import RunRepository
from app.runs.store import RunStore
from app.pipeline.repository import ResultRepository
from app.product import build_product
from app.prompts.controller import PromptController, SystemPromptController
from app.prompts.repository import PromptRepository
from app.prompts.service import PromptService
from app.settings.controller import SettingsController
from app.settings.repository import SettingsRepository
from app.settings.service import SettingsService

APP_DIR = Path(__file__).parent
logger = logging.getLogger(__name__)


def create_app(
    settings: Settings,
    *,
    stores: dict | None = None,
    limiter: LoginLimiter | None = None,
    health_checks: dict | None = None,
    provider_factory: Callable = build_provider,
    resolve: Resolver = system_resolver,
    queue: JobQueue | None = None,
    run_store: RunStore | None = None,
) -> Litestar:
    resources = build_resources(settings)
    staff_repository = StaffRepository(resources.sessions)
    admin = EnvAdminAuthenticator(settings.admin_username, settings.admin_password.get_secret_value())
    key_id = settings.encryption_key_id
    cipher = AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id)
    mailboxes = MailboxService(
        MailboxRepository(resources.sessions), cipher, resources.audit, provider_factory=provider_factory,
        resolve=resolve, allowed_hosts=settings.allowed_mail_host_list)
    runs = run_store or RunStore(resources.redis)
    settings_service = SettingsService(SettingsRepository(resources.sessions), cipher, resources.audit,
                                       settings_defaults(settings))
    opportunities = opportunity_reader(resources.sessions, leak_days(settings_service))
    actions = ActionService(ActionRepository(resources.sessions))
    contact_service = ContactService(ContactRepository(resources.sessions))
    prompt_service = PromptService(PromptRepository(resources.sessions), resources.audit, mailboxes.get_for_staff)

    async def narrative_model() -> LiveGatewayClient:
        live = await settings_service.live()
        return LiveGatewayClient(lambda: GatewayConfig(live.url, live.key, live.model, settings.llm_timeout,
                                                       keys_unreadable=live.keys_unreadable))

    async def narrative_limits() -> Limits:
        live = await settings_service.live()
        return Limits(live.narrative_limit, live.price_input, live.price_output)

    async def narrative_prompt(task: str):
        return (await prompt_service.in_force())[task]

    clearing = Clearing(resources.sessions, runs, resources.audit)
    staff_accounts = StaffAuthenticator(staff_repository)
    runs_queue = queue or CeleryQueue(create_celery_app(settings))
    companion_mailboxes = CompanionMailboxes(resources.sessions)

    async def queue_run(mailbox_id: str) -> None:
        await runs_queue.enqueue(jobs.KIND, mailbox_id)

    releases = Releases(settings.app_downloads_dir)
    clients = ClientService(ClientRepository(resources.sessions), resources.audit, Rekey(resources.sessions))
    ignored = IgnoreService(ClientRepository(resources.sessions), resources.audit)
    state = {
        "client_service": clients,
        "client_panel": client_panel,
        "retention": Retention(resources.sessions, runs, resources.audit),
        "ignore_service": ignored,
        "ignoring": Ignoring(resources.sessions, ignored, clearing, resources.audit),
        "companion_mailboxes": companion_mailboxes,
        "releases": releases,
        # The mailbox pages never import the companion package: they are handed the installers to show.
        "download_offer": partial(offer, releases),
        "companion_repository": CompanionRepository(resources.sessions),
        "companion_log": CompanionLogger(CompanionRepository(resources.sessions)),
        "companion_intake": Intake(CompanionRepository(resources.sessions), companion_mailboxes, queue_run,
                                   local_pending(resources.sessions),
                                   notifier(NotificationRepository(resources.sessions))),
        # Staff only: the companion app sends one's own mail, and the Admin has none.
        "companion_sessions": CompanionSessions(CompanionRepository(resources.sessions), staff_accounts,
                                                signing_key(settings.secret_key.get_secret_value())),
        "narrative_service": NarrativeService(NarrativeRepository(resources.sessions), model_for=narrative_model,
                                              limits=narrative_limits, prompt=narrative_prompt),
        "narrative_facts": narrative_facts_reader(resources.sessions, settings_service, actions),
        "left_out": left_out_reader(resources.sessions),
        "overview": overview_reader(resources.sessions, settings_service),
        "kpi_facts": kpi_reader(resources.sessions, settings_service),
        "briefing_service": BriefingService(BriefingRepository(resources.sessions)),
        "contact_service": contact_service,
        "contact_lines": contact_reader(resources.sessions),
        "people": people_reader(resources.sessions, contact_service, opportunities),
        "communication": communication_reader(resources.sessions),
        "action_service": actions,
        "missing": missing_reader(resources.sessions, settings_service, actions),
        "settings": settings,
        "staff_service": StaffService(staff_repository, resources.audit),
        "mailbox_service": mailboxes,
        "settings_service": settings_service,
        "health_service": health_service(resources.sessions, settings_service),
        "audit": resources.audit,
        "opportunity_report": opportunities,
        "growth": client_growth(opportunities),
        "opportunity_service": OpportunityService(OpportunityRepository(resources.sessions)),
        "delivery_report": delivery_report(resources.sessions, settings_service),
        "result_repository": ResultRepository(resources.sessions),
        "analytics_service": AnalyticsService(usage_reader(resources.sessions)),
        "evidence_reader": evidence_reader(resources.sessions),
        "notification_repository": NotificationRepository(resources.sessions),
        "ledger_repository": LedgerRepository(resources.sessions),
        "loop_service": LoopService(LoopRepository(resources.sessions)),
        "observation_service": ObservationService(ObservationRepository(resources.sessions)),
        "run_store": runs,
        "clearing": clearing,
        "offboarding": Offboarding(resources.sessions, clearing, resources.audit),
        "run_repository": RunRepository(resources.sessions),
        "queue": runs_queue,
        # The filters package never imports mailboxes: it is handed the ownership check.
        "filter_service": FilterService(FilterRepository(resources.sessions), resources.audit,
                                        mailboxes.get_for_staff),
        "prompt_service": prompt_service,
    }
    return create_web_app(
        settings, resources, build_product(),
        authenticator=StaffAdminAuthenticator(admin, staff_accounts),
        permissions=RoleChecker(STAFF_ALLOWED),
        template_dirs=[APP_DIR / "templates"],
        vendor_dir=APP_DIR / "vendor",
        handlers=[dashboard, StaffController, MailboxController, FilterController, ResultsController, NotificationController, RunController, SettingsController,
                  SystemPromptController, PromptController, UsageController, LoopController, ClientController, ClientListController, IgnoreController,
                  ObservationController,
                  EvidenceController, ClientPageController, ClientInsightController, DeliveryController,
                  DeliveryInsightController, OpportunityController, OpportunityInsightController,
                  ActionController, ActionInsightController,
                  ContactController, TeamController, TeamInsightController, BriefingController,
                  BriefingInsightController, DashboardInsightController, KpiController,
                  PrepareController, PrepareInsightController,
                  CompanionController, CompanionPanelController, CompanionLogController,
                  CompanionDownloadController],
        state=state, stores=stores, limiter=limiter, health_checks=health_checks,
    )


def build() -> Litestar:
    """Entry point for the web server."""
    configure_logging()
    return create_app(load_settings())
