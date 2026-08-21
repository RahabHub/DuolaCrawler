"""报告邮件投递与逐收件人重试记录。

Author: Rahab
"""

from collections import defaultdict
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.system import Report, ReportDelivery
from app.models.user import User
from app.services.email import send_email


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
    recipient_emails: set[str] | None = None,
) -> dict[str, int]:
    """投递给管理员和分析员，跳过已成功收件人并重试失败记录。"""
    current = now or datetime.now()
    users_stmt = select(User).where(
        User.email.isnot(None),
        User.email != "",
        User.is_active == True,
        User.role.in_({"admin", "analyst"}),
    )
    if recipient_emails is not None:
        if not recipient_emails:
            return {"sent": 0, "failed": 0, "skipped": 0}
        users_stmt = users_stmt.where(User.email.in_(recipient_emails))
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
    """重试到期的失败投递，并为单个收件人设置次数上限。"""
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
    recipients_by_report: dict[int, set[str]] = defaultdict(set)
    for delivery in due_result.scalars().all():
        recipients_by_report[delivery.report_id].add(delivery.recipient_email)

    outcome = {"reports": 0, "sent": 0, "failed": 0, "skipped": 0}
    for report_id, recipient_emails in recipients_by_report.items():
        report = await db.get(Report, report_id)
        if report is None:
            continue
        delivery_outcome = await deliver_report_to_operators(
            db,
            report,
            now=current,
            recipient_emails=recipient_emails,
        )
        outcome["reports"] += 1
        for key in ("sent", "failed", "skipped"):
            outcome[key] += delivery_outcome[key]
    return outcome
