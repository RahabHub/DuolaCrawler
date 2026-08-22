"""报告逐收件人投递与重试测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from sqlalchemy import select

from app.models.system import Report, ReportDelivery
from app.models.user import User
from app.services.report_delivery import (
    deliver_report_to_operators,
    retry_failed_report_deliveries,
)


async def test_report_delivery_skips_success_and_retries_failed_recipient(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 24, 8, 10)
    report = Report(
        report_type="weekly",
        period_key="2026-W35",
        version=1,
        period_start=now - timedelta(days=7),
        period_end=now,
        title="学院舆情周报",
        summary="本周有一个重点事件。",
        full_content="# 学院舆情周报",
    )
    db_session.add_all([
        report,
        User(role="admin", email="admin@example.com"),
        User(role="analyst", email="analyst@example.com"),
        User(role="viewer", email="viewer@example.com"),
    ])
    await db_session.commit()
    calls = []

    async def fake_send_email(**kwargs):
        calls.append(kwargs["to_email"])
        return kwargs["to_email"] == "admin@example.com"

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    first = await deliver_report_to_operators(db_session, report, now=now)
    second = await deliver_report_to_operators(
        db_session,
        report,
        now=now + timedelta(minutes=10),
    )

    deliveries = list((await db_session.execute(
        select(ReportDelivery).order_by(ReportDelivery.recipient_email)
    )).scalars().all())
    assert first == {"sent": 1, "failed": 1, "skipped": 0}
    assert second == {"sent": 0, "failed": 1, "skipped": 1}
    assert calls == [
        "admin@example.com",
        "analyst@example.com",
        "analyst@example.com",
    ]
    assert [(item.recipient_email, item.status, item.attempt_count) for item in deliveries] == [
        ("admin@example.com", "sent", 1),
        ("analyst@example.com", "failed", 2),
    ]
    await db_session.refresh(report)
    assert report.email_sent == 1


async def test_retry_job_only_processes_due_and_non_exhausted_deliveries(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 24, 10, 0)
    reports = [
        Report(
            report_type="daily",
            title=f"日报 {index}",
            period_key=f"2026-08-{index:02d}",
            period_start=now - timedelta(days=index),
            period_end=now - timedelta(days=index - 1),
        )
        for index in range(1, 4)
    ]
    users = [
        User(role="admin", email=f"operator{index}@example.com")
        for index in range(1, 4)
    ]
    db_session.add_all([*reports, *users])
    await db_session.flush()
    deliveries = [
        ReportDelivery(
            report_id=reports[0].id,
            recipient_user_id=users[0].id,
            recipient_email=users[0].email,
            status="failed",
            attempt_count=1,
            last_attempt_at=now - timedelta(hours=1),
        ),
        ReportDelivery(
            report_id=reports[1].id,
            recipient_user_id=users[1].id,
            recipient_email=users[1].email,
            status="failed",
            attempt_count=1,
            last_attempt_at=now - timedelta(minutes=5),
        ),
        ReportDelivery(
            report_id=reports[2].id,
            recipient_user_id=users[2].id,
            recipient_email=users[2].email,
            status="failed",
            attempt_count=5,
            last_attempt_at=now - timedelta(hours=1),
        ),
    ]
    db_session.add_all(deliveries)
    await db_session.commit()
    calls = []

    async def fake_send_email(**kwargs):
        calls.append(kwargs["to_email"])
        return True

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    outcome = await retry_failed_report_deliveries(db_session, now=now)

    assert outcome == {"reports": 1, "sent": 1, "failed": 0, "skipped": 0}
    assert calls == ["operator1@example.com"]
    for delivery in deliveries:
        await db_session.refresh(delivery)
    assert [delivery.status for delivery in deliveries] == ["sent", "failed", "failed"]
    assert [delivery.attempt_count for delivery in deliveries] == [2, 1, 5]


async def test_report_delivery_respects_each_report_type_subscription(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 24, 12, 0)
    reports = [
        Report(
            report_type=report_type,
            title=f"{report_type} report",
            period_key=f"{report_type}-2026-08",
            period_start=now - timedelta(days=1),
            period_end=now,
        )
        for report_type in ("daily", "weekly", "monthly")
    ]
    users = [
        User(
            role="admin",
            email="daily-off@example.com",
            daily_report_enabled=False,
        ),
        User(
            role="analyst",
            email="weekly-off@example.com",
            weekly_report_enabled=False,
        ),
        User(
            role="analyst",
            email="monthly-off@example.com",
            monthly_report_enabled=False,
        ),
    ]
    db_session.add_all([*reports, *users])
    await db_session.commit()
    calls = []

    async def fake_send_email(**kwargs):
        calls.append((kwargs["subject"], kwargs["to_email"]))
        return True

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    outcomes = [
        await deliver_report_to_operators(db_session, report, now=now)
        for report in reports
    ]

    assert outcomes == [
        {"sent": 2, "failed": 0, "skipped": 0},
        {"sent": 2, "failed": 0, "skipped": 0},
        {"sent": 2, "failed": 0, "skipped": 0},
    ]
    assert calls == [
        ("[学院舆情通报] daily report", "weekly-off@example.com"),
        ("[学院舆情通报] daily report", "monthly-off@example.com"),
        ("[学院舆情通报] weekly report", "daily-off@example.com"),
        ("[学院舆情通报] weekly report", "monthly-off@example.com"),
        ("[学院舆情通报] monthly report", "daily-off@example.com"),
        ("[学院舆情通报] monthly report", "weekly-off@example.com"),
    ]


async def test_retry_job_rechecks_current_subscription(db_session, monkeypatch):
    now = datetime(2026, 8, 24, 14, 0)
    report = Report(
        report_type="daily",
        title="日报",
        period_key="2026-08-24",
        period_start=now - timedelta(days=1),
        period_end=now,
    )
    user = User(
        role="admin",
        email="unsubscribed@example.com",
        daily_report_enabled=False,
    )
    db_session.add_all([report, user])
    await db_session.flush()
    delivery = ReportDelivery(
        report_id=report.id,
        recipient_user_id=user.id,
        recipient_email=user.email,
        status="failed",
        attempt_count=1,
        last_attempt_at=now - timedelta(hours=1),
    )
    db_session.add(delivery)
    await db_session.commit()
    calls = []

    async def fake_send_email(**kwargs):
        calls.append(kwargs["to_email"])
        return True

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    outcome = await retry_failed_report_deliveries(db_session, now=now)

    assert outcome == {"reports": 1, "sent": 0, "failed": 0, "skipped": 1}
    assert calls == []
    await db_session.refresh(delivery)
    assert delivery.status == "cancelled"
    assert delivery.attempt_count == 1
    assert delivery.error_message == "用户已关闭此类报告邮件"


async def test_retry_job_never_delivers_to_a_reused_email_address(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 24, 15, 0)
    report = Report(
        report_type="weekly",
        title="周报",
        period_key="2026-W35",
        period_start=now - timedelta(days=7),
        period_end=now,
    )
    original_user = User(
        role="admin",
        email="new-address@example.com",
    )
    replacement_user = User(
        role="analyst",
        email="old-address@example.com",
    )
    db_session.add_all([report, original_user, replacement_user])
    await db_session.flush()
    old_delivery = ReportDelivery(
        report_id=report.id,
        recipient_user_id=original_user.id,
        recipient_email="old-address@example.com",
        status="failed",
        attempt_count=1,
        last_attempt_at=now - timedelta(hours=1),
    )
    db_session.add(old_delivery)
    await db_session.commit()
    calls = []

    async def fake_send_email(**kwargs):
        calls.append(kwargs["to_email"])
        return True

    monkeypatch.setattr("app.services.report_delivery.send_email", fake_send_email)

    outcome = await retry_failed_report_deliveries(db_session, now=now)

    assert outcome == {"reports": 1, "sent": 1, "failed": 0, "skipped": 1}
    assert calls == ["new-address@example.com"]
    await db_session.refresh(old_delivery)
    assert old_delivery.status == "cancelled"
    assert old_delivery.error_message == "用户接收邮箱已变更"
