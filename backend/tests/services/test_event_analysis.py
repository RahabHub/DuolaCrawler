"""事件级舆情指标与归并算法测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.event_analysis import (
    analyze_event_structure,
    calculate_event_metrics,
    event_candidate_score,
    event_similarity,
    text_similarity,
)
from app.models.event import (
    EventMember,
    EventMetricSnapshot,
    EventTimelineNode,
    PublicOpinionEvent,
)
from app.models.event_alert import EventAlert, EventAlertChange
from app.models.post import Post
from app.models.user import Conversation, User
from app.services import event_analysis as event_analysis_service
from app.services import events as events_service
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


def test_event_text_features_are_reused_for_repeated_comparisons(monkeypatch):
    calls = 0

    def cut(value):
        nonlocal calls
        calls += 1
        return [value]

    monkeypatch.setattr(event_analysis_service.jieba, "cut", cut)

    event_analysis_service._features("同一事件的重复材料")
    event_analysis_service._features("同一事件的重复材料")

    assert calls == 1


def test_long_event_text_keeps_full_content_outside_cache(monkeypatch):
    observed_lengths = []

    def cut(value):
        observed_lengths.append(len(value))
        return [value]

    monkeypatch.setattr(event_analysis_service.jieba, "cut", cut)
    event_analysis_service._cached_features.cache_clear()
    content = "长" * 5000 + "唯一尾标"

    event_analysis_service._features(content)
    event_analysis_service._features(content)

    assert observed_lengths == [len(content), len(content)]


def test_semantic_membership_scores_each_event_pair_once(monkeypatch):
    calls = 0

    def score(*args, **kwargs):
        nonlocal calls
        calls += 1
        return 0.2

    monkeypatch.setattr(events_service, "event_candidate_score", score)
    post = SimpleNamespace(
        name="宿舍停水后续",
        risk_categories=["campus_governance"],
        topic_name="宿舍停水",
    )

    assert events_service._needs_semantic_membership(
        post,
        "今晚宿舍临时停水",
        {"campus_governance"},
        {"宿舍停水"},
    ) is True
    assert calls == 1


def test_duplicate_shortlist_scores_each_event_pair_once(monkeypatch):
    calls = 0

    def score(*args, **kwargs):
        nonlocal calls
        calls += 1
        return 0.2

    monkeypatch.setattr(events_service, "event_candidate_score", score)

    assert events_service._profiles_need_semantic_compare(
        "宿舍停水通知",
        "宿舍停水后续",
        left_categories={"campus_governance"},
        right_categories={"campus_governance"},
        left_topics={"宿舍停水"},
        right_topics={"宿舍停水"},
    ) is True
    assert calls == 1


def test_event_candidate_score_shortlists_shared_runtime_category():
    score = event_candidate_score(
        "军训拉歌为什么要说女生像小绵羊",
        "男女对立：大姑娘与男生的争议持续发酵",
        left_categories={"gender_conflict", "campus_governance"},
        right_categories={"gender_conflict"},
    )

    assert 0.18 <= score < 0.24


def test_gender_topic_alone_does_not_auto_merge_unrelated_incidents():
    score = event_similarity(
        "军训拉歌把女生称作小绵羊引发争议",
        "企业招聘中女性遭遇性别歧视引发就业争议",
    )

    assert score < 0.24


def test_event_similarity_matches_curated_training_dispute_and_rejects_noise():
    event_origin = (
        "女性独立，女性智慧，军训拉歌，不像样，像大姑娘，必须让教官"
        "改成像小绵羊，为什么非要用大姑娘来表现女生不如男生？"
    )
    related_posts = [
        "项王见人恭敬慈爱，不能予，此所谓小绵羊之仁也",
        "你是女性这个重话伤害了谁？要分清恶意和刻板印象",
        "极端男权主义已成为网络和现实毒瘤，女生不如男生是性别偏见",
        "怎么又吵起来了，像大姑娘这个词是军训传下来的，改成绵羊没问题",
    ]
    unrelated_post = (
        "战火纷飞的校圈里有没有人和我一起焦虑双眼包扎和小臂固定，"
        "我做不完，一直哭"
    )

    scores = [
        event_candidate_score(
            event_origin,
            post,
            left_categories={"gender_conflict", "campus_governance"},
            right_categories={"gender_conflict"},
        )
        for post in related_posts
    ]
    assert all(score >= 0.18 for score in scores)
    assert event_candidate_score(
        event_origin,
        unrelated_post,
        left_categories={"gender_conflict", "campus_governance"},
        right_categories={"mental_health"},
    ) < 0.18


def test_event_candidate_score_uses_dynamic_signals_across_domains():
    related_pairs = [
        (
            "学一食堂三号窗口鸡肉有异味",
            "刚才三号窗口的饭菜先别吃",
            {"safety"},
        ),
        (
            "宿舍六号楼昨晚停水",
            "六号楼停水问题还没解决",
            {"campus_governance"},
        ),
        (
            "高数课改到教二楼上课",
            "高等数学上课地点调整至教二",
            {"campus_governance"},
        ),
    ]

    assert all(
        event_candidate_score(
            left,
            right,
            left_categories=categories,
            right_categories=categories,
        ) >= 0.18
        for left, right, categories in related_pairs
    )
    assert event_candidate_score(
        "学一食堂三号窗口鸡肉有异味",
        "三号窗口正在招聘勤工助学同学",
        left_categories={"safety"},
        right_categories={"normal"},
    ) < 0.18


def test_event_candidate_score_uses_runtime_topic_without_risk_category():
    related = event_candidate_score(
        "今晚临时安排，请大家提前准备",
        "大家记得提前接水",
        left_categories={"normal"},
        right_categories={"normal"},
        left_topics={"宿舍停水"},
        right_topics={"宿舍停水"},
    )
    unrelated = event_candidate_score(
        "今晚临时安排，请大家提前准备",
        "大家记得提前接水",
        left_categories={"normal"},
        right_categories={"normal"},
        left_topics={"公共英语调课"},
        right_topics={"宿舍停水"},
    )

    assert related >= 0.18
    assert unrelated < 0.18


def test_event_candidate_score_keeps_strong_evidence_in_long_profile():
    event_profile = "\n".join([
        "学一食堂三号窗口鸡肉有异味",
        "宿舍空调维修进度",
        "公共英语课程调整",
        "图书馆开放时间",
        "校园卡充值说明",
        "运动会报名通知",
        "失物招领信息",
        "社团招新安排",
    ])

    score = event_candidate_score(
        "学一食堂三号窗口鸡肉异味问题还没解决",
        event_profile,
    )

    assert score >= 0.24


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
            risk_categories=["gender_conflict"],
        ),
    ], now=datetime(2026, 8, 16, 12))

    assert metrics["controversy_score"] >= 0.65
    assert metrics["risk_score"] >= 0.75


def test_high_engagement_normal_event_is_hot_but_not_controversial():
    metrics = calculate_event_metrics([
        _post(
            1,
            name="瑞幸开在学11楼下了，好开心",
            hot=5000,
            commentsum=30,
            zansum=80,
            sharenum=20,
            sentiment_label="positive",
            risk_level="none",
        ),
    ], now=datetime(2026, 8, 16, 12))

    assert metrics["heat_score"] > 0
    assert metrics["controversy_score"] == 0
    assert metrics["risk_score"] == 0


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


async def test_refresh_events_adds_timeline_node_for_each_new_evidence(
    db_session,
):
    now = datetime(2026, 8, 16, 12)
    db_session.add_all([
        Post(
            id=505,
            user_id=1,
            name="军训拉歌把女生称为大姑娘引发争议",
            createtime=now - timedelta(hours=2),
            risk_level="medium",
        ),
        Post(
            id=506,
            user_id=2,
            name="军训拉歌大姑娘和小绵羊的争论还在继续",
            createtime=now - timedelta(hours=1),
            risk_level="medium",
        ),
    ])
    await db_session.commit()

    await refresh_events(db_session, now=now)

    nodes = (
        await db_session.execute(
            select(EventTimelineNode).order_by(EventTimelineNode.occurred_at)
        )
    ).scalars().all()
    assert [node.node_type for node in nodes] == [
        "first_seen",
        "evidence_added",
    ]
    assert nodes[1].evidence == {"post_ids": [506]}


async def test_backfill_event_timelines_adds_missing_member_evidence(
    db_session,
):
    now = datetime(2026, 8, 31, 16)
    event = PublicOpinionEvent(
        title="军训性别争议",
        risk_level="high",
        first_seen_at=now - timedelta(hours=3),
        last_activity_at=now - timedelta(hours=1),
    )
    posts = [
        Post(
            id=507,
            user_id=1,
            name="军训拉歌大姑娘和小绵羊引发争议",
            createtime=now - timedelta(hours=3),
        ),
        Post(
            id=508,
            user_id=2,
            name="刻板印象和性别偏见的后续讨论",
            createtime=now - timedelta(hours=1),
        ),
    ]
    db_session.add_all([event, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(event_id=event.id, post_id=post.id, similarity=1, reason="已有证据")
        for post in posts
    ])
    db_session.add(EventTimelineNode(
        event_id=event.id,
        occurred_at=posts[0].createtime,
        node_type="first_seen",
        title="事件首次出现",
        summary=posts[0].name,
        evidence={"post_ids": [posts[0].id]},
    ))
    await db_session.commit()

    added = await events_service.backfill_event_timelines(
        db_session,
        now=now,
    )

    assert added == 1
    node = await db_session.scalar(
        select(EventTimelineNode).where(
            EventTimelineNode.node_type == "evidence_backfill"
        )
    )
    assert node.evidence == {"post_ids": [508]}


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
        risk_categories=["gender_conflict"],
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
    user = User(token_hash="a" * 64, token_prefix="merge-test")
    db_session.add(user)
    await db_session.flush()
    conversation = Conversation(
        user_id=user.id,
        event_id=events[1].id,
        title="持续跟踪来源事件",
    )
    db_session.add_all([
        EventMember(event_id=events[0].id, post_id=701, similarity=1, reason="首帖"),
        EventMember(event_id=events[1].id, post_id=702, similarity=1, reason="首帖"),
        conversation,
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
    await db_session.refresh(conversation)
    assert conversation.event_id == events[0].id


async def test_refresh_events_uses_semantic_judge_for_ambiguous_continuation(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 16)
    posts = [
        Post(
            id=8201,
            user_id=1,
            name=(
                "女性独立，军训拉歌不像样，像大姑娘，必须让教官改成"
                "像小绵羊，为什么非要表现女生不如男生？"
            ),
            createtime=now - timedelta(hours=2),
            risk_categories=["gender_conflict", "campus_governance"],
            risk_level="high",
        ),
        Post(
            id=8202,
            user_id=2,
            name=(
                "让一部分人不感到不舒服，这就是问题本身。bro不用破防"
                "不用跳脚，得利者要是不理解就闭嘴好了。"
            ),
            createtime=now - timedelta(hours=1),
            risk_categories=["gender_conflict"],
            risk_level="medium",
        ),
        Post(
            id=8203,
            user_id=3,
            name=(
                "有没有人和我一起焦虑双眼包扎和小臂固定，我做不完，"
                "我一直哭。"
            ),
            createtime=now - timedelta(minutes=30),
            risk_categories=["mental_health"],
            risk_level="high",
        ),
    ]
    db_session.add_all(posts)
    await db_session.commit()

    async def judge(candidate, event_profile):
        return {
            "matches": "得利者" in candidate,
            "confidence": 0.91,
            "reason": "同一争议的回应帖",
        }

    monkeypatch.setattr(
        events_service,
        "_judge_event_membership",
        judge,
        raising=False,
    )

    await refresh_events(db_session, now=now)

    members = (
        await db_session.execute(
            select(EventMember).order_by(EventMember.post_id)
        )
    ).scalars().all()
    event_ids = {member.post_id: member.event_id for member in members}
    assert event_ids[8201] == event_ids[8202]
    assert event_ids[8203] != event_ids[8201]


async def test_existing_alerted_events_can_merge_without_absorbing_medical_noise(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 16)
    events = [
        PublicOpinionEvent(
            title="军训拉歌把女生说成大姑娘和小绵羊引发争议",
            risk_level="high",
            first_seen_at=now - timedelta(hours=4),
            last_activity_at=now - timedelta(hours=4),
        ),
        PublicOpinionEvent(
            title="极端男权主义和女生不如男生的性别偏见",
            risk_level="high",
            first_seen_at=now - timedelta(hours=3),
            last_activity_at=now - timedelta(hours=3),
        ),
        PublicOpinionEvent(
            title="焦虑双眼包扎和小臂固定做不完",
            risk_level="high",
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(hours=2),
        ),
    ]
    posts = [
        Post(
            id=8301,
            user_id=1,
            name=events[0].title,
            createtime=events[0].first_seen_at,
            risk_categories=["gender_conflict", "campus_governance"],
        ),
        Post(
            id=8302,
            user_id=2,
            name=events[1].title,
            createtime=events[1].first_seen_at,
            risk_categories=["gender_conflict"],
        ),
        Post(
            id=8303,
            user_id=3,
            name=events[2].title,
            createtime=events[2].first_seen_at,
            risk_categories=["mental_health"],
        ),
    ]
    db_session.add_all([*events, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(event_id=event.id, post_id=post.id, similarity=1, reason="首帖")
        for event, post in zip(events, posts)
    ])
    alerts = [
        EventAlert(
            event_id=event.id,
            fingerprint=f"existing-alert-{event.id}",
            severity="high",
            risk_score=0.75,
            status="new",
            evidence_post_ids=[post.id],
            first_triggered_at=event.first_seen_at,
            last_updated_at=event.last_activity_at,
        )
        for event, post in zip(events, posts)
    ]
    db_session.add_all(alerts)
    await db_session.flush()
    db_session.add(EventAlertChange(
        event_alert_id=alerts[1].id,
        change_type="status_changed",
        note="原事件人工确认记录",
        created_at=now - timedelta(hours=2),
    ))
    await db_session.commit()

    async def judge(candidate, event_profile):
        return {
            "matches": "男权主义" in candidate and "军训拉歌" in event_profile,
            "confidence": 0.93,
            "reason": "同一军训性别争议",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    merged = await merge_duplicate_events(db_session, now=now)

    assert merged == 1
    assert await db_session.scalar(select(func.count(PublicOpinionEvent.id))) == 2
    assert await db_session.scalar(select(func.count(EventAlert.id))) == 2
    merged_alert = await db_session.scalar(
        select(EventAlert).where(EventAlert.event_id == events[0].id)
    )
    assert set(merged_alert.evidence_post_ids) == {8301, 8302}
    preserved_change = await db_session.scalar(
        select(EventAlertChange).where(
            EventAlertChange.note == "原事件人工确认记录"
        )
    )
    assert preserved_change.event_alert_id == merged_alert.id
    await db_session.refresh(events[0])
    assert events[0].participant_count == 2
    merged_snapshot = await db_session.scalar(
        select(EventMetricSnapshot)
        .where(EventMetricSnapshot.event_id == events[0].id)
        .order_by(EventMetricSnapshot.snapshot_at.desc())
    )
    assert merged_snapshot.post_count == 2
    medical_member = await db_session.scalar(
        select(EventMember).where(EventMember.post_id == 8303)
    )
    assert medical_member.event_id == events[2].id


async def test_duplicate_event_semantic_review_respects_cycle_budget(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 16)
    events = [
        PublicOpinionEvent(
            title=f"第{index}条女性性别偏见争议还在吵起来",
            first_seen_at=now - timedelta(hours=index),
            last_activity_at=now - timedelta(hours=index),
        )
        for index in range(1, 5)
    ]
    db_session.add_all(events)
    await db_session.commit()
    calls = 0

    async def reject(candidate, event_profile):
        nonlocal calls
        calls += 1
        return {"matches": False, "confidence": 0.9, "reason": "不同事件"}

    monkeypatch.setattr(events_service, "_judge_event_membership", reject)

    await merge_duplicate_events(
        db_session,
        now=now,
        semantic_budget=2,
    )

    assert 0 < calls <= 2


async def test_new_post_semantic_review_respects_cycle_budget(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 16)
    contents = [
        "军训拉歌说女生像小绵羊引发争议",
        "得利者不用破防，应该尊重不舒服的人",
        "刻板印象和恶意必须分开讨论",
        "男权话语不能掩盖女性权益",
    ]
    db_session.add_all([
        Post(
            id=8400 + index,
            user_id=index,
            name=content,
            createtime=now - timedelta(hours=5 - index),
            risk_categories=["gender_conflict"],
            risk_level="medium",
        )
        for index, content in enumerate(contents, 1)
    ])
    await db_session.commit()
    calls = 0

    async def reject(candidate, event_profile):
        nonlocal calls
        calls += 1
        return {"matches": False, "confidence": 0.9, "reason": "不同事件"}

    monkeypatch.setattr(events_service, "_judge_event_membership", reject)

    await refresh_events(
        db_session,
        now=now,
        semantic_budget=2,
        duplicate_semantic_budget=0,
    )

    assert calls == 2


async def test_refresh_events_semantically_links_non_gender_incident(
    db_session,
    monkeypatch,
):
    """通用语义候选不应依赖某一种校园议题或固定事件词。"""
    now = datetime(2026, 8, 31, 18)
    posts = [
        Post(
            id=8501,
            user_id=1,
            name="学一食堂三号窗口的鸡肉有异味，多名同学吃完不舒服",
            createtime=now - timedelta(hours=2),
            risk_categories=["safety"],
            risk_level="high",
        ),
        Post(
            id=8502,
            user_id=2,
            name="刚才说的那个窗口先别去了，已经有人去校医院",
            createtime=now - timedelta(hours=1),
            risk_categories=["safety"],
            risk_level="medium",
        ),
    ]
    db_session.add_all(posts)
    await db_session.commit()

    calls = []

    async def judge(candidate, event_profile):
        calls.append((candidate, event_profile))
        return {
            "matches": "那个窗口" in candidate and "三号窗口" in event_profile,
            "confidence": 0.92,
            "reason": "同一窗口食品问题的后续",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    await refresh_events(db_session, now=now)

    members = (
        await db_session.execute(
            select(EventMember).order_by(EventMember.post_id)
        )
    ).scalars().all()
    assert len(calls) == 1
    assert members[0].event_id == members[1].event_id


async def test_direct_text_match_does_not_override_category_conflict(
    db_session,
):
    now = datetime(2026, 8, 31, 18, 30)
    posts = [
        Post(
            id=8551,
            user_id=1,
            name="关于学校最新安排的情况说明",
            createtime=now - timedelta(hours=2),
            risk_categories=["safety"],
        ),
        Post(
            id=8552,
            user_id=2,
            name="关于学校最新安排的补充说明",
            createtime=now - timedelta(hours=1),
            risk_categories=["campus_governance"],
        ),
    ]
    db_session.add_all(posts)
    await db_session.commit()

    await refresh_events(db_session, now=now, semantic_budget=0)

    members = (
        await db_session.execute(
            select(EventMember).order_by(EventMember.post_id)
        )
    ).scalars().all()
    assert members[0].event_id != members[1].event_id


async def test_semantic_judge_rejects_malformed_model_decision(monkeypatch):
    def malformed_response(*args, **kwargs):
        return {"matches": "false", "confidence": "nan", "reason": "格式错误"}

    monkeypatch.setattr(events_service, "chat_json", malformed_response)

    decision = await events_service._judge_event_membership(
        "候选材料",
        "事件资料",
    )

    assert decision == {
        "matches": False,
        "confidence": 0.0,
        "reason": "响应格式异常",
    }


async def test_semantic_judge_rejects_out_of_range_confidence(monkeypatch):
    responses = iter([
        {"matches": True, "confidence": 100, "reason": "越界"},
        {"matches": True, "confidence": -0.1, "reason": "越界"},
    ])

    def out_of_range_response(*args, **kwargs):
        return next(responses)

    monkeypatch.setattr(events_service, "chat_json", out_of_range_response)
    events_service._SEMANTIC_DECISION_CACHE.clear()

    decisions = [
        await events_service._judge_event_membership(
            f"候选材料-置信度越界-{index}",
            "事件资料-置信度越界",
        )
        for index in range(2)
    ]

    assert all(decision == {
        "matches": False,
        "confidence": 0.0,
        "reason": "响应格式异常",
    } for decision in decisions)


def test_semantic_acceptance_threshold_has_exact_boundary():
    assert events_service._semantic_decision_is_accepted({
        "matches": True,
        "confidence": 0.80,
    })
    assert not events_service._semantic_decision_is_accepted({
        "matches": True,
        "confidence": 0.799,
    })


async def test_semantic_judge_caches_rejection_until_evidence_changes(
    monkeypatch,
):
    calls = 0

    def reject(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"matches": False, "confidence": 0.9, "reason": "不同事件"}

    monkeypatch.setattr(events_service, "chat_json", reject)
    events_service._SEMANTIC_DECISION_CACHE.clear()

    first = await events_service._judge_event_membership(
        "候选材料-缓存测试",
        "事件资料-缓存测试",
    )
    second = await events_service._judge_event_membership(
        "候选材料-缓存测试",
        "事件资料-缓存测试",
    )
    changed = await events_service._judge_event_membership(
        "候选材料-缓存测试-新增证据",
        "事件资料-缓存测试",
    )

    assert first == second
    assert changed["matches"] is False
    assert calls == 2


async def test_semantic_judge_sets_explicit_model_timeout(monkeypatch):
    observed_timeout = None

    def accept(*args, timeout=None, **kwargs):
        nonlocal observed_timeout
        observed_timeout = timeout
        return {"matches": True, "confidence": 0.9, "reason": "同一事件"}

    monkeypatch.setattr(events_service, "chat_json", accept)
    events_service._SEMANTIC_DECISION_CACHE.clear()

    decision = await events_service._judge_event_membership(
        "候选材料-超时测试",
        "事件资料-超时测试",
    )

    assert decision["matches"] is True
    assert observed_timeout == 30.0


async def test_negative_cache_does_not_consume_duplicate_review_budget(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 1, 9)
    events = [
        PublicOpinionEvent(
            title=title,
            first_seen_at=now - timedelta(hours=4 - index),
            last_activity_at=now - timedelta(hours=4 - index),
        )
        for index, title in enumerate([
            "食堂一号窗口卫生投诉",
            "宿舍饮水机故障反馈",
            "刚才那个窗口已经暂停营业",
        ])
    ]
    posts = [
        Post(
            id=8951 + index,
            user_id=index + 1,
            name=event.title,
            createtime=event.first_seen_at,
            risk_categories=["safety"],
        )
        for index, event in enumerate(events)
    ]
    db_session.add_all([*events, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(events, posts)
    ])
    await db_session.commit()

    def profile(post):
        return (
            post.name
            + "\n"
            + events_service._semantic_profile_text(
                post.name,
                post.risk_summary,
                post.risk_categories,
                post.topic_name,
            )
        )

    events_service._SEMANTIC_DECISION_CACHE.clear()
    events_service._cache_semantic_decision(
        events_service._semantic_cache_key(profile(posts[1]), profile(posts[0])),
        {"matches": False, "confidence": 0.95, "reason": "不同事件"},
        3600,
    )
    calls = 0

    def accept_later_pair(*args, **kwargs):
        nonlocal calls
        calls += 1
        return {"matches": True, "confidence": 0.93, "reason": "同一窗口后续"}

    monkeypatch.setattr(events_service, "chat_json", accept_later_pair)

    merged = await merge_duplicate_events(
        db_session,
        now=now,
        semantic_budget=1,
    )

    assert merged == 1
    assert calls == 1


async def test_semantic_shortlist_prioritizes_category_compatible_event(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 20)
    food_event = PublicOpinionEvent(
        title="学一食堂窗口食品问题",
        first_seen_at=now - timedelta(hours=4),
        last_activity_at=now - timedelta(hours=2),
    )
    course_event = PublicOpinionEvent(
        title="公共英语课程调课通知",
        first_seen_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(minutes=30),
    )
    existing_posts = [
        Post(
            id=8601,
            user_id=1,
            name="学一食堂三号窗口鸡肉有异味",
            createtime=food_event.first_seen_at,
            risk_categories=["safety"],
        ),
        Post(
            id=8602,
            user_id=2,
            name="公共英语课程调整到周五上课",
            createtime=course_event.first_seen_at,
            risk_categories=["campus_governance"],
        ),
    ]
    candidate = Post(
        id=8603,
        user_id=3,
        name="刚才那个窗口先别去了，已经有人去校医院",
        createtime=now - timedelta(minutes=10),
        risk_categories=["safety"],
    )
    db_session.add_all([food_event, course_event, *existing_posts, candidate])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=food_event.id,
            post_id=existing_posts[0].id,
            similarity=1,
            reason="已有证据",
        ),
        EventMember(
            event_id=course_event.id,
            post_id=existing_posts[1].id,
            similarity=1,
            reason="已有证据",
        ),
    ])
    await db_session.commit()

    compared_profiles = []

    async def judge(candidate_text, event_profile):
        compared_profiles.append(event_profile)
        return {
            "matches": "食堂" in event_profile,
            "confidence": 0.92,
            "reason": "同一食品问题的后续",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    await refresh_events(db_session, now=now, semantic_budget=1)

    candidate_member = await db_session.scalar(
        select(EventMember).where(EventMember.post_id == candidate.id)
    )
    assert compared_profiles
    assert all("食堂" in profile for profile in compared_profiles)
    assert candidate_member.event_id == food_event.id


async def test_semantic_shortlist_excludes_category_incompatible_event(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 20, 30)
    events = [
        PublicOpinionEvent(
            title="学一食堂窗口食品问题",
            first_seen_at=now - timedelta(hours=4),
            last_activity_at=now - timedelta(hours=2),
        ),
        PublicOpinionEvent(
            title="公共英语课程调课通知",
            first_seen_at=now - timedelta(hours=3),
            last_activity_at=now - timedelta(hours=1),
        ),
    ]
    existing_posts = [
        Post(
            id=8651,
            user_id=1,
            name=events[0].title,
            createtime=events[0].first_seen_at,
            risk_categories=["safety"],
        ),
        Post(
            id=8652,
            user_id=2,
            name=events[1].title,
            createtime=events[1].first_seen_at,
            risk_categories=["campus_governance"],
        ),
    ]
    candidate = Post(
        id=8653,
        user_id=3,
        name="刚才那个窗口先别去了，已经有人去校医院",
        createtime=now - timedelta(minutes=10),
        risk_categories=["safety"],
    )
    db_session.add_all([*events, *existing_posts, candidate])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(events, existing_posts)
    ])
    await db_session.commit()

    compared_profiles = []

    async def reject(candidate_text, event_profile):
        compared_profiles.append(event_profile)
        return {"matches": False, "confidence": 0.9, "reason": "不是同一事件"}

    monkeypatch.setattr(events_service, "_judge_event_membership", reject)

    await refresh_events(db_session, now=now, semantic_budget=3)

    assert compared_profiles
    assert all("食堂" in profile for profile in compared_profiles)


async def test_semantic_shortlist_can_reach_fourth_same_category_event(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 20, 45)
    events = [
        PublicOpinionEvent(
            title=title,
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(minutes=minutes),
        )
        for title, minutes in [
            ("最近事件甲", 10),
            ("最近事件乙", 20),
            ("最近事件丙", 30),
            ("正确事件：食堂窗口食品问题", 40),
        ]
    ]
    existing_posts = [
        Post(
            id=8680 + index,
            user_id=index,
            name=event.title,
            createtime=event.first_seen_at,
            risk_categories=["safety"],
        )
        for index, event in enumerate(events, 1)
    ]
    candidate = Post(
        id=8689,
        user_id=9,
        name="这件事情还有新的后续",
        createtime=now - timedelta(minutes=5),
        risk_categories=["safety"],
    )
    db_session.add_all([*events, *existing_posts, candidate])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(events, existing_posts)
    ])
    await db_session.commit()

    async def judge(candidate_text, event_profile):
        return {
            "matches": "正确事件" in event_profile,
            "confidence": 0.9,
            "reason": "同一事件的含蓄后续",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    await refresh_events(db_session, now=now, semantic_budget=4)

    member = await db_session.scalar(
        select(EventMember).where(EventMember.post_id == candidate.id)
    )
    assert member.event_id == events[3].id


async def test_duplicate_merge_skips_category_incompatible_pair_before_model(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 21)
    events = [
        PublicOpinionEvent(
            title="学一食堂三号窗口食品问题",
            first_seen_at=now - timedelta(hours=5),
            last_activity_at=now - timedelta(hours=4),
        ),
        PublicOpinionEvent(
            title="公共英语课程调课通知",
            first_seen_at=now - timedelta(hours=4),
            last_activity_at=now - timedelta(hours=3),
        ),
        PublicOpinionEvent(
            title="那个窗口已经有人吃完去校医院",
            first_seen_at=now - timedelta(hours=3),
            last_activity_at=now - timedelta(hours=2),
        ),
    ]
    posts = [
        Post(
            id=8701,
            user_id=1,
            name=events[0].title,
            createtime=events[0].first_seen_at,
            risk_categories=["safety"],
        ),
        Post(
            id=8702,
            user_id=2,
            name=events[1].title,
            createtime=events[1].first_seen_at,
            risk_categories=["campus_governance"],
        ),
        Post(
            id=8703,
            user_id=3,
            name=events[2].title,
            createtime=events[2].first_seen_at,
            risk_categories=["safety"],
        ),
    ]
    db_session.add_all([*events, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(events, posts)
    ])
    await db_session.commit()

    compared_profiles = []

    async def judge(candidate, event_profile):
        compared_profiles.append((candidate, event_profile))
        return {
            "matches": "校医院" in candidate and "食堂" in event_profile,
            "confidence": 0.93,
            "reason": "同一食品问题的后续事件",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    merged = await merge_duplicate_events(
        db_session,
        now=now,
        semantic_budget=1,
    )

    merged_member = await db_session.scalar(
        select(EventMember).where(EventMember.post_id == posts[2].id)
    )
    assert merged == 1
    assert len(compared_profiles) == 1
    assert "食堂" in compared_profiles[0][1]
    assert merged_member.event_id == events[0].id


async def test_refresh_events_uses_runtime_topic_for_normal_posts(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 22)
    posts = [
        Post(
            id=8801,
            user_id=1,
            name="今晚临时安排，请大家提前准备",
            topic_name="宿舍停水",
            createtime=now - timedelta(hours=2),
            risk_categories=["normal"],
        ),
        Post(
            id=8802,
            user_id=2,
            name="大家记得提前接水",
            topic_name="宿舍停水",
            createtime=now - timedelta(hours=1),
            risk_categories=["normal"],
        ),
    ]
    db_session.add_all(posts)
    await db_session.commit()

    calls = 0

    async def judge(candidate, event_profile):
        nonlocal calls
        calls += 1
        return {
            "matches": True,
            "confidence": 0.82,
            "reason": "同一停水安排",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    await refresh_events(db_session, now=now)

    members = (
        await db_session.execute(
            select(EventMember).order_by(EventMember.post_id)
        )
    ).scalars().all()
    assert calls == 1
    assert members[0].event_id == members[1].event_id


async def test_runtime_topic_only_shortlists_and_never_directly_merges(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 1, 8)
    posts = [
        Post(
            id=8851,
            user_id=1,
            name="校园生活讨论：图书馆空调温度太低",
            topic_name="校园生活讨论",
            createtime=now - timedelta(hours=2),
            risk_categories=["normal"],
        ),
        Post(
            id=8852,
            user_id=2,
            name="食堂早餐窗口今天排队时间很长",
            topic_name="校园生活讨论",
            createtime=now - timedelta(hours=1),
            risk_categories=["normal"],
        ),
    ]
    db_session.add_all(posts)
    await db_session.commit()
    calls = 0

    async def reject(candidate, event_profile):
        nonlocal calls
        calls += 1
        return {"matches": False, "confidence": 0.95, "reason": "具体事实不同"}

    monkeypatch.setattr(events_service, "_judge_event_membership", reject)

    await refresh_events(db_session, now=now)

    members = (
        await db_session.execute(
            select(EventMember).order_by(EventMember.post_id)
        )
    ).scalars().all()
    assert 1 <= calls <= 2
    assert members[0].event_id != members[1].event_id


async def test_duplicate_merge_uses_runtime_topic_for_normal_events(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 8, 31, 23)
    events = [
        PublicOpinionEvent(
            title="今晚临时安排，请大家提前准备",
            first_seen_at=now - timedelta(hours=3),
            last_activity_at=now - timedelta(hours=3),
        ),
        PublicOpinionEvent(
            title="大家记得提前接水",
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(hours=2),
        ),
    ]
    posts = [
        Post(
            id=8901,
            user_id=1,
            name=events[0].title,
            topic_name="宿舍停水",
            createtime=events[0].first_seen_at,
            risk_categories=["normal"],
        ),
        Post(
            id=8902,
            user_id=2,
            name=events[1].title,
            topic_name="宿舍停水",
            createtime=events[1].first_seen_at,
            risk_categories=["normal"],
        ),
    ]
    db_session.add_all([*events, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(events, posts)
    ])
    await db_session.commit()

    calls = 0

    async def judge(candidate, event_profile):
        nonlocal calls
        calls += 1
        return {
            "matches": True,
            "confidence": 0.82,
            "reason": "同一停水安排",
        }

    monkeypatch.setattr(events_service, "_judge_event_membership", judge)

    merged = await merge_duplicate_events(
        db_session,
        now=now,
        semantic_budget=1,
    )

    assert calls == 1
    assert merged == 1


async def test_refresh_only_rechecks_duplicates_for_touched_events(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 11, 20)
    post = Post(
        id=8991,
        user_id=1,
        name="宿舍临时停水通知",
        createtime=now - timedelta(minutes=10),
        risk_categories=["campus_governance"],
    )
    db_session.add(post)
    await db_session.commit()
    observed_ids = None

    async def merge(db, **kwargs):
        nonlocal observed_ids
        observed_ids = kwargs.get("candidate_event_ids")
        return 0

    monkeypatch.setattr(events_service, "merge_duplicate_events", merge)

    await refresh_events(db_session, now=now, semantic_budget=0)

    member = await db_session.scalar(
        select(EventMember).where(EventMember.post_id == post.id)
    )
    assert observed_ids == {member.event_id}


async def test_duplicate_merge_skips_unchanged_event_pairs(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 11, 21)
    event_rows = [
        PublicOpinionEvent(
            title=f"事件{index}",
            first_seen_at=now - timedelta(hours=4 - index),
            last_activity_at=now - timedelta(hours=4 - index),
        )
        for index in range(1, 4)
    ]
    posts = [
        Post(
            id=9000 + index,
            user_id=index,
            name=event.title,
            createtime=event.first_seen_at,
        )
        for index, event in enumerate(event_rows, 1)
    ]
    db_session.add_all([*event_rows, *posts])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(event_rows, posts)
    ])
    await db_session.commit()
    monkeypatch.setattr(events_service, "event_similarity", lambda *args: 1.0)

    merged = await merge_duplicate_events(
        db_session,
        now=now,
        candidate_event_ids={event_rows[2].id},
    )

    memberships = {
        member.post_id: member.event_id
        for member in (
            await db_session.execute(select(EventMember))
        ).scalars().all()
    }
    assert merged == 1
    assert memberships[posts[0].id] != memberships[posts[1].id]
    assert memberships[posts[2].id] == memberships[posts[1].id]


async def test_duplicate_merge_caps_pair_checks(db_session, monkeypatch):
    now = datetime(2026, 9, 11, 22)
    event_rows = [
        PublicOpinionEvent(
            title=f"独立事件{index}",
            first_seen_at=now - timedelta(minutes=index),
            last_activity_at=now - timedelta(minutes=index),
        )
        for index in range(6)
    ]
    db_session.add_all(event_rows)
    await db_session.commit()
    calls = 0

    def similarity(*args):
        nonlocal calls
        calls += 1
        return 0.0

    monkeypatch.setattr(events_service, "event_similarity", similarity)
    monkeypatch.setattr(
        events_service,
        "_profiles_need_semantic_compare",
        lambda *args, **kwargs: False,
    )

    await merge_duplicate_events(
        db_session,
        now=now,
        max_pair_checks=3,
    )

    assert calls == 3


async def test_duplicate_merge_checks_nearest_event_before_oldest(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 12, 8)
    event_rows = [
        PublicOpinionEvent(
            title="很早以前的事件",
            first_seen_at=now - timedelta(days=10),
            last_activity_at=now - timedelta(days=10),
        ),
        PublicOpinionEvent(
            title="近期相邻事件",
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(hours=1),
        ),
        PublicOpinionEvent(
            title="本轮候选事件",
            first_seen_at=now - timedelta(minutes=20),
            last_activity_at=now - timedelta(minutes=10),
        ),
    ]
    db_session.add_all(event_rows)
    await db_session.commit()
    compared = []

    def similarity(left, right):
        compared.append({left, right})
        return 0.0

    monkeypatch.setattr(events_service, "event_similarity", similarity)
    monkeypatch.setattr(
        events_service,
        "_profiles_need_semantic_compare",
        lambda *args, **kwargs: False,
    )

    await merge_duplicate_events(
        db_session,
        now=now,
        candidate_event_ids={event_rows[2].id},
        max_pair_checks=1,
    )

    assert compared == [{"近期相邻事件", "本轮候选事件"}]


def test_duplicate_pairs_round_robin_between_changed_events():
    now = datetime(2026, 9, 12, 8)
    candidates = [
        SimpleNamespace(
            id=10,
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(hours=2),
        ),
        SimpleNamespace(
            id=20,
            first_seen_at=now,
            last_activity_at=now,
        ),
    ]
    neighbors = [
        SimpleNamespace(
            id=11 + index,
            first_seen_at=now - timedelta(hours=2, minutes=index + 1),
            last_activity_at=now - timedelta(hours=2, minutes=index + 1),
        )
        for index in range(2)
    ] + [
        SimpleNamespace(
            id=21 + index,
            first_seen_at=now - timedelta(minutes=index + 1),
            last_activity_at=now - timedelta(minutes=index + 1),
        )
        for index in range(2)
    ]
    candidate_ids = {10, 20}

    pairs = events_service._prioritized_duplicate_pairs(
        candidates + neighbors,
        candidate_ids,
        4,
    )

    anchors = [
        {event.id for event in pair} & candidate_ids
        for pair in pairs[:2]
    ]
    assert anchors == [{20}, {10}]


async def test_refresh_scores_each_post_event_pair_once(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 11, 23)
    event_rows = [
        PublicOpinionEvent(
            title=f"已有事件{index}",
            first_seen_at=now - timedelta(hours=index + 1),
            last_activity_at=now - timedelta(hours=index),
        )
        for index in range(2)
    ]
    existing_posts = [
        Post(
            id=9101 + index,
            user_id=index + 1,
            name=event.title,
            createtime=event.first_seen_at,
            risk_categories=["campus_governance"],
        )
        for index, event in enumerate(event_rows)
    ]
    candidate = Post(
        id=9199,
        user_id=9,
        name="可能相关的新材料",
        createtime=now - timedelta(minutes=5),
        risk_categories=["campus_governance"],
    )
    db_session.add_all([*event_rows, *existing_posts, candidate])
    await db_session.flush()
    db_session.add_all([
        EventMember(
            event_id=event.id,
            post_id=post.id,
            similarity=1,
            reason="已有证据",
        )
        for event, post in zip(event_rows, existing_posts)
    ])
    await db_session.commit()
    calls = 0

    def score(*args, **kwargs):
        nonlocal calls
        calls += 1
        return 0.2

    async def reject(*args, **kwargs):
        return {"matches": False, "confidence": 0.9, "reason": "不同事件"}

    async def no_op(*args, **kwargs):
        return 0

    monkeypatch.setattr(events_service, "event_candidate_score", score)
    monkeypatch.setattr(events_service, "_judge_event_membership", reject)
    monkeypatch.setattr(events_service, "merge_duplicate_events", no_op)
    monkeypatch.setattr(events_service, "backfill_event_timelines", no_op)

    await refresh_events(db_session, now=now, semantic_budget=2)

    assert calls == len(event_rows)


async def test_refresh_reserves_a_separate_duplicate_review_budget(
    db_session,
    monkeypatch,
):
    observed_budget = None

    async def merge(db, **kwargs):
        nonlocal observed_budget
        observed_budget = kwargs.get("semantic_budget")
        return 0

    monkeypatch.setattr(events_service, "merge_duplicate_events", merge)

    await refresh_events(
        db_session,
        now=datetime(2026, 9, 12, 9),
        semantic_budget=0,
        duplicate_semantic_budget=4,
    )

    assert observed_budget == 4


async def test_refresh_rotates_one_duplicate_candidate_when_data_is_unchanged(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 12, 10)
    event_rows = [
        PublicOpinionEvent(
            title=f"待巡检事件{index}",
            first_seen_at=now - timedelta(days=index + 1),
            last_activity_at=now - timedelta(hours=index + 1),
        )
        for index in range(3)
    ]
    db_session.add_all(event_rows)
    await db_session.commit()
    observed_ids = []

    async def merge(db, **kwargs):
        observed_ids.append(kwargs.get("candidate_event_ids"))
        return 0

    monkeypatch.setattr(events_service, "merge_duplicate_events", merge)

    await refresh_events(db_session, now=now, event_candidate_pool_size=2)
    await refresh_events(db_session, now=now, event_candidate_pool_size=2)
    await refresh_events(db_session, now=now, event_candidate_pool_size=2)

    assert len(observed_ids) == 3
    assert len({next(iter(ids)) for ids in observed_ids}) == 3
    assert all(
        ids <= {event.id for event in event_rows}
        for ids in observed_ids
    )


async def test_refresh_limits_unassigned_post_backlog_per_cycle(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 12, 11)
    posts = [
        Post(
            id=9300 + index,
            user_id=index,
            name=f"积压帖子{index}",
            createtime=now - timedelta(minutes=60 - index),
        )
        for index in range(55)
    ]
    db_session.add_all(posts)
    await db_session.commit()

    async def no_op(*args, **kwargs):
        return 0

    monkeypatch.setattr(events_service, "merge_duplicate_events", no_op)
    monkeypatch.setattr(events_service, "backfill_event_timelines", no_op)

    result = await refresh_events(
        db_session,
        now=now,
        semantic_budget=0,
        duplicate_semantic_budget=0,
        candidate_batch_size=20,
    )

    assigned_count = await db_session.scalar(select(func.count(EventMember.id)))
    assert result["posts_assigned"] == 20
    assert assigned_count == 20


async def test_refresh_limits_active_event_scoring_pool(
    db_session,
    monkeypatch,
):
    now = datetime(2026, 9, 12, 12)
    event_rows = [
        PublicOpinionEvent(
            title=f"活跃事件{index}",
            first_seen_at=now - timedelta(hours=2),
            last_activity_at=now - timedelta(minutes=index),
        )
        for index in range(80)
    ]
    candidate = Post(
        id=9400,
        user_id=1,
        name="待归属的新帖子",
        createtime=now - timedelta(minutes=1),
    )
    db_session.add_all([*event_rows, candidate])
    await db_session.commit()
    calls = 0

    def score(*args, **kwargs):
        nonlocal calls
        calls += 1
        return 0.0

    async def no_op(*args, **kwargs):
        return 0

    monkeypatch.setattr(events_service, "event_candidate_score", score)
    monkeypatch.setattr(events_service, "merge_duplicate_events", no_op)
    monkeypatch.setattr(events_service, "backfill_event_timelines", no_op)

    await refresh_events(
        db_session,
        now=now,
        semantic_budget=0,
        duplicate_semantic_budget=0,
        event_candidate_pool_size=20,
    )

    assert calls == 20
