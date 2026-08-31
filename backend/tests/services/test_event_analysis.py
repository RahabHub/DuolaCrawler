"""事件级舆情指标与归并算法测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.event_analysis import (
    analyze_event_structure,
    calculate_event_metrics,
    event_similarity,
    text_similarity,
)
from app.models.event import EventMember, EventTimelineNode, PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.post import Post
from app.services.events import merge_duplicate_events, refresh_events
from sqlalchemy import func, select


def _post(hours_ago: int, **overrides):
    values = {
        "createtime": datetime(2026, 8, 16, 12) - timedelta(hours=hours_ago),
        "hot": 10,
        "commentsum": 2,
        "zansum": 3,
        "sharenum": 0,
        "sentiment_label": "neutral",
        "risk_level": "none",
        "is_xinke_relevant": False,
        "user_id": hours_ago + 1,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_event_metrics_expose_burst_controversy_and_college_relevance():
    now = datetime(2026, 8, 16, 12)
    posts = [
        _post(1, hot=80, commentsum=30, sentiment_label="negative",
              risk_level="high", is_xinke_relevant=True),
        _post(2, hot=60, commentsum=20, sentiment_label="positive",
              is_xinke_relevant=True),
        _post(30, hot=5, commentsum=1, sentiment_label="neutral"),
    ]

    metrics = calculate_event_metrics(posts, now=now)

    assert metrics["heat_score"] > 0
    assert metrics["burst_score"] > 1
    assert metrics["controversy_score"] > 0.5
    assert metrics["college_relevance"] == 2 / 3
    assert metrics["risk_score"] >= 0.75
    assert metrics["participant_count"] == 3


def test_text_similarity_recognizes_same_college_course_event():
    score = text_similarity(
        "信科院课程安排调整通知",
        "信息科学学院课程时间调整了",
    )

    assert score >= 0.35


def test_event_similarity_links_gender_conflict_across_different_wording():
    score = event_similarity(
        "军训拉歌为什么要说女生像小绵羊",
        "男女对立：大姑娘与男生的争议持续发酵",
    )

    assert score >= 0.45


def test_single_high_engagement_gender_dispute_is_controversial():
    metrics = calculate_event_metrics([
        _post(
            1,
            name="军训拉歌引发男女争议，女生被说成小绵羊",
            hot=4047,
            commentsum=18,
            zansum=35,
            sharenum=18,
            sentiment_label="negative",
            risk_level="high",
        ),
    ], now=datetime(2026, 8, 16, 12))

    assert metrics["controversy_score"] >= 0.65
    assert metrics["risk_score"] >= 0.75


def test_event_structure_extracts_entities_sources_and_propagation_path():
    posts = [
        _post(
            3,
            id=601,
            name="信科院发布课程调整说明",
            topic_name="课程安排",
            hot=20,
            commentsum=3,
            is_xinke_relevant=True,
        ),
        _post(
            1,
            id=602,
            name="信息科学学院课程调整引发讨论",
            topic_name="校园讨论",
            hot=120,
            commentsum=30,
            risk_level="high",
            is_xinke_relevant=True,
        ),
    ]

    structure = analyze_event_structure(posts)

    assert structure["entities"][0] == {
        "name": "信息科学学院",
        "type": "organization",
        "mentions": 2,
    }
    assert {item["source"] for item in structure["source_distribution"]} == {
        "课程安排",
        "校园讨论",
    }
    assert structure["propagation_path"][0]["phase"] == "origin"
    assert structure["propagation_path"][1]["phase"] == "escalation"
    assert structure["propagation_path"][1]["post_id"] == 602


async def test_refresh_events_merges_similar_posts_and_keeps_evidence(
    db_session,
):
    db_session.add_all([
        Post(
            id=501,
            user_id=1,
            name="信科院课程安排调整通知",
            createtime=datetime(2026, 8, 16, 10),
            is_xinke_relevant=True,
        ),
        Post(
            id=502,
            user_id=2,
            name="信息科学学院课程时间调整了",
            createtime=datetime(2026, 8, 16, 11),
            is_xinke_relevant=True,
        ),
    ])
    await db_session.commit()

    result = await refresh_events(
        db_session,
        now=datetime(2026, 8, 16, 12),
    )

    event_count = await db_session.scalar(
        select(func.count(PublicOpinionEvent.id))
    )
    member_count = await db_session.scalar(select(func.count(EventMember.id)))
    assert result == {"events_created": 1, "posts_assigned": 2}
    assert event_count == 1
    assert member_count == 2


async def test_refresh_events_creates_one_event_alert_for_high_risk_post(
    db_session,
):
    db_session.add(Post(
        id=503,
        user_id=3,
        name="信科院课程出现严重争议",
        createtime=datetime(2026, 8, 20, 11),
        is_xinke_relevant=True,
        risk_level="high",
    ))
    await db_session.commit()

    await refresh_events(
        db_session,
        now=datetime(2026, 8, 20, 12),
    )

    alert_count = await db_session.scalar(select(func.count(EventAlert.id)))
    assert alert_count == 1


async def test_refresh_events_updates_existing_event_after_post_reanalysis(
    db_session,
):
    now = datetime(2026, 8, 20, 12)
    event = PublicOpinionEvent(
        title="军训拉歌引发性别争议",
        risk_level="none",
        first_seen_at=now - timedelta(days=1),
        last_activity_at=now - timedelta(hours=1),
    )
    post = Post(
        id=504,
        user_id=4,
        name="军训拉歌女生被称为小绵羊引发男女争议",
        createtime=now - timedelta(days=1),
        ai_analyzed_at=now - timedelta(minutes=5),
        hot=4047,
        commentsum=18,
        sharenum=18,
        sentiment_label="negative",
        risk_level="high",
    )
    db_session.add_all([event, post])
    await db_session.flush()
    db_session.add(EventMember(
        event_id=event.id,
        post_id=post.id,
        similarity=1,
        reason="已有成员",
    ))
    await db_session.commit()

    result = await refresh_events(db_session, now=now)

    await db_session.refresh(event)
    assert result == {"events_created": 0, "posts_assigned": 0}
    assert event.risk_level == "high"
    assert event.controversy_score >= 0.65
    assert await db_session.scalar(select(func.count(EventAlert.id))) == 1


async def test_duplicate_events_merge_automatically_with_audit_timeline(
    db_session,
):
    now = datetime(2026, 8, 20, 12)
    events = [
        PublicOpinionEvent(
            title="信科院课程调整安排通知",
            first_seen_at=now - timedelta(hours=3),
            last_activity_at=now - timedelta(hours=2),
        ),
        PublicOpinionEvent(
            title="信息科学学院课程调整安排通知",
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(hours=1),
        ),
    ]
    posts = [
        Post(id=701, user_id=1, name=events[0].title, createtime=events[0].first_seen_at),
        Post(id=702, user_id=2, name=events[1].title, createtime=events[1].first_seen_at),
    ]
    db_session.add_all([*events, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(event_id=events[0].id, post_id=701, similarity=1, reason="首帖"),
        EventMember(event_id=events[1].id, post_id=702, similarity=1, reason="首帖"),
    ])
    await db_session.commit()

    merged = await merge_duplicate_events(db_session, now=now)

    assert merged == 1
    assert await db_session.scalar(select(func.count(PublicOpinionEvent.id))) == 1
    assert await db_session.scalar(select(func.count(EventMember.id))) == 2
    merge_node = await db_session.scalar(
        select(EventTimelineNode).where(EventTimelineNode.node_type == "auto_merge")
    )
    assert merge_node is not None
    assert merge_node.evidence["merged_event_ids"] == [events[1].id]
