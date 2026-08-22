"""周期任务单一归属测试。

Author: Rahab
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.tasks import async_runtime


def test_fastapi_process_does_not_keep_a_second_scheduler_or_email_path():
    source = (Path(__file__).parents[2] / "app" / "main.py").read_text(
        encoding="utf-8"
    )

    assert "AsyncIOScheduler" not in source
    assert "async def _crawl_job" not in source
    assert "async def _report_job" not in source
    assert "send_email" not in source


def test_celery_async_tasks_use_the_shared_loop_safe_runner():
    tasks_dir = Path(__file__).parents[2] / "app" / "tasks"
    monitoring_source = (tasks_dir / "monitoring.py").read_text(
        encoding="utf-8"
    )
    reporting_source = (tasks_dir / "reporting.py").read_text(
        encoding="utf-8"
    )

    for source in (monitoring_source, reporting_source):
        assert "run_async_task" in source
        assert "asyncio.run(" not in source


def test_async_task_runner_disposes_pool_before_loop_closes(monkeypatch):
    events = []

    async def task():
        events.append("task")
        return "done"

    async def dispose():
        events.append("dispose")

    monkeypatch.setattr(
        async_runtime,
        "engine",
        SimpleNamespace(dispose=dispose),
        raising=False,
    )

    assert async_runtime.run_async_task(task) == "done"
    assert events == ["task", "dispose"]


def test_async_task_runner_disposes_pool_when_task_fails(monkeypatch):
    events = []

    async def failing_task():
        events.append("task")
        raise RuntimeError("task failed")

    async def dispose():
        events.append("dispose")

    monkeypatch.setattr(
        async_runtime,
        "engine",
        SimpleNamespace(dispose=dispose),
    )

    with pytest.raises(RuntimeError, match="task failed"):
        async_runtime.run_async_task(failing_task)

    assert events == ["task", "dispose"]


def test_async_task_runner_preserves_task_error_when_dispose_also_fails(
    monkeypatch,
):
    logged_errors = []

    async def failing_task():
        raise RuntimeError("task failed")

    async def failing_dispose():
        raise OSError("dispose failed")

    monkeypatch.setattr(
        async_runtime,
        "engine",
        SimpleNamespace(dispose=failing_dispose),
    )
    monkeypatch.setattr(
        async_runtime.logger,
        "exception",
        logged_errors.append,
    )

    with pytest.raises(RuntimeError, match="task failed"):
        async_runtime.run_async_task(failing_task)

    assert logged_errors == ["Celery 异步任务失败后，数据库连接池释放失败"]
