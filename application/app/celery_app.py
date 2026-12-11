from celery.schedules import crontab
from service_kit.worker import create_celery

from app.config import Settings
from app.schedule import EVERY_MINUTES, TASK as BRIEFING_TASK
from app.pipeline.jobs import (ACTIONS_HOUR, ACTIONS_TASK, CLIENTS_EVERY_SECONDS, CLIENTS_TASK,
                               SCHEDULE_EVERY_SECONDS, SCHEDULE_TASK)


def create_celery_app(settings: Settings):
    app = create_celery(
        "email_analyzer", settings.redis_url.get_secret_value(),
        worker_prefetch_multiplier=1, task_ignore_result=True,
        # Longer than any job, so a slow model does not cause a second delivery.
        broker_transport_options={"visibility_timeout": 6 * 60 * 60},
        broker_connection_timeout=5, task_publish_retry=False,
    )
    app.conf.beat_schedule = {
        "schedule-due-mailboxes": {"task": SCHEDULE_TASK, "schedule": SCHEDULE_EVERY_SECONDS},
        "purge-removed-clients": {"task": CLIENTS_TASK, "schedule": CLIENTS_EVERY_SECONDS},
        "refresh-actions": {"task": ACTIONS_TASK, "schedule": crontab(hour=ACTIONS_HOUR, minute=0)},
        # Often enough for any hour in any zone; one already built is not built again.
        "build-briefings": {"task": BRIEFING_TASK, "schedule": crontab(minute=f"*/{EVERY_MINUTES}")}}
    return app
