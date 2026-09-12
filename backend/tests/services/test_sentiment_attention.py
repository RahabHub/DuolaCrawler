"""舆情关注度兜底规则测试。

Author: Rahab
"""

from datetime import datetime
from types import SimpleNamespace

from app.models.event import EventMember, PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.post import Post
from app.services.sentiment import (
    _get_false_positive_hint,
    apply_public_opinion_floor,
)


def test_gender_conflict_with_unusual_interaction_is_high_attention():
    post = SimpleNamespace(
        name="女性独立，军训拉歌不像样，为什么非要用大姑娘来表现女生不如男生？",
        hot=4047,
        commentsum=18,
        zansum=35,
        sharenum=18,
    )

    result = apply_public_opinion_floor(
        post,
        {
            "severity": "none",
            "categories": ["normal"],
            "summary": "",
        },
        sentiment="negative",
    )

    assert result["severity"] == "high"
    assert "gender_conflict" in result["categories"]
    assert "normal" not in result["categories"]
    assert "讨论" in result["summary"]


def test_high_engagement_normal_update_is_attention_not_high_risk():
    post = SimpleNamespace(
        name="瑞幸开在学11楼下了，好开心",
        hot=5000,
        commentsum=30,
        zansum=80,
        sharenum=20,
    )

    result = apply_public_opinion_floor(
        post,
        {
            "severity": "high",
            "categories": ["normal"],
            "summary": "互动增长较快",
        },
        sentiment="positive",
    )

    assert result["attention_score"] >= 0.78
    assert result["severity"] == "none"
    assert result["categories"] == ["public_opinion"]


async def test_event_false_positive_becomes_analysis_negative_sample(db_session):
    now = datetime(2026, 8, 31, 16)
    event = PublicOpinionEvent(
        title="瑞幸开店",
        risk_level="high",
        first_seen_at=now,
        last_activity_at=now,
    )
    post = Post(
        id=8101,
        user_id=1,
        name="瑞幸开在学11楼下了，好开心",
        createtime=now,
    )
    db_session.add_all([event, post])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="首条证据",
        ),
        EventAlert(
            event_id=event.id,
            fingerprint="event-feedback-8101",
            severity="high",
            risk_score=0.75,
            status="false_positive",
            evidence_post_ids=[post.id],
            first_triggered_at=now,
            last_updated_at=now,
            resolution_note="普通开店信息",
        ),
    ])
    await db_session.commit()

    hint = await _get_false_positive_hint(db_session)

    assert "瑞幸开在学11楼下" in hint
    assert "普通开店信息" in hint
