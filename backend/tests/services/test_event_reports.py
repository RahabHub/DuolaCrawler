"""事件级周期报告测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.models.event import EventMember, PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.post import Post
from app.services import reports


async def test_weekly_report_is_event_based_versioned_and_model_independent(
    db_session,
    monkeypatch,
    tmp_path,
):
    now = datetime(2026, 8, 24, 8, 0)
    event = PublicOpinionEvent(
        title="学院选课安排事件",
        summary="讨论集中在通知时效与课程容量。",
        risk_level="high",
        college_relevance=0.95,
        heat_score=5.2,
        burst_score=2.4,
        controversy_score=0.6,
        participant_count=1,
        first_seen_at=now - timedelta(days=2),
        last_activity_at=now - timedelta(hours=1),
    )
    post = Post(
        id=1101,
        user_id=1,
        name="课程容量不足，希望学院说明后续安排。",
        createtime=now - timedelta(days=2),
        risk_level="high",
        is_xinke_relevant=True,
    )
    db_session.add_all([event, post])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=0.9,
            reason="选课主题一致",
        ),
        EventAlert(
            event_id=event.id,
            fingerprint="8" * 64,
            severity="high",
            risk_score=0.75,
            status="new",
            evidence_post_ids=[post.id],
            first_triggered_at=now - timedelta(days=1),
            last_updated_at=now - timedelta(hours=1),
        ),
    ])
    await db_session.commit()

    monkeypatch.setattr(reports, "REPORTS_DIR", tmp_path)
    monkeypatch.setattr(
        reports.ReportBuilder,
        "save",
        lambda self, path: path,
    )
    monkeypatch.setattr(reports, "convert_to_pdf", lambda *args: None)
    monkeypatch.setattr(
        reports,
        "_chat",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("model offline")),
    )

    report = await reports.generate_report(
        db_session,
        "weekly",
        now=now,
        force_new_version=True,
    )

    assert report.period_key == "2026-W35"
    assert report.version == 1
    assert report.stats["event_count"] == 1
    assert report.stats["college_event_count"] == 1
    assert report.stats["attention_event_count"] == 1
    assert report.stats["events"][0]["title"] == "学院选课安排事件"
    assert report.stats["events"][0]["event_url"] == f"/events/{event.id}"
    assert "学院选课安排事件" in report.full_content
    assert f"/events/{event.id}" in report.full_content
