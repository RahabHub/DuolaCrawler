"""Celery 应用与单机周期任务配置。

Author: Rahab
"""

from celery import Celery
from celery.schedules import crontab

from app.config import settings

_MONITORING_INTERVAL_SECONDS = settings.CRAWL_INTERVAL_MINUTES * 60

celery_app = Celery(
    "duola",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=[
        "app.tasks.monitoring",
        "app.tasks.operations",
        "app.tasks.reporting",
    ],
)

celery_app.conf.update(
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    beat_schedule={
        "monitoring-cycle": {
            "task": "app.tasks.monitoring.run_monitoring_cycle_task",
            "schedule": _MONITORING_INTERVAL_SECONDS,
            "options": {
                "expires": max(1, _MONITORING_INTERVAL_SECONDS - 30),
            },
        },
        "daily-brief": {
            "task": "app.tasks.reporting.generate_daily_brief_task",
            "schedule": crontab(minute=15, hour=8),
        },
        "daily-database-backup": {
            "task": "app.tasks.operations.create_database_backup_task",
            "schedule": crontab(minute=30, hour=3),
        },
        "retry-report-deliveries": {
            "task": "app.tasks.reporting.retry_report_deliveries_task",
            "schedule": crontab(minute="*/30"),
        },
        "weekly-report": {
            "task": "app.tasks.reporting.generate_report_task",
            "schedule": crontab(minute=0, hour=8, day_of_week=1),
            "args": ("weekly",),
        },
        "monthly-report": {
            "task": "app.tasks.reporting.generate_report_task",
            "schedule": crontab(minute=0, hour=8, day_of_month=1),
            "args": ("monthly",),
        },
    },
)
