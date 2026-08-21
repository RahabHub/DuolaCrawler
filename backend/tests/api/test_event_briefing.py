"""事件研判摘要接口测试。

Author: Rahab
"""

from datetime import datetime

from app.models.event import EventMember, PublicOpinionEvent
from app.models.post import Post
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_event_briefing_api_returns_traceable_evidence(
    api_client,
    db_session,
):
    token = "event-briefing-viewer"
    event = PublicOpinionEvent(
        title="学院培养方案讨论",
        risk_level="medium",
        college_relevance=0.9,
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    post = Post(
        id=931,
        user_id=1,
        name="同学讨论培养方案课程安排。",
        createtime=datetime(2026, 8, 20, 9),
        risk_level="medium",
    )
    db_session.add_all([
        User(token_hash=digest_token(token), role="viewer"),
        event,
        post,
    ])
    await db_session.flush()
    db_session.add(EventMember(
        event_id=event.id,
        post_id=post.id,
        similarity=0.9,
        reason="培养方案主题一致",
    ))
    await db_session.commit()

    response = await api_client.get(
        f"/api/v1/events/{event.id}/briefing",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["event_id"] == event.id
    assert payload["citations"][0]["post_id"] == 931
    assert payload["citations"][0]["url"] == "/posts/931"
