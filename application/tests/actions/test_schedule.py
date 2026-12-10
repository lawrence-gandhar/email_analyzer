from app.celery_app import create_celery_app
from app.pipeline.jobs import ACTIONS_TASK


def test_actions_are_brought_up_to_date_every_day(settings):
    schedule = create_celery_app(settings).conf.beat_schedule
    assert [entry["task"] for entry in schedule.values()].count(ACTIONS_TASK) == 1
