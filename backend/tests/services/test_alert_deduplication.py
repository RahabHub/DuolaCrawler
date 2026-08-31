"""用户规则告警幂等性测试。

Author: Rahab
"""

from datetime import datetime

from sqlalchemy import func, select

from app.models.alert import Alert
from app.models.monitor import RuleMatchRecord, UserMonitorRule
from app.models.post import Post
from app.models.user import User
from app.services import alert_engine
from app.services.alert_engine import evaluate_post_risk


async def test_same_user_rule_and_post_only_create_one_alert(db_session):
    owner = User(role="analyst")
    post = Post(
        id=31,
        user_id=9,
        name="这是一条包含课程安排的测试内容",
        createtime=datetime(2026, 8, 16),
    )
    db_session.add_all([owner, post])
    await db_session.flush()
    db_session.add(UserMonitorRule(
        user_id=owner.id,
        name="课程监测",
        keywords=["课程"],
        severity="medium",
    ))
    await db_session.commit()

    await evaluate_post_risk(db_session, post, rules=[])
    await evaluate_post_risk(db_session, post, rules=[])

    alert_count = await db_session.scalar(select(func.count(Alert.id)))
    match_count = await db_session.scalar(
        select(func.count(RuleMatchRecord.id))
    )
    assert alert_count == 1
    assert match_count == 1


async def test_keyword_is_only_recall_when_semantic_intent_does_not_match(
    db_session,
    monkeypatch,
):
    owner = User(role="analyst")
    post = Post(
        id=32,
        user_id=9,
        name="军训服装领取通知，请按班级排队",
        createtime=datetime(2026, 8, 30),
        risk_categories=["normal"],
        risk_level="none",
    )
    db_session.add_all([owner, post])
    await db_session.flush()
    db_session.add(UserMonitorRule(
        user_id=owner.id,
        name="军训性别矛盾",
        keywords=["军训"],
        semantic_rule="只关注军训期间引发的男女对立，不关注普通通知",
        severity="high",
    ))
    await db_session.commit()

    async def reject_semantic(*args, **kwargs):
        return {"matches": False, "confidence": 0.93, "reason": "普通通知"}

    monkeypatch.setattr(
        alert_engine,
        "_judge_semantic_rule",
        reject_semantic,
        raising=False,
    )

    triggered = await evaluate_post_risk(db_session, post, rules=[])

    assert triggered == []
    assert await db_session.scalar(select(func.count(Alert.id))) == 0


async def test_semantic_confirmation_creates_rule_alert(
    db_session,
    monkeypatch,
):
    owner = User(role="analyst")
    post = Post(
        id=33,
        user_id=10,
        name="军训拉歌又出现女生不如男生的争论",
        createtime=datetime(2026, 8, 30),
        risk_categories=["gender_conflict"],
        risk_level="high",
    )
    db_session.add_all([owner, post])
    await db_session.flush()
    rule = UserMonitorRule(
        user_id=owner.id,
        name="军训性别矛盾",
        keywords=["军训"],
        semantic_rule="关注军训期间引发的男女对立",
        severity="high",
    )
    db_session.add(rule)
    await db_session.commit()

    async def accept_semantic(*args, **kwargs):
        return {"matches": True, "confidence": 0.91, "reason": "符合监测目的"}

    monkeypatch.setattr(
        alert_engine,
        "_judge_semantic_rule",
        accept_semantic,
        raising=False,
    )

    triggered = await evaluate_post_risk(db_session, post, rules=[])

    assert len(triggered) == 1
    match = await db_session.scalar(
        select(RuleMatchRecord).where(RuleMatchRecord.rule_id == rule.id)
    )
    assert match.ai_judgment["reason"] == "符合监测目的"
    assert match.ai_judgment["confidence"] == 0.91
