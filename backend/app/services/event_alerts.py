"""事件级告警指纹、迟滞与升级决策。

Author: Rahab
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert, EventAlertChange

_SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


@dataclass(frozen=True)
class EventAlertDecision:
    """事件告警更新后是否需要立即通知。"""

    alert: EventAlert
    should_notify: bool
    reason: str


def severity_from_score(score: float) -> str:
    """把归一化风险分映射为告警级别。"""
    if score >= 0.85:
        return "critical"
    if score >= 0.65:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def event_alert_fingerprint(event_id: int) -> str:
    """生成不随新增证据变化的事件告警指纹。"""
    return hashlib.sha256(f"event-risk:{event_id}".encode("utf-8")).hexdigest()


def apply_severity_hysteresis(previous_severity: str, score: float) -> str:
    """降级使用更低的释放阈值，避免告警级别在边界附近振荡。"""
    candidate = severity_from_score(score)
    if _SEVERITY_RANK[candidate] >= _SEVERITY_RANK[previous_severity]:
        return candidate

    release_thresholds = {
        "critical": 0.75,
        "high": 0.55,
        "medium": 0.35,
        "low": 0.0,
    }
    if score >= release_thresholds[previous_severity]:
        return previous_severity
    return candidate


async def auto_resolve_stale_event_alerts(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    quiet_period: timedelta = timedelta(hours=72),
) -> int:
    """自动结束长期没有新增活动的告警，并保留可追溯变化记录。"""
    current = now or datetime.now()
    result = await db.execute(
        select(EventAlert, PublicOpinionEvent)
        .join(PublicOpinionEvent, PublicOpinionEvent.id == EventAlert.event_id)
        .where(
            EventAlert.status.in_({"new", "acknowledged"}),
            PublicOpinionEvent.last_activity_at <= current - quiet_period,
        )
    )
    alerts = result.all()
    for alert, _event in alerts:
        alert.status = "resolved"
        alert.resolved_at = current
        alert.last_updated_at = current
        alert.suppression_reason = "quiet_period_elapsed"
        db.add(EventAlertChange(
            event_alert_id=alert.id,
            change_type="auto_resolved",
            previous_severity=alert.severity,
            current_severity=alert.severity,
            previous_score=alert.risk_score,
            current_score=alert.risk_score,
            note="事件连续 72 小时没有新增活动，系统自动结束告警",
            created_at=current,
        ))
    if alerts:
        await db.commit()
    return len(alerts)


async def upsert_event_alert(
    db: AsyncSession,
    event: PublicOpinionEvent,
    *,
    risk_score: float,
    evidence_post_ids: list[int],
    now: datetime | None = None,
) -> EventAlertDecision:
    """创建或更新稳定事件告警，普通同级证据不会重复即时通知。"""
    current = now or datetime.now()
    severity = severity_from_score(risk_score)
    result = await db.execute(
        select(EventAlert).where(EventAlert.event_id == event.id)
    )
    alert = result.scalar_one_or_none()
    unique_evidence = list(dict.fromkeys(evidence_post_ids))

    if alert is None:
        alert = EventAlert(
            event_id=event.id,
            fingerprint=event_alert_fingerprint(event.id),
            severity=severity,
            risk_score=risk_score,
            evidence_post_ids=unique_evidence,
            first_triggered_at=current,
            last_updated_at=current,
        )
        db.add(alert)
        await db.flush()
        db.add(EventAlertChange(
            event_alert_id=alert.id,
            change_type="created",
            current_severity=severity,
            current_score=risk_score,
            evidence_added=unique_evidence,
            created_at=current,
        ))
        await db.commit()
        return EventAlertDecision(
            alert=alert,
            should_notify=severity in {"high", "critical"},
            reason="new_high_risk_event" if severity in {"high", "critical"} else "digest_only",
        )

    previous_severity = alert.severity
    severity = apply_severity_hysteresis(previous_severity, risk_score)
    previous_score = alert.risk_score
    known_evidence_list = alert.evidence_post_ids or []
    known_evidence = set(known_evidence_list)
    added_evidence = [item for item in unique_evidence if item not in known_evidence]
    alert.evidence_post_ids = known_evidence_list + added_evidence
    alert.risk_score = risk_score
    alert.severity = severity
    alert.last_updated_at = current

    escalated = _SEVERITY_RANK[severity] > _SEVERITY_RANK[previous_severity]
    reactivated = (
        alert.status == "resolved"
        and alert.suppression_reason == "quiet_period_elapsed"
        and bool(added_evidence)
        and severity in {"medium", "high", "critical"}
    )
    if reactivated:
        alert.status = "new"
        alert.acknowledged_at = None
        alert.resolved_at = None
        alert.last_notified_at = None
        alert.suppression_reason = None
    elif escalated:
        alert.last_notified_at = None
    db.add(EventAlertChange(
        event_alert_id=alert.id,
        change_type=(
            "reactivated"
            if reactivated
            else "severity_escalated" if escalated else "evidence_added"
        ),
        previous_severity=previous_severity,
        current_severity=severity,
        previous_score=previous_score,
        current_score=risk_score,
        evidence_added=added_evidence or None,
        created_at=current,
    ))
    await db.commit()
    return EventAlertDecision(
        alert=alert,
        should_notify=(reactivated or escalated)
        and severity in {"high", "critical"},
        reason=(
            "event_reactivated"
            if reactivated
            else "severity_escalated" if escalated else "same_event_suppressed"
        ),
    )
