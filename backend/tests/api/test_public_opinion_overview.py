"""全校舆情事件排序接口测试。

Author: Rahab
"""

from datetime import datetime

from app.models.event import PublicOpinionEvent
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_attention_events_are_school_wide_and_risk_ordered(
    api_client,
    db_session,
):
    token = "school-attention-viewer"
    now = datetime(2026, 8, 31, 12)
    db_session.add_all([
        User(token_hash=digest_token(token), role="viewer"),
        PublicOpinionEvent(
            title="普通出书信息",
            risk_level="none",
            controversy_score=0.05,
            burst_score=1,
            college_relevance=0.9,
            first_seen_at=now,
            last_activity_at=now,
        ),
        PublicOpinionEvent(
            title="全校性别争议",
            risk_level="high",
            controversy_score=0.8,
            burst_score=3,
            college_relevance=0.0,
            first_seen_at=now,
            last_activity_at=now,
        ),
        PublicOpinionEvent(
            title="学院一般投诉",
            risk_level="medium",
            controversy_score=0.4,
            burst_score=1.2,
            college_relevance=0.8,
            first_seen_at=now,
            last_activity_at=now,
        ),
    ])
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/events?attention_only=true&page_size=10",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert [item["title"] for item in items] == [
        "全校性别争议",
        "学院一般投诉",
    ]
