"""告警通知节奏测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.notification_policy import select_alerts_for_notification


def test_critical_is_immediate_while_high_waits_for_digest_window():
    now = datetime(2026, 8, 16, 12)
    alerts = [
        SimpleNamespace(id=1, severity="high", triggered_at=now),
        SimpleNamespace(id=2, severity="critical", triggered_at=now),
    ]

    selected = select_alerts_for_notification(
        alerts,
        last_high_sent_at=now - timedelta(minutes=20),
        now=now,
    )

    assert [alert.id for alert in selected] == [2]


def test_pending_high_alerts_are_released_after_one_hour():
    now = datetime(2026, 8, 16, 12)
    alerts = [SimpleNamespace(id=1, severity="high", triggered_at=now)]

    selected = select_alerts_for_notification(
        alerts,
        last_high_sent_at=now - timedelta(minutes=61),
        now=now,
    )

    assert [alert.id for alert in selected] == [1]


def test_quiet_hours_defer_high_risk_but_not_critical_alerts():
    now = datetime(2026, 8, 16, 23)
    alerts = [
        SimpleNamespace(id=1, severity="high", triggered_at=now),
        SimpleNamespace(id=2, severity="critical", triggered_at=now),
    ]

    selected = select_alerts_for_notification(
        alerts,
        last_high_sent_at=now - timedelta(hours=2),
        now=now,
    )

    assert [alert.id for alert in selected] == [2]


def test_previous_medium_alerts_are_released_in_the_daily_digest():
    now = datetime(2026, 8, 16, 8, 10)
    alerts = [SimpleNamespace(
        id=3,
        severity="medium",
        triggered_at=datetime(2026, 8, 15, 18),
    )]

    selected = select_alerts_for_notification(
        alerts,
        last_high_sent_at=None,
        last_medium_sent_at=datetime(2026, 8, 15, 8),
        now=now,
    )

    assert [alert.id for alert in selected] == [3]
