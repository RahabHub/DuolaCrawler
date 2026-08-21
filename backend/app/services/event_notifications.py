"""事件级告警邮件通知。

同一事件只保留一条待发送记录，新增普通证据不会形成重复邮件。

Author: Rahab
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.event_alert import EventAlert
from app.models.user import User
from app.services.email import build_event_alert_digest_email_html, send_email
from app.services.notification_policy import select_alerts_for_notification

_SEVERITY_LABELS = {
    "critical": "严重",
    "high": "高风险",
    "medium": "中风险",
}


@dataclass(frozen=True)
class _NotificationCandidate:
    """把事件告警适配到通用通知节奏策略。"""

    id: int
    severity: str
    triggered_at: datetime
    alert: EventAlert


async def send_event_alert_emails(
    db: AsyncSession,
    *,
    fallback_email: str = "",
    now: datetime | None = None,
) -> int:
    """发送事件级摘要并记录通知时间，返回成功投递的收件人数。"""
    current = now or datetime.now()
    users_result = await db.execute(
        select(User).where(
            User.email.isnot(None),
            User.email != "",
            User.is_active == True,
            User.role.in_({"admin", "analyst"}),
        )
    )
    recipients = [user.email for user in users_result.scalars().all() if user.email]
    if not recipients and fallback_email:
        recipients = [fallback_email]
    if not recipients:
        return 0

    alerts_result = await db.execute(
        select(EventAlert).where(
            EventAlert.status.in_({"new", "acknowledged"}),
            EventAlert.last_notified_at.is_(None),
            EventAlert.severity.in_({"critical", "high", "medium"}),
        ).order_by(EventAlert.last_updated_at.asc())
    )
    candidates = [
        _NotificationCandidate(
            id=alert.id,
            severity=alert.severity,
            triggered_at=alert.last_updated_at,
            alert=alert,
        )
        for alert in alerts_result.scalars().all()
    ]
    if not candidates:
        return 0

    last_high_sent_at = await db.scalar(
        select(func.max(EventAlert.last_notified_at)).where(
            EventAlert.severity == "high"
        )
    )
    last_medium_sent_at = await db.scalar(
        select(func.max(EventAlert.last_notified_at)).where(
            EventAlert.severity == "medium"
        )
    )
    selected = select_alerts_for_notification(
        candidates,
        last_high_sent_at=last_high_sent_at,
        last_medium_sent_at=last_medium_sent_at,
        now=current,
    )
    if not selected:
        return 0

    items = [
        {
            "event_id": candidate.alert.event_id,
            "title": candidate.alert.event.title,
            "summary": candidate.alert.event.summary,
            "severity_label": _SEVERITY_LABELS[candidate.severity],
            "evidence_count": len(candidate.alert.evidence_post_ids or []),
        }
        for candidate in selected
    ]
    body_html = build_event_alert_digest_email_html(
        items,
        frontend_base_url=settings.FRONTEND_BASE_URL,
    )
    if any(candidate.severity == "critical" for candidate in selected):
        subject_prefix = "严重事件"
    elif any(candidate.severity == "high" for candidate in selected):
        subject_prefix = "高风险事件摘要"
    else:
        subject_prefix = "中风险事件摘要"

    sent = 0
    for recipient in recipients:
        success = await send_email(
            to_email=recipient,
            subject=f"[{subject_prefix}] {len(selected)} 个舆情事件需要关注",
            body_html=body_html,
        )
        sent += int(success)

    if sent:
        for candidate in selected:
            candidate.alert.last_notified_at = current
        await db.commit()
    return sent
