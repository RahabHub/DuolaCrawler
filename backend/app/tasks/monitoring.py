"""监测流水线 Celery 任务。

Redis 锁防止同一台服务器上的定时触发与人工触发重叠执行。

Author: Rahab
"""

import logging
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

from redis import Redis

from app.config import settings
from app.database import async_session_factory
from app.services.crawl_policy import next_crawl_backoff
from app.services.monitoring import run_monitoring_cycle
from app.tasks.async_runtime import run_async_task
from app.tasks.celery_app import celery_app

MONITORING_LOCK_KEY = "duola:lock:monitoring-cycle"
MONITORING_LOCK_SECONDS = 30 * 60
MONITORING_LOCK_RENEW_SECONDS = 60
MONITORING_FAILURE_KEY = "duola:monitoring:consecutive-failures"
MONITORING_CIRCUIT_KEY = "duola:monitoring:circuit-open-until"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MonitoringCircuitState:
    """跨进程保存的监测熔断状态。"""

    failure_count: int
    open_until: datetime | None
    is_open: bool


def get_monitoring_circuit_state(
    redis_client: Redis,
    *,
    now: datetime | None = None,
) -> MonitoringCircuitState:
    """读取熔断状态；过期熔断会自动清理。"""
    current = now or datetime.now()
    failure_count = int(redis_client.get(MONITORING_FAILURE_KEY) or 0)
    raw_open_until = redis_client.get(MONITORING_CIRCUIT_KEY)
    open_until = (
        datetime.fromtimestamp(float(raw_open_until))
        if raw_open_until is not None
        else None
    )
    if open_until is not None and open_until <= current:
        redis_client.delete(MONITORING_CIRCUIT_KEY)
        open_until = None
    return MonitoringCircuitState(
        failure_count=failure_count,
        open_until=open_until,
        is_open=open_until is not None,
    )


def record_monitoring_outcome(
    redis_client: Redis,
    status: str,
    *,
    now: datetime | None = None,
) -> MonitoringCircuitState:
    """记录运行结果；成功恢复，连续异常则按指数时长熔断。"""
    current = now or datetime.now()
    if status == "success":
        redis_client.delete(MONITORING_FAILURE_KEY, MONITORING_CIRCUIT_KEY)
        return MonitoringCircuitState(0, None, False)

    failure_count = int(redis_client.incr(MONITORING_FAILURE_KEY))
    backoff = next_crawl_backoff(failure_count)
    if backoff is not None:
        open_until = current + backoff
        redis_client.set(
            MONITORING_CIRCUIT_KEY,
            open_until.timestamp(),
            ex=int(backoff.total_seconds()) + 60,
        )
        return MonitoringCircuitState(failure_count, open_until, True)
    return MonitoringCircuitState(failure_count, None, False)


def acquire_monitoring_lock(redis_client: Redis, owner_token: str) -> bool:
    """尝试获取带自动过期时间的监测任务互斥锁。"""
    return bool(redis_client.set(
        MONITORING_LOCK_KEY,
        owner_token,
        nx=True,
        ex=MONITORING_LOCK_SECONDS,
    ))


def _release_monitoring_lock(redis_client: Redis, owner_token: str) -> None:
    """仅由持有者释放锁，避免误删下一轮任务的新锁。"""
    redis_client.eval(
        """
        if redis.call('get', KEYS[1]) == ARGV[1] then
            return redis.call('del', KEYS[1])
        end
        return 0
        """,
        1,
        MONITORING_LOCK_KEY,
        owner_token,
    )


def _renew_monitoring_lock(redis_client: Redis, owner_token: str) -> bool:
    """仅为当前持有者延长租期，避免长任务运行时互斥锁失效。"""
    return bool(redis_client.eval(
        """
        if redis.call('get', KEYS[1]) == ARGV[1] then
            return redis.call('expire', KEYS[1], ARGV[2])
        end
        return 0
        """,
        1,
        MONITORING_LOCK_KEY,
        owner_token,
        MONITORING_LOCK_SECONDS,
    ))


@contextmanager
def monitoring_lock_heartbeat(redis_client: Redis, owner_token: str):
    """后台续租监测锁；主任务退出时立即停止续租线程。"""
    stopped = threading.Event()

    def renew_until_stopped() -> None:
        while not stopped.wait(MONITORING_LOCK_RENEW_SECONDS):
            try:
                if not _renew_monitoring_lock(redis_client, owner_token):
                    logger.error("监测任务互斥锁已丢失，停止续租")
                    return
            except Exception:
                logger.exception("监测任务互斥锁续租失败，将在下一周期重试")

    renewer = threading.Thread(
        target=renew_until_stopped,
        name="monitoring-lock-heartbeat",
        daemon=True,
    )
    renewer.start()
    try:
        yield
    finally:
        stopped.set()
        renewer.join(timeout=5)


async def _run_cycle() -> dict:
    async with async_session_factory() as db:
        result = await run_monitoring_cycle(db)
    return {
        "status": result.status,
        "crawl": result.crawl,
        "analyzed": result.analyzed,
        "alerts_triggered": result.alerts_triggered,
        "emails_sent": result.emails_sent,
        "error": result.error,
    }


@celery_app.task(name="app.tasks.monitoring.run_monitoring_cycle_task")
def run_monitoring_cycle_task() -> dict:
    """运行一次受 Redis 互斥保护的完整监测任务。"""
    redis_client = Redis.from_url(settings.celery_broker_url)
    circuit = get_monitoring_circuit_state(redis_client)
    if circuit.is_open:
        return {
            "status": "skipped",
            "reason": "monitoring circuit is open",
            "retry_at": circuit.open_until.isoformat(),
        }

    owner_token = uuid.uuid4().hex
    if not acquire_monitoring_lock(redis_client, owner_token):
        return {"status": "skipped", "reason": "monitoring cycle is active"}

    try:
        with monitoring_lock_heartbeat(redis_client, owner_token):
            result = run_async_task(_run_cycle)
            record_monitoring_outcome(
                redis_client,
                result.get("status", "failed"),
            )
            return result
    except Exception:
        record_monitoring_outcome(redis_client, "failed")
        raise
    finally:
        _release_monitoring_lock(redis_client, owner_token)
