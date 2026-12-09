from celery import Celery
from celery.signals import setup_logging

from service_kit.logs import configure_logging


def create_celery(name: str, broker_url: str, **options) -> Celery:
    app = Celery(name, broker=broker_url)
    app.conf.update(task_serializer="json", accept_content=["json"], task_acks_late=True,
                    broker_connection_retry_on_startup=True, **options)
    return app


@setup_logging.connect
def _json_logs(**_) -> None:
    configure_logging()
