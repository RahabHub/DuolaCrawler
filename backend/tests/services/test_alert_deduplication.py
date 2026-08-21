"""用户规则告警幂等性测试。

Author: Rahab
"""

from datetime import datetime

from sqlalchemy import func, select

from app.models.alert import Alert
from app.models.monitor import RuleMatchRecord, UserMonitorRule
from app.models.post import Post
from app.models.user import User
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
