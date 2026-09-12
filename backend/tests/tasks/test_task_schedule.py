"""Celery 调度、互斥锁与采集熔断配置测试。

Author: Rahab
"""

from contextlib import contextmanager
from app.tasks.celery_app import celery_app
from datetime import datetime, timedelta

from app.tasks import monitoring
from app.tasks.monitoring import (
    acquire_monitoring_lock,
    get_monitoring_circuit_state,
    record_monitoring_outcome,
)


def test_beat_schedule_contains_monitoring_and_reports():
    schedule = celery_app.conf.beat_schedule

    assert set(schedule) == {
        "daily-brief",
        "daily-database-backup",
        "monitoring-cycle",
        "retry-report-deliveries",
        "weekly-report",
        "monthly-report",
    }
    assert celery_app.conf.timezone == "Asia/Shanghai"
    assert schedule["daily-brief"]["schedule"].hour == {8}
    assert schedule["daily-brief"]["schedule"].minute == {15}
    assert schedule["daily-database-backup"]["schedule"].hour == {3}
    assert schedule["daily-database-backup"]["schedule"].minute == {30}
    assert schedule["retry-report-deliveries"]["schedule"].minute == set(
        range(0, 60, 30)
    )
    assert schedule["weekly-report"]["schedule"].hour == {8}
    assert schedule["monthly-report"]["schedule"].day_of_month == {1}
    monitoring_expires = schedule["monitoring-cycle"]["options"]["expires"]
    assert 60 <= monitoring_expires < schedule["monitoring-cycle"]["schedule"]


def test_monitoring_lock_refuses_overlapping_run():
    class BusyRedis:
        def set(self, *args, **kwargs):
            return False

    assert acquire_monitoring_lock(BusyRedis(), "worker-token") is False


def test_monitoring_circuit_persists_backoff_and_success_resets_it():
    class MemoryRedis:
        def __init__(self):
            self.values = {}

        def get(self, key):
            return self.values.get(key)

        def incr(self, key):
            value = int(self.values.get(key, 0)) + 1
            self.values[key] = value
            return value

        def set(self, key, value, **kwargs):
            self.values[key] = value
            return True

        def delete(self, *keys):
            for key in keys:
                self.values.pop(key, None)

    redis_client = MemoryRedis()
    now = datetime(2026, 8, 20, 10, 0)

    for _ in range(3):
        record_monitoring_outcome(redis_client, "failed", now=now)

    state = get_monitoring_circuit_state(redis_client, now=now)
    assert state.failure_count == 3
    assert state.open_until == now + timedelta(minutes=15)
    assert state.is_open is True

    record_monitoring_outcome(redis_client, "success", now=now)

    recovered = get_monitoring_circuit_state(redis_client, now=now)
    assert recovered.failure_count == 0
    assert recovered.open_until is None


def test_monitoring_task_skips_network_work_while_circuit_is_open(monkeypatch):
    open_until = datetime.now() + timedelta(minutes=10)

    class OpenCircuitRedis:
        def get(self, key):
            if key == monitoring.MONITORING_CIRCUIT_KEY:
                return str(open_until.timestamp())
            return "3"

        def set(self, *args, **kwargs):
            raise AssertionError("熔断期间不应获取任务锁或发起采集")

        def delete(self, *keys):
            return None

    redis_client = OpenCircuitRedis()
    monkeypatch.setattr(
        monitoring.Redis,
        "from_url",
        lambda *args, **kwargs: redis_client,
    )

    result = monitoring.run_monitoring_cycle_task()

    assert result["status"] == "skipped"
    assert result["reason"] == "monitoring circuit is open"
    assert result["retry_at"] == open_until.isoformat()


def test_monitoring_task_keeps_lock_alive_until_cycle_finishes(monkeypatch):
    events = []

    class AvailableRedis:
        def get(self, key):
            return None

        def set(self, *args, **kwargs):
            return True

        def delete(self, *keys):
            return None

        def eval(self, *args):
            return 1

    @contextmanager
    def heartbeat(redis_client, owner_token):
        events.append("started")
        try:
            yield
        finally:
            events.append("stopped")

    redis_client = AvailableRedis()
    monkeypatch.setattr(
        monitoring.Redis,
        "from_url",
        lambda *args, **kwargs: redis_client,
    )
    monkeypatch.setattr(
        monitoring,
        "monitoring_lock_heartbeat",
        heartbeat,
        raising=False,
    )
    monkeypatch.setattr(
        monitoring,
        "run_async_task",
        lambda *args, **kwargs: {"status": "success"},
    )

    result = monitoring.run_monitoring_cycle_task()

    assert result["status"] == "success"
    assert events == ["started", "stopped"]
