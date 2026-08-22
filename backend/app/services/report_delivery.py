"""报告邮件投递与逐收件人重试记录。

Author: Rahab
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.system import Report, ReportDelivery
from app.models.user import User
from app.services.email import send_email


logger = logging.getLogger(__name__)

REPORT_SUBSCRIPTION_COLUMNS = {
    "daily": User.daily_report_enabled,
    "weekly": User.weekly_report_enabled,
    "monthly": User.monthly_report_enabled,
}


def _report_email_html(report: Report) -> str:
    title = escape(report.title)
    summary = escape(report.summary or "本期报告已生成。")
    report_url = escape(
        f"{settings.FRONTEND_BASE_URL}/reports",
        quote=True,
    )
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:680px;margin:0 auto;">
      <header style="padding:18px 20px;background:#112b3d;color:white;">
        <p style="margin:0 0 4px;color:#a9bdc9;font-size:12px;">信息科学学院 · 自动舆情通报</p>
        <h2 style="margin:0;">{title}</h2>
      </header>
      <main style="padding:18px 20px;border:1px solid #dbe4e8;border-top:0;">
        <p style="color:#405565;">{summary}</p>
        <a href="{report_url}" style="color:#087e8b;">查看事件摘要与报告文件</a>
      </main>
    </div>
    """


async def deliver_report_to_operators(
    db: AsyncSession,
    report: Report,
    *,
    now: datetime | None = None,
    body_html: str | None = None,
    recipient_user_ids: set[int] | None = None,
) -> dict[str, int]:
    """按个人订阅投递给管理员和分析员，并重试失败记录。"""
    current = now or datetime.now()
    subscription_column = REPORT_SUBSCRIPTION_COLUMNS.get(report.report_type)
    if subscription_column is None:
        logger.warning("未知报告类型，已取消邮件投递: %s", report.report_type)
        return {"sent": 0, "failed": 0, "skipped": 0}
    users_stmt = select(User).where(
        User.email.isnot(None),
        User.email != "",
        User.is_active == True,
        User.role.in_({"admin", "analyst"}),
        subscription_column.is_(True),
    )
    if recipient_user_ids is not None:
        if not recipient_user_ids:
            return {"sent": 0, "failed": 0, "skipped": 0}
        users_stmt = users_stmt.where(User.id.in_(recipient_user_ids))
    users_result = await db.execute(users_stmt)
    users = list(users_result.scalars().all())
    outcome = {"sent": 0, "failed": 0, "skipped": 0}
    email_html = body_html or _report_email_html(report)

    for user in users:
        delivery = await db.scalar(
            select(ReportDelivery).where(
                ReportDelivery.report_id == report.id,
                ReportDelivery.recipient_email == user.email,
            )
        )
        if delivery is not None and delivery.status == "sent":
            outcome["skipped"] += 1
            continue
        if delivery is None:
            delivery = ReportDelivery(
                report_id=report.id,
                recipient_user_id=user.id,
                recipient_email=user.email,
            )
            db.add(delivery)
        delivery.status = "pending"
        delivery.attempt_count = int(delivery.attempt_count or 0) + 1
        delivery.last_attempt_at = current
        delivery.error_message = None
        await db.commit()

        success = await send_email(
            to_email=user.email,
            subject=f"[学院舆情通报] {report.title}",
            body_html=email_html,
            body_text=report.full_content or report.summary,
        )
        if success:
            delivery.status = "sent"
            delivery.sent_at = current
            outcome["sent"] += 1
        else:
            delivery.status = "failed"
            delivery.error_message = "邮件服务未确认投递成功"
            outcome["failed"] += 1
        await db.commit()

    report.email_sent = int(await db.scalar(
        select(func.count(ReportDelivery.id)).where(
            ReportDelivery.report_id == report.id,
            ReportDelivery.status == "sent",
        )
    ) or 0)
    await db.commit()
    return outcome


async def retry_failed_report_deliveries(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    retry_after_minutes: int = 30,
    max_attempts: int = 5,
    limit: int = 50,
) -> dict[str, int]:
    """按原用户身份重试到期投递，并终止已失效的收件记录。"""
    current = now or datetime.now()
    retry_before = current - timedelta(minutes=retry_after_minutes)
    due_result = await db.execute(
        select(ReportDelivery)
        .where(
            ReportDelivery.status.in_({"failed", "pending"}),
            ReportDelivery.attempt_count < max_attempts,
            or_(
                ReportDelivery.last_attempt_at.is_(None),
                ReportDelivery.last_attempt_at <= retry_before,
            ),
        )
        .order_by(ReportDelivery.last_attempt_at, ReportDelivery.id)
        .limit(limit)
    )
    deliveries_by_report: dict[int, list[ReportDelivery]] = defaultdict(list)
    for delivery in due_result.scalars().all():
        deliveries_by_report[delivery.report_id].append(delivery)

    outcome = {"reports": 0, "sent": 0, "failed": 0, "skipped": 0}
    for report_id, deliveries in deliveries_by_report.items():
        report = await db.get(Report, report_id)
        if report is None:
            continue
        subscription_column = REPORT_SUBSCRIPTION_COLUMNS.get(report.report_type)
        eligible_user_ids: set[int] = set()
        cancelled = 0
        for delivery in deliveries:
            user = (
                await db.get(User, delivery.recipient_user_id)
                if delivery.recipient_user_id is not None
                else None
            )
            reason = None
            if user is None:
                reason = "原收件人不存在"
            elif not user.is_active:
                reason = "用户已停用"
            elif user.role not in {"admin", "analyst"}:
                reason = "用户不再具备报告接收权限"
            elif not user.email:
                reason = "用户未设置接收邮箱"
            elif subscription_column is None:
                reason = "报告类型不支持邮件订阅"
            elif not bool(getattr(user, subscription_column.key)):
                reason = "用户已关闭此类报告邮件"
            elif user.email != delivery.recipient_email:
                reason = "用户接收邮箱已变更"
                eligible_user_ids.add(user.id)
            else:
                eligible_user_ids.add(user.id)

            if reason is not None:
                delivery.status = "cancelled"
                delivery.error_message = reason
                cancelled += 1
        if cancelled:
            await db.commit()
        delivery_outcome = await deliver_report_to_operators(
            db,
            report,
            now=current,
            recipient_user_ids=eligible_user_ids,
        )
        outcome["reports"] += 1
        for key in ("sent", "failed", "skipped"):
            outcome[key] += delivery_outcome[key]
        outcome["skipped"] += cancelled
    return outcome
