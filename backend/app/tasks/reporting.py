"""每日简报、周报与月报 Celery 任务。

Author: Rahab
"""

from app.database import async_session_factory
from app.services.daily_brief import generate_and_send_daily_brief
from app.services.report_delivery import (
    deliver_report_to_operators,
    retry_failed_report_deliveries,
)
from app.services.reports import generate_report
from app.tasks.async_runtime import run_async_task
from app.tasks.celery_app import celery_app


async def _generate_daily_brief() -> dict:
    async with async_session_factory() as db:
        report = await generate_and_send_daily_brief(db)
        return {
            "status": "success",
            "report_id": report.id,
            "email_sent": report.email_sent,
        }


async def _generate_report(
    report_type: str,
    force_new_version: bool = False,
) -> dict:
    async with async_session_factory() as db:
        report = await generate_report(
            db,
            report_type,
            force_new_version=force_new_version,
        )
        delivery = await deliver_report_to_operators(db, report)
        return {
            "status": "success",
            "report_id": report.id,
            "report_type": report.report_type,
            "version": report.version,
            "delivery": delivery,
        }


async def _retry_report_deliveries() -> dict:
    async with async_session_factory() as db:
        outcome = await retry_failed_report_deliveries(db)
        return {"status": "success", **outcome}


@celery_app.task(name="app.tasks.reporting.generate_report_task")
def generate_report_task(
    report_type: str,
    force_new_version: bool = False,
) -> dict:
    """生成指定周期的舆情通报。"""
    if report_type not in {"weekly", "monthly"}:
        raise ValueError("report_type must be weekly or monthly")
    return run_async_task(
        lambda: _generate_report(report_type, force_new_version)
    )


@celery_app.task(name="app.tasks.reporting.generate_daily_brief_task")
def generate_daily_brief_task() -> dict:
    """生成并投递当日学院舆情简报。"""
    return run_async_task(_generate_daily_brief)


@celery_app.task(name="app.tasks.reporting.retry_report_deliveries_task")
def retry_report_deliveries_task() -> dict:
    """定期重试到期的报告邮件投递。"""
    return run_async_task(_retry_report_deliveries)
