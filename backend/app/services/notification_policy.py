"""告警通知节奏与摘要选择策略。

Author: Rahab
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any


def select_alerts_for_notification(
    alerts: Sequence[Any],
    *,
    last_high_sent_at: datetime | None,
    last_medium_sent_at: datetime | None = None,
    now: datetime | None = None,
    high_digest_minutes: int = 60,
    quiet_start_hour: int = 22,
    quiet_end_hour: int = 8,
) -> list[Any]:
    """严重告警即时发送，高风险告警按固定窗口合并发送。"""
    current = now or datetime.now()
    quiet_hours = (
        current.hour >= quiet_start_hour
        or current.hour < quiet_end_hour
    )
    high_window_open = (
        last_high_sent_at is None
        or current - last_high_sent_at >= timedelta(minutes=high_digest_minutes)
    )
    daily_cutoff = current.replace(hour=8, minute=0, second=0, microsecond=0)
    medium_digest_due = (
        current >= daily_cutoff
        and (
            last_medium_sent_at is None
            or last_medium_sent_at.date() < current.date()
        )
    )
    return [
        alert for alert in alerts
        if alert.severity == "critical"
        or (
            alert.severity == "high"
            and high_window_open
            and not quiet_hours
        )
        or (
            alert.severity == "medium"
            and medium_digest_due
            and alert.triggered_at <= daily_cutoff
        )
    ]
