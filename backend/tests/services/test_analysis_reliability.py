"""采集、分析及报告边界回归测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app.models.post import Post
from app.models.alert import AlertRule
from app.services import crawler, sentiment, alert_engine, reports


@pytest.mark.parametrize("payload", [{}, {"data": None}, {"data": {"posts": {}}}])
def test_invalid_upstream_response_is_not_an_empty_feed(payload):
    with pytest.raises(ValueError):
        crawler._response_items(payload, "posts")


def test_empty_feed_is_valid():
    assert crawler._response_items({"data": {"posts": []}}, "posts") == []


@pytest.mark.parametrize("text", ["教务处选课通知", "女生节快乐，大家一起参加活动", "docs 使用说明"])
def test_generic_campus_content_does_not_imply_college(text):
    assert crawler._check_xinke_relevance(text)[0] is False


def test_gender_mention_is_not_conflict():
    post = SimpleNamespace(name="女生节快乐", hot=6000, commentsum=40, sharenum=30)
    result = sentiment.apply_public_opinion_floor(post, {"categories": ["normal"], "severity": "none"}, sentiment="positive")
    assert result["severity"] == "none"
    assert "gender_conflict" not in result["categories"]


def test_relative_discussion_anomaly_supports_governance_concern():
    post = SimpleNamespace(name="宿舍维修问题集中讨论", hot=20, commentsum=15, sharenum=8)
    baseline = [{"commentsum": 0, "sharenum": 0} for _ in range(30)]
    result = sentiment.apply_public_opinion_floor(post, {"categories": ["campus_governance"], "severity": "low"}, baseline=baseline)
    assert result["severity"] in {"medium", "high"}


async def test_model_failure_preserves_previous_risk_and_retry(db_session, monkeypatch):
    post = Post(id=99001, user_id=1, name="待复核", createtime=datetime.now(), risk_level="high")
    db_session.add(post)
    await db_session.commit()

    async def empty(*args):
        return []

    monkeypatch.setattr(sentiment, "_analyze_batch", empty)
    assert await sentiment.analyze_unprocessed_posts(db_session) == 0
    assert post.ai_analyzed_at is None
    assert post.risk_level == "high"
    assert await sentiment.analyze_single_post(db_session, post.id) is False
    assert post.risk_level == "high"


@pytest.mark.parametrize("result", [
    {"matches": "false", "confidence": 0.99},
    {"matches": True, "confidence": float("nan")},
    {"matches": True, "confidence": True},
])
async def test_invalid_semantic_response_cannot_trigger_alert(monkeypatch, result):
    from app.services import llm
    monkeypatch.setattr(llm, "chat_json", lambda **kwargs: result)
    rule = SimpleNamespace(id=1, name="规则", description="", semantic_rule="监测投诉")
    post = Post(id=1, user_id=1, name="测试", createtime=datetime.now())
    judgment = await alert_engine._judge_semantic_rule(rule, post, [])
    assert judgment["matches"] is False


async def test_report_hot_posts_are_from_requested_period(db_session):
    now = datetime.now()
    db_session.add_all([
        Post(id=99002, user_id=1, name="旧热帖", hot=9999, createtime=now - timedelta(days=60)),
        Post(id=99003, user_id=1, name="本期热帖", hot=10, createtime=now - timedelta(hours=1)),
    ])
    await db_session.commit()
    stats = await reports._aggregate_stats(db_session, now - timedelta(days=7), now)
    assert [post["content"] for post in stats["hot_post_details"]] == ["本期热帖"]


def test_risk_rule_requires_risk_confidence_and_matching_severity():
    rule = AlertRule(id=1, severity="critical", config={"categories": ["mental_health"], "min_confidence": 0.8})
    post = Post(id=1, risk_categories=["mental_health"], risk_level="low", risk_confidence=0.99)
    assert alert_engine._evaluate_llm_rule(rule, post) is None
    post.risk_level = "critical"
    post.risk_confidence = 0.4
    assert alert_engine._evaluate_llm_rule(rule, post) is None
    post.risk_confidence = 0.9
    assert alert_engine._evaluate_llm_rule(rule, post) is not None
