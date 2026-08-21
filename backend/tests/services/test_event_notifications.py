"""事件级邮件通知测试。

Author: Rahab
"""

from datetime import datetime

from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.user import User
from app.services.event_notifications import send_event_alert_emails


async def test_event_digest_is_sent_once_to_operational_users(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 20, 10)
    admin = User(role="admin", email="operator@example.com")
    viewer = User(role="viewer", email="viewer@example.com")
    event = PublicOpinionEvent(
        title="学院课程服务争议",
        summary="讨论集中在选课安排与通知时效。",
        college_relevance=0.9,
        first_seen_at=now,
        last_activity_at=now,
    )
    db_session.add_all([admin, viewer, event])
    await db_session.flush()
    alert = EventAlert(
        event_id=event.id,
        fingerprint="4" * 64,
        severity="high",
        risk_score=0.72,
        status="new",
        evidence_post_ids=[901, 902],
        first_triggered_at=now,
        last_updated_at=now,
    )
    db_session.add(alert)
    await db_session.commit()
    messages = []

    async def fake_send_email(**kwargs):
        messages.append(kwargs)
        return True

    monkeypatch.setattr(
        "app.services.event_notifications.send_email",
        fake_send_email,
    )

    sent = await send_event_alert_emails(db_session, now=now)

    await db_session.refresh(alert)
    assert sent == 1
    assert alert.last_notified_at == now
    assert len(messages) == 1
    assert messages[0]["to_email"] == "operator@example.com"
    assert messages[0]["subject"] == "[高风险事件摘要] 1 个舆情事件需要关注"
    assert "学院课程服务争议" in messages[0]["body_html"]
    assert f"/events/{event.id}" in messages[0]["body_html"]
