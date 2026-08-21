"""低值守告警邮件节奏集成测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.models.alert import Alert
from app.models.user import User
from app.services.alert_engine import send_alert_emails


async def test_medium_alert_is_sent_once_in_the_next_daily_digest(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 16, 8, 10)
    user = User(role="admin", email="operator@example.com")
    viewer = User(role="viewer", email="viewer@example.com")
    alert = Alert(
        title="学院服务关注项",
        description="系统自动汇总",
        severity="medium",
        status="new",
        triggered_at=now - timedelta(hours=12),
    )
    db_session.add_all([user, viewer, alert])
    await db_session.commit()
    sent_subjects = []

    async def fake_send_email(**kwargs):
        sent_subjects.append(kwargs["subject"])
        return True

    monkeypatch.setattr(
        "app.services.alert_engine.send_email",
        fake_send_email,
    )

    sent = await send_alert_emails(db_session, [], now=now)

    await db_session.refresh(alert)
    assert sent == 1
    assert alert.email_sent is True
    assert alert.email_sent_at == now
    assert sent_subjects == ["[中风险摘要] 1 条舆情需要关注"]
