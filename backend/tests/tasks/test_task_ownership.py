"""周期任务单一归属测试。

Author: Rahab
"""

from pathlib import Path


def test_fastapi_process_does_not_keep_a_second_scheduler_or_email_path():
    source = (Path(__file__).parents[2] / "app" / "main.py").read_text(
        encoding="utf-8"
    )

    assert "AsyncIOScheduler" not in source
    assert "async def _crawl_job" not in source
    assert "async def _report_job" not in source
    assert "send_email" not in source
