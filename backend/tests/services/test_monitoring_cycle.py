"""采集监测流水线日志测试。

Author: Rahab
"""

from sqlalchemy import select

from app.models.system import CrawlLog
from app.services.monitoring import run_monitoring_cycle


async def test_successful_monitoring_cycle_records_counts(db_session):
    async def fake_crawl(_db):
        return {
            "posts_new": 3,
            "posts_updated": 2,
            "hot_snapshots": 10,
            "topics": 4,
            "error": None,
        }

    result = await run_monitoring_cycle(
        db_session,
        crawl_runner=fake_crawl,
        run_downstream=False,
    )

    row = (await db_session.execute(select(CrawlLog))).scalar_one()
    assert result.status == "success"
    assert row.status == "success"
    assert row.finished_at is not None
    assert row.items_processed == 19
    assert row.items_new == 3
    assert row.items_updated == 2


async def test_failed_monitoring_cycle_records_sanitized_error(db_session):
    async def failing_crawl(_db):
        raise RuntimeError("request failed x-token=private-secret-token")

    result = await run_monitoring_cycle(
        db_session,
        crawl_runner=failing_crawl,
        run_downstream=False,
    )

    row = (await db_session.execute(select(CrawlLog))).scalar_one()
    assert result.status == "failed"
    assert row.status == "failed"
    assert "private-secret-token" not in row.error_message
    assert "[REDACTED]" in row.error_message


async def test_monitoring_cycle_runs_alert_lifecycle_without_new_posts(
    db_session,
    monkeypatch,
):
    calls = 0

    async def fake_crawl(_db):
        return {
            "posts_new": 0,
            "posts_updated": 0,
            "hot_snapshots": 0,
            "topics": 0,
            "error": None,
        }

    async def fake_lifecycle(_db):
        nonlocal calls
        calls += 1
        return 0

    monkeypatch.setattr(
        "app.services.event_alerts.auto_resolve_stale_event_alerts",
        fake_lifecycle,
    )

    result = await run_monitoring_cycle(
        db_session,
        crawl_runner=fake_crawl,
    )

    assert result.status == "success"
    assert calls == 1


async def test_monitoring_uses_event_email_and_keeps_custom_rule_delivery(
    db_session,
    monkeypatch,
):
    event_calls = 0
    custom_calls = 0

    async def fake_crawl(_db):
        return {
            "posts_new": 0,
            "posts_updated": 0,
            "hot_snapshots": 0,
            "topics": 0,
            "error": None,
        }

    async def fake_event_email(_db):
        nonlocal event_calls
        event_calls += 1
        return 1

    async def fake_custom_email(
        _db,
        _alerts,
        *,
        include_system_alerts,
    ):
        nonlocal custom_calls
        custom_calls += 1
        assert include_system_alerts is False
        return 1

    monkeypatch.setattr(
        "app.services.event_notifications.send_event_alert_emails",
        fake_event_email,
    )
    monkeypatch.setattr(
        "app.services.alert_engine.send_alert_emails",
        fake_custom_email,
    )

    result = await run_monitoring_cycle(
        db_session,
        crawl_runner=fake_crawl,
    )

    assert event_calls == 1
    assert custom_calls == 1
    assert result.emails_sent == 2
