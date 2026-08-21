"""事件级告警指纹、升级与通知决策测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert, EventAlertChange
from app.services.event_alerts import (
    auto_resolve_stale_event_alerts,
    upsert_event_alert,
)


async def test_same_event_and_risk_only_notifies_once(db_session):
    event = PublicOpinionEvent(
        title="课程安排争议",
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
        risk_level="high",
        college_relevance=1,
    )
    db_session.add(event)
    await db_session.commit()

    first = await upsert_event_alert(
        db_session,
        event,
        risk_score=0.72,
        evidence_post_ids=[701],
        now=datetime(2026, 8, 20, 10),
    )
    second = await upsert_event_alert(
        db_session,
        event,
        risk_score=0.74,
        evidence_post_ids=[702],
        now=datetime(2026, 8, 20, 10, 5),
    )

    alert_count = await db_session.scalar(select(func.count(EventAlert.id)))
    assert alert_count == 1
    assert first.should_notify is True
    assert second.should_notify is False
    assert second.alert.evidence_post_ids == [701, 702]


async def test_small_score_drop_does_not_immediately_lower_severity(db_session):
    event = PublicOpinionEvent(
        title="学院服务争议",
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    db_session.add(event)
    await db_session.commit()
    await upsert_event_alert(
        db_session,
        event,
        risk_score=0.70,
        evidence_post_ids=[711],
        now=datetime(2026, 8, 20, 10),
    )

    decision = await upsert_event_alert(
        db_session,
        event,
        risk_score=0.61,
        evidence_post_ids=[712],
        now=datetime(2026, 8, 20, 10, 10),
    )

    assert decision.alert.severity == "high"
    assert decision.should_notify is False
    assert decision.reason == "same_event_suppressed"


async def test_stale_event_alert_is_resolved_without_human_action(db_session):
    now = datetime(2026, 8, 20, 12)
    event = PublicOpinionEvent(
        title="已经平息的服务争议",
        first_seen_at=now - timedelta(days=5),
        last_activity_at=now - timedelta(hours=73),
    )
    db_session.add(event)
    await db_session.flush()
    alert = EventAlert(
        event_id=event.id,
        fingerprint="2" * 64,
        severity="high",
        risk_score=0.7,
        status="acknowledged",
        evidence_post_ids=[801],
        first_triggered_at=now - timedelta(days=4),
        last_updated_at=now - timedelta(hours=73),
    )
    db_session.add(alert)
    await db_session.commit()

    resolved = await auto_resolve_stale_event_alerts(db_session, now=now)

    await db_session.refresh(alert)
    change = (await db_session.execute(
        select(EventAlertChange).where(
            EventAlertChange.event_alert_id == alert.id
        )
    )).scalar_one()
    assert resolved == 1
    assert alert.status == "resolved"
    assert alert.resolved_at == now
    assert alert.suppression_reason == "quiet_period_elapsed"
    assert change.change_type == "auto_resolved"


async def test_new_evidence_reactivates_an_automatically_resolved_alert(
    db_session,
):
    now = datetime(2026, 8, 24, 9)
    event = PublicOpinionEvent(
        title="再次升温的课程争议",
        first_seen_at=now - timedelta(days=8),
        last_activity_at=now,
    )
    db_session.add(event)
    await db_session.flush()
    alert = EventAlert(
        event_id=event.id,
        fingerprint="3" * 64,
        severity="high",
        risk_score=0.7,
        status="resolved",
        evidence_post_ids=[811],
        first_triggered_at=now - timedelta(days=8),
        last_updated_at=now - timedelta(days=4),
        resolved_at=now - timedelta(days=4),
        suppression_reason="quiet_period_elapsed",
    )
    db_session.add(alert)
    await db_session.commit()

    decision = await upsert_event_alert(
        db_session,
        event,
        risk_score=0.76,
        evidence_post_ids=[811, 812],
        now=now,
    )

    assert decision.alert.status == "new"
    assert decision.alert.resolved_at is None
    assert decision.alert.suppression_reason is None
    assert decision.should_notify is True
    assert decision.reason == "event_reactivated"
    changes = (await db_session.execute(
        select(EventAlertChange)
        .where(EventAlertChange.event_alert_id == alert.id)
        .order_by(EventAlertChange.created_at)
    )).scalars().all()
    assert changes[-1].change_type == "reactivated"


async def test_severity_escalation_reopens_notification_delivery(db_session):
    now = datetime(2026, 8, 20, 11)
    event = PublicOpinionEvent(
        title="风险升级事件",
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now,
    )
    db_session.add(event)
    await db_session.commit()
    first = await upsert_event_alert(
        db_session,
        event,
        risk_score=0.7,
        evidence_post_ids=[821],
        now=now - timedelta(hours=1),
    )
    first.alert.last_notified_at = now - timedelta(minutes=50)
    await db_session.commit()

    escalated = await upsert_event_alert(
        db_session,
        event,
        risk_score=0.9,
        evidence_post_ids=[821, 822],
        now=now,
    )

    assert escalated.alert.severity == "critical"
    assert escalated.should_notify is True
    assert escalated.alert.last_notified_at is None
