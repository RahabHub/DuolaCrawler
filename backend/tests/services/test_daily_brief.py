"""学院每日简报自动生成测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.system import Report, ReportDelivery
from app.models.user import User
from app.services.daily_brief import generate_and_send_daily_brief


async def test_daily_brief_is_idempotent_and_only_notifies_operators(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 21, 8, 15)
    admin = User(role="admin", email="operator@example.com")
    viewer = User(role="viewer", email="viewer@example.com")
    event = PublicOpinionEvent(
        title="学院选课服务讨论",
        summary="近一日讨论集中在通知时效。",
        risk_level="high",
        college_relevance=0.9,
        first_seen_at=now - timedelta(hours=12),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add_all([admin, viewer, event])
    await db_session.flush()
    db_session.add(EventAlert(
        event_id=event.id,
        fingerprint="5" * 64,
        severity="high",
        risk_score=0.72,
        status="new",
        evidence_post_ids=[911, 912],
        first_triggered_at=now - timedelta(hours=10),
        last_updated_at=now - timedelta(hours=1),
    ))
    await db_session.commit()
    recipients = []

    async def fake_send_email(**kwargs):
        recipients.append(kwargs["to_email"])
        return True

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    first = await generate_and_send_daily_brief(db_session, now=now)
    second = await generate_and_send_daily_brief(db_session, now=now)

    stored = await db_session.get(Report, first.id)
    assert first.id == second.id
    assert stored.report_type == "daily"
    assert stored.email_sent == 1
    assert "学院选课服务讨论" in stored.full_content
    assert recipients == ["operator@example.com"]
    delivery = await db_session.scalar(
        select(ReportDelivery).where(ReportDelivery.report_id == first.id)
    )
    assert delivery.status == "sent"


async def test_daily_brief_handles_event_without_active_alert(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 21, 8, 15)
    event = PublicOpinionEvent(
        title="校园服务常规反馈",
        risk_level="low",
        college_relevance=0.3,
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=1),
    )
    db_session.add(event)
    await db_session.commit()

    async def fake_send_email(**kwargs):
        return True

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    report = await generate_and_send_daily_brief(db_session, now=now)

    assert report.stats["events"][0]["evidence_count"] == 0
