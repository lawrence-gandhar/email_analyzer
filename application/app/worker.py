"""The background worker and its clock: `celery -A app.worker:celery_app worker` and `... beat`."""

import asyncio
import base64
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ai_kit.graph.checkpoint import open_checkpointer
from ai_kit.jobs import TASK_NAME, CeleryQueue
from ai_kit.llm.live import GatewayConfig, LiveGatewayClient
from service_kit.app import build_resources
from service_kit.crypto import AesGcmCipher

from app.actions.repository import ActionRepository
from app.actions.service import ActionService
from app.celery_app import create_celery_app
from app.config import load_settings
from app.filters.repository import FilterRepository
from app.ledger.repository import LedgerRepository
from app.ledger.service import LedgerService
from app.loops.repository import LoopRepository
from app.loops.service import LoopService
from app.mail_providers.base import build_provider
from app.mailboxes.hosts import system_resolver
from app.mailboxes.repository import MailboxRepository
from app.mailboxes.service import MailboxService
from app.notifications.repository import NotificationRepository
from app.observations.repository import ObservationRepository
from app.observations.service import ObservationService
from app.pipeline import jobs
from app.retention import Retention
from app.runs.store import RunStore
from app.pipeline.repository import ResultRepository
from app.pipeline.service import PipelineService
from app.prompts.repository import PromptRepository
from app.settings.repository import SettingsRepository
from app.settings.service import SettingsService
from app.companion.repository import CompanionRepository
from app.mailboxes.models import Mailbox
from app import schedule
from app.wiring import (PipelineSources, action_refresher, analyzed_threads, briefing_builder, client_books,
                        local_follow_up, notifier,
                        pipeline_categories, run_tracker, settings_defaults)

settings = load_settings()
celery_app = create_celery_app(settings)


def _gateway(live) -> GatewayConfig:
    return GatewayConfig(live.url, live.key, live.model, settings.llm_timeout, keys_unreadable=live.keys_unreadable)


def _actions(resources, settings_service: SettingsService):
    return action_refresher(resources.sessions, settings_service, ActionService(ActionRepository(resources.sessions)),
                            notifier(NotificationRepository(resources.sessions)))


@asynccontextmanager
async def _service() -> AsyncIterator[PipelineService]:
    # Fresh connections each time: every job has its own event loop.
    resources = build_resources(settings)
    try:
        key_id = settings.encryption_key_id
        cipher = AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id)
        mailboxes = MailboxRepository(resources.sessions)
        mailbox_service = MailboxService(mailboxes, cipher, resources.audit, resolve=system_resolver,
                                         allowed_hosts=settings.allowed_mail_host_list)
        # Read once at the start of the job: a change on the Settings page applies to the next run.
        settings_service = SettingsService(SettingsRepository(resources.sessions), cipher, resources.audit,
                                           settings_defaults(settings))
        live = await settings_service.live()
        refresh = _actions(resources, settings_service)

        async def follow_up(row) -> None:
            await refresh([row])
        mail = LedgerRepository(resources.sessions)
        sources = PipelineSources(mailboxes, mailbox_service, FilterRepository(resources.sessions),
                                  PromptRepository(resources.sessions), LedgerService(mail), mail,
                                  LoopService(LoopRepository(resources.sessions)),
                                  ObservationService(ObservationRepository(resources.sessions)),
                                  analyzed_threads(resources.sessions), live.own_domains,
                                  uploads=CompanionRepository(resources.sessions),
                                  books=client_books(resources.sessions))
        database_url = settings.database_url.get_secret_value()
        yield PipelineService(
            sources, ResultRepository(resources.sessions), build_provider, LiveGatewayClient(lambda: _gateway(live)),
            pipeline_categories(live), max_concurrency=live.max_concurrency,
            saver=lambda: open_checkpointer(database_url), notify=notifier(NotificationRepository(resources.sessions)),
            tracker=run_tracker(resources.redis, resources.sessions), model=live.model,
            after_run=local_follow_up(resources.sessions, CeleryQueue(celery_app).enqueue),
            prices=(live.price_input, live.price_output), services=live.services, follow_up=follow_up)
    finally:
        await resources.close()


async def _run(kind: str, item_id: str) -> None:
    async with _service() as service:
        await jobs.handle(service, kind, item_id)


async def _schedule() -> int:
    async with _service() as service:
        return await jobs.schedule_due(service, CeleryQueue(celery_app))


async def _refresh_actions() -> int:
    resources = build_resources(settings)
    try:
        key_id = settings.encryption_key_id
        cipher = AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id)
        settings_service = SettingsService(SettingsRepository(resources.sessions), cipher, resources.audit,
                                           settings_defaults(settings))
        mailboxes = await MailboxRepository(resources.sessions).find(Mailbox, Mailbox.is_active.is_(True))
        return await _actions(resources, settings_service)(mailboxes)
    finally:
        await resources.close()


async def _build_briefings() -> int:
    resources = build_resources(settings)
    try:
        key_id = settings.encryption_key_id
        cipher = AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id)
        settings_service = SettingsService(SettingsRepository(resources.sessions), cipher, resources.audit,
                                           settings_defaults(settings))
        return await briefing_builder(resources.sessions, settings_service,
                                      notifier(NotificationRepository(resources.sessions)))()
    finally:
        await resources.close()


async def _purge_clients() -> int:
    resources = build_resources(settings)
    try:
        return await Retention(resources.sessions, RunStore(resources.redis), resources.audit).purge_due()
    finally:
        await resources.close()


@celery_app.task(name=TASK_NAME)
def deliver(kind: str, item_id: str) -> None:
    asyncio.run(_run(kind, item_id))


@celery_app.task(name=jobs.SCHEDULE_TASK)
def schedule_due() -> int:
    return asyncio.run(_schedule())


@celery_app.task(name=jobs.ACTIONS_TASK)
def refresh_actions() -> int:
    return asyncio.run(_refresh_actions())


@celery_app.task(name=jobs.CLIENTS_TASK)
def purge_clients() -> int:
    return asyncio.run(_purge_clients())


@celery_app.task(name=schedule.TASK)
def build_briefings() -> int:
    return asyncio.run(_build_briefings())
