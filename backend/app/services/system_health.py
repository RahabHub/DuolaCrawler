"""采集系统健康状态汇总。

健康判断只依赖持久化运行日志和 Redis 熔断快照，接口本身不执行采集，
适合低值守环境持续读取。

Author: Rahab
"""

from datetime import datetime, timedelta
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import CrawlLog
from app.services.backups import inspect_backup_health


def summarize_crawl_health(
    logs: Sequence[Any],
    *,
    circuit: Any | None = None,
    now: datetime | None = None,
    stale_after: timedelta = timedelta(minutes=45),
    backup_health: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """把最近运行记录压缩成可直接展示和自动判断的健康摘要。"""
    current = now or datetime.now()
    latest = logs[0] if logs else None
    last_success = next(
        (
            log for log in logs
            if log.status == "success" and log.finished_at is not None
        ),
        None,
    )
    consecutive_failures = 0
    for log in logs:
        if log.status == "success":
            break
        if log.status in {"failed", "partial"}:
            consecutive_failures += 1

    freshness_seconds = (
        max(0, int((current - last_success.finished_at).total_seconds()))
        if last_success is not None
        else None
    )
    circuit_open = bool(circuit and circuit.is_open)
    if circuit_open or consecutive_failures:
        status = "degraded"
    elif (
        latest is not None
        and latest.status == "running"
        and current - latest.started_at <= timedelta(minutes=30)
    ):
        status = "running"
    elif last_success is None:
        status = "unknown"
    elif freshness_seconds > int(stale_after.total_seconds()):
        status = "degraded"
    else:
        status = "healthy"

    operational_status = status
    if backup_health is not None and backup_health.get("status") != "healthy":
        operational_status = "degraded"
    return {
        "status": status,
        "operational_status": operational_status,
        "last_run_status": latest.status if latest else None,
        "last_run_at": latest.started_at.isoformat() if latest else None,
        "last_success_at": (
            last_success.finished_at.isoformat() if last_success else None
        ),
        "data_freshness_seconds": freshness_seconds,
        "stale_after_seconds": int(stale_after.total_seconds()),
        "consecutive_failures": consecutive_failures,
        "last_error": latest.error_message if latest else None,
        "circuit": {
            "available": circuit is not None,
            "failure_count": circuit.failure_count if circuit else None,
            "is_open": circuit_open,
            "retry_at": (
                circuit.open_until.isoformat()
                if circuit and circuit.open_until is not None
                else None
            ),
        },
        "backup": backup_health,
    }


async def get_system_health(
    db: AsyncSession,
    *,
    circuit: Any | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """查询最近监测记录并返回系统健康摘要。"""
    result = await db.execute(
        select(CrawlLog)
        .where(CrawlLog.crawl_type == "full_sync")
        .order_by(CrawlLog.started_at.desc())
        .limit(20)
    )
    return summarize_crawl_health(
        list(result.scalars().all()),
        circuit=circuit,
        now=now,
        backup_health=inspect_backup_health(now=now),
    )
