"""事件研判摘要与证据包测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.models.event import (
    EventMember,
    EventMetricSnapshot,
    EventTimelineNode,
    PublicOpinionEvent,
)
from app.models.post import Post
from app.services.event_briefing import build_event_briefing


async def test_event_briefing_explains_stage_and_links_every_citation(db_session):
    now = datetime(2026, 8, 20, 12, 0)
    event = PublicOpinionEvent(
        title="学院选课通知争议",
        summary="学生集中讨论通知时效。",
        risk_level="high",
        college_relevance=0.95,
        heat_score=4.2,
        burst_score=3.1,
        controversy_score=0.68,
        participant_count=2,
        first_seen_at=now - timedelta(hours=6),
        last_activity_at=now - timedelta(minutes=20),
    )
    posts = [
        Post(
            id=901,
            user_id=1,
            name="选课调整通知发布较晚，部分同学没有及时看到。",
            createtime=now - timedelta(hours=6),
            risk_level="medium",
            sentiment_label="negative",
            hot=40,
            commentsum=8,
        ),
        Post(
            id=902,
            user_id=2,
            name="信息科学学院调整后课程容量不足，希望学院说明后续安排。",
            topic_name="课程安排",
            createtime=now - timedelta(hours=1),
            risk_level="high",
            sentiment_label="urgent",
            hot=70,
            commentsum=16,
        ),
    ]
    db_session.add_all([event, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=0.8,
            reason="主题一致",
        )
        for post in posts
    ])
    db_session.add_all([
        EventTimelineNode(
            event_id=event.id,
            occurred_at=posts[0].createtime,
            node_type="first_seen",
            title="首次出现",
            summary=posts[0].name,
            evidence={"post_ids": [901]},
        ),
        EventTimelineNode(
            event_id=event.id,
            occurred_at=posts[1].createtime,
            node_type="risk_escalation",
            title="风险等级上升",
            summary=posts[1].name,
            evidence={"post_ids": [902]},
        ),
        EventMetricSnapshot(
            event_id=event.id,
            snapshot_at=now,
            post_count=2,
            comment_count=24,
            heat_score=4.2,
            burst_score=3.1,
            controversy_score=0.68,
            risk_score=0.75,
            college_relevance=0.95,
            sentiment_distribution={"negative": 1, "urgent": 1},
        ),
    ])
    await db_session.commit()

    briefing = await build_event_briefing(db_session, event.id, now=now)

    assert briefing["stage"] == "escalating"
    assert briefing["stage_label"] == "快速升温"
    assert "2 条原帖证据" in briefing["conclusion"]
    assert briefing["key_turning_points"][1]["evidence_urls"] == [
        "/posts/902"
    ]
    assert [item["post_id"] for item in briefing["citations"]] == [902, 901]
    assert all(item["url"].startswith("/posts/") for item in briefing["citations"])
    assert briefing["entities"][0]["name"] == "信息科学学院"
    assert briefing["source_distribution"][0]["source"] == "课程安排"
    assert briefing["propagation_path"][-1]["phase"] == "escalation"
    assert briefing["generated_by"] == "local_evidence_engine"
