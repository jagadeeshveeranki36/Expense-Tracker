"""Dedicated APScheduler worker entrypoint for processing recurring expenses."""

import os

from apscheduler.schedulers.blocking import BlockingScheduler

from app import create_app
from services.scheduler import run_recurring_job


def main() -> None:
    env_name = os.environ.get('FLASK_ENV', 'prod')
    app = create_app(env_name)
    interval = max(int(app.config.get('SCHEDULER_INTERVAL_MINUTES', 60)), 1)

    scheduler = BlockingScheduler()
    scheduler.add_job(
        func=lambda: run_recurring_job(app),
        trigger='interval',
        minutes=interval,
        id='worker_recurring_expenses',
        replace_existing=True,
    )
    app.logger.info("Starting Expense Tracker recurring worker", extra={'extra_fields': {'interval_minutes': interval}})
    run_recurring_job(app)
    scheduler.start()


if __name__ == '__main__':
    main()
