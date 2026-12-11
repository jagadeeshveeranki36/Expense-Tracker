"""APScheduler job registration for recurring expense automation."""

import atexit
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask

from services.recurring_service import RecurringService

_scheduler: Optional[BackgroundScheduler] = None


def run_recurring_job(app: Flask) -> int:
    with app.app_context():
        created = RecurringService.process_due()
        if created:
            app.logger.info("Processed due recurring expenses", extra={'extra_fields': {'created_count': created}})
        return created


def init_scheduler(app: Flask) -> Optional[BackgroundScheduler]:
    """Starts an in-process APScheduler background scheduler when ENABLE_SCHEDULER is true."""
    global _scheduler
    if app.config.get('TESTING') or not app.config.get('ENABLE_SCHEDULER'):
        return None
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    interval = max(int(app.config.get('SCHEDULER_INTERVAL_MINUTES', 60)), 1)
    sched = BackgroundScheduler(daemon=True)
    sched.add_job(
        func=lambda: run_recurring_job(app),
        trigger='interval',
        minutes=interval,
        id='process_recurring_expenses',
        replace_existing=True,
    )
    sched.start()
    _scheduler = sched
    atexit.register(lambda: sched.shutdown(wait=False) if sched.running else None)
    return sched
