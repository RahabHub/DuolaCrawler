"""采集、分析、告警与通知的单轮监测流水线。

所有入口统一记录运行状态，调度器只负责触发，不再复制业务步骤。

Author: Rahab
"""

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.post import Post
from app.models.system import CrawlLog
from app.services.crawler import run_crawl_cycle

logger = logging.getLogger(__name__)

_SECRET_PATTERN = re.compile(
    r"(?i)(x-token|authorization|token|password)\s*[:=]\s*[^\s,;]+"
)


@dataclass(frozen=True)
class MonitoringCycleResult:
    """一轮监测任务的可观测结果。"""

    status: str
    crawl: dict[str, Any]
    analyzed: int = 0
    alerts_triggered: int = 0
    emails_sent: int = 0
    error: str | None = None


def sanitize_error(error: BaseException | str) -> str:
    """移除异常文本中的常见凭证，并限制数据库日志长度。"""
    message = _SECRET_PATTERN.sub(r"\1=[REDACTED]", str(error))
    return message[:2_000]


async def _run_downstream(
    db: AsyncSession,
    crawl_result: dict[str, Any],
) -> tuple[int, int, int]:
    """对本轮数据执行分析、风险评估和高等级通知。"""
    from app.services.event_alerts import auto_resolve_stale_event_alerts

    # 生命周期巡检不依赖新增帖子，避免安静事件长期占用人工队列。
    await auto_resolve_stale_event_alerts(db)
    analyzed = 0
    if crawl_result.get("posts_new", 0) or crawl_result.get("posts_updated", 0):
        from app.services.sentiment import analyze_unprocessed_posts
        from app.services.events import refresh_events

        analyzed = await analyze_unprocessed_posts(db, batch_size=20)
        await refresh_events(db)

    from app.services.alert_engine import evaluate_post_risk, send_alert_emails
    from app.services.event_notifications import send_event_alert_emails

    result = await db.execute(
        select(Post)
        .where(Post.ai_analyzed_at.isnot(None))
        .order_by(Post.ai_analyzed_at.desc())
        .limit(50)
    )
    alerts = []
    for post in result.scalars().all():
        alerts.extend(await evaluate_post_risk(db, post))

    important = [
        alert for alert in alerts if alert.severity in ("critical", "high")
    ]
    event_emails_sent = await send_event_alert_emails(db)
    custom_emails_sent = await send_alert_emails(
        db,
        important,
        include_system_alerts=False,
    )
    return analyzed, len(alerts), event_emails_sent + custom_emails_sent


async def run_monitoring_cycle(
    db: AsyncSession,
    *,
    crawl_runner: Callable[[AsyncSession], Awaitable[dict[str, Any]]] | None = None,
    run_downstream: bool = True,
) -> MonitoringCycleResult:
    """执行完整监测流水线，并可靠记录成功、部分成功或失败状态。"""
    log = CrawlLog(
        crawl_type="full_sync",
        status="running",
        started_at=datetime.now(),
    )
    db.add(log)
    await db.commit()
    log_id = log.id
    runner = crawl_runner or run_crawl_cycle

    try:
        crawl_result = await runner(db)
        analyzed = alerts_triggered = emails_sent = 0
        if run_downstream:
            analyzed, alerts_triggered, emails_sent = await _run_downstream(
                db,
                crawl_result,
            )

        error = crawl_result.get("error")
        status = "partial" if error else "success"
        log.status = status
        log.finished_at = datetime.now()
        log.items_new = crawl_result.get("posts_new", 0)
        log.items_updated = crawl_result.get("posts_updated", 0)
        log.items_processed = sum(
            int(crawl_result.get(key, 0) or 0)
            for key in (
                "posts_new",
                "posts_updated",
                "hot_snapshots",
                "topics",
                "comments_rechecked",
            )
        )
        log.error_message = sanitize_error(error) if error else None
        await db.commit()
        return MonitoringCycleResult(
            status=status,
            crawl=crawl_result,
            analyzed=analyzed,
            alerts_triggered=alerts_triggered,
            emails_sent=emails_sent,
            error=log.error_message,
        )
    except Exception as exc:
        await db.rollback()
        failed_log = await db.get(CrawlLog, log_id)
        error_message = sanitize_error(exc)
        if failed_log is not None:
            failed_log.status = "failed"
            failed_log.finished_at = datetime.now()
            failed_log.error_message = error_message
            await db.commit()
        logger.exception("监测任务执行失败")
        return MonitoringCycleResult(
            status="failed",
            crawl={},
            error=error_message,
        )
