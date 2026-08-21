"""周期报告自动生成与投递任务测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.models.system import Report
from app.tasks import reporting


async def test_periodic_report_task_generates_then_delivers(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 24, 8, 0)
    report = Report(
        id=51,
        report_type="weekly",
        period_key="2026-W35",
        version=1,
        period_start=now - timedelta(days=7),
        period_end=now,
        title="学院舆情周报",
    )
    delivered = []

    class SessionContext:
        async def __aenter__(self):
            return db_session

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(
        reporting,
        "async_session_factory",
        lambda: SessionContext(),
    )

    async def fake_generate(db, report_type, force_new_version=False):
        assert report_type == "weekly"
        assert force_new_version is False
        return report

    async def fake_deliver(db, generated_report):
        delivered.append(generated_report.id)
        return {"sent": 2, "failed": 0, "skipped": 0}

    monkeypatch.setattr(reporting, "generate_report", fake_generate)
    monkeypatch.setattr(
        reporting,
        "deliver_report_to_operators",
        fake_deliver,
        raising=False,
    )

    result = await reporting._generate_report("weekly")

    assert delivered == [51]
    assert result["delivery"] == {"sent": 2, "failed": 0, "skipped": 0}
