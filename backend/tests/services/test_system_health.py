"""无人值守运行健康摘要测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.system_health import summarize_crawl_health


def test_health_is_degraded_when_recent_runs_fail_and_circuit_is_open():
    now = datetime(2026, 8, 20, 12, 0)
    logs = [
        SimpleNamespace(
            status="failed",
            started_at=now - timedelta(minutes=2),
            finished_at=now - timedelta(minutes=1),
            error_message="upstream timeout",
        ),
        SimpleNamespace(
            status="partial",
            started_at=now - timedelta(minutes=7),
            finished_at=now - timedelta(minutes=6),
            error_message="posts unavailable",
        ),
        SimpleNamespace(
            status="success",
            started_at=now - timedelta(minutes=11),
            finished_at=now - timedelta(minutes=10),
            error_message=None,
        ),
    ]
    circuit = SimpleNamespace(
        failure_count=3,
        is_open=True,
        open_until=now + timedelta(minutes=14),
    )

    health = summarize_crawl_health(logs, circuit=circuit, now=now)

    assert health["status"] == "degraded"
    assert health["consecutive_failures"] == 2
    assert health["last_success_at"] == (now - timedelta(minutes=10)).isoformat()
    assert health["data_freshness_seconds"] == 600
    assert health["circuit"]["is_open"] is True
    assert health["circuit"]["retry_at"] == (
        now + timedelta(minutes=14)
    ).isoformat()


def test_operational_health_warns_when_database_backup_is_missing():
    now = datetime(2026, 8, 21, 12)
    logs = [
        SimpleNamespace(
            status="success",
            started_at=now - timedelta(minutes=6),
            finished_at=now - timedelta(minutes=5),
            error_message=None,
        )
    ]

    health = summarize_crawl_health(
        logs,
        now=now,
        backup_health={
            "status": "missing",
            "verified": False,
            "latest_backup_at": None,
        },
    )

    assert health["status"] == "healthy"
    assert health["operational_status"] == "degraded"
    assert health["backup"]["status"] == "missing"
